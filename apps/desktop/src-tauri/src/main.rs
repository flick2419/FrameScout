#![cfg_attr(windows, windows_subsystem = "windows")]
mod library;
#[cfg(test)]
mod stability;
mod worker;

use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    io::Read,
    path::{Path, PathBuf},
    process::Command,
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        Arc, Mutex,
    },
};
use tauri::{Manager, State};
use worker::{Frame, Settings};

#[derive(Clone)]
struct Source {
    path: PathBuf,
    kind: &'static str,
    digest: String,
    id: u64,
}

const FEEDS: usize = 2;
type Mailbox = Arc<Mutex<Option<Vec<u8>>>>;

#[derive(Default)]
struct Slot {
    source: Option<Source>,
    job: Option<Job>,
    session: String,
    latest: Mailbox,
}

struct Job {
    stop: Arc<AtomicBool>,
}

struct Launch {
    feed: &'static str,
    source: Source,
    stop: Arc<AtomicBool>,
    latest: Mailbox,
}

#[derive(Default)]
struct Desktop {
    slots: Mutex<[Slot; FEEDS]>,
    next: AtomicU64,
    closing: AtomicBool,
}

impl Source {
    fn live(&self) -> bool {
        matches!(self.kind, "webcam" | "network" | "nano_sim")
    }

    fn same_device(&self, other: &Self) -> bool {
        if self.kind != other.kind {
            return false;
        }
        let a = self.path.to_string_lossy();
        let b = other.path.to_string_lossy();
        match self.kind {
            "webcam" => a.parse::<u8>() == b.parse::<u8>(),
            "network" => tauri::Url::parse(&a).ok() == tauri::Url::parse(&b).ok(),
            _ => false,
        }
    }
}

impl Desktop {
    fn begin(&self, id: u64, session: &str) -> Result<Launch, String> {
        let mut slots = self.slots.lock().map_err(|_| "busy")?;
        if self.closing.load(Ordering::Acquire) || slots.iter().any(|s| s.session == session) {
            return Err("busy".into());
        }
        let index = slots
            .iter()
            .position(|s| s.source.as_ref().is_some_and(|input| input.id == id))
            .ok_or("source_changed")?;
        if slots[index].job.is_some() {
            return Err("busy".into());
        }
        let source = slots[index].source.clone().ok_or("source_changed")?;
        for active in slots.iter().filter(|s| s.job.is_some()) {
            let other = active.source.as_ref().ok_or("busy")?;
            if !source.live() || !other.live() {
                return Err("busy".into());
            }
            if source.same_device(other) {
                return Err("source_busy".into());
            }
        }
        let slot = &mut slots[index];
        let stop = Arc::new(AtomicBool::new(false));
        slot.job = Some(Job { stop: stop.clone() });
        slot.session = session.into();
        // Allocate a fresh mailbox so a late write cannot reach a new session.
        slot.latest = Mailbox::default();
        Ok(Launch {
            feed: if index == 0 { "A" } else { "B" },
            source,
            stop,
            latest: slot.latest.clone(),
        })
    }
    fn finish(&self, session: &str) {
        if let Ok(mut slots) = self.slots.lock() {
            if let Some(slot) = slots.iter_mut().find(|s| s.session == session) {
                slot.job = None;
            }
        }
    }
    fn idle(&self) -> bool {
        self.slots
            .lock()
            .map(|slots| slots.iter().all(|s| s.job.is_none()))
            .unwrap_or(true)
    }
    fn stop(&self, session: Option<&str>) {
        if session.is_none() {
            self.closing.store(true, Ordering::Release);
        }
        if let Ok(slots) = self.slots.lock() {
            for slot in slots
                .iter()
                .filter(|s| session.is_none_or(|id| s.session == id))
            {
                if let Some(job) = &slot.job {
                    job.stop.store(true, Ordering::Release);
                }
            }
        }
    }
    fn take_preview(&self, session: &str) -> Result<Vec<u8>, String> {
        let slots = self.slots.lock().map_err(|_| "busy")?;
        let Some(slot) = slots.iter().find(|s| s.session == session) else {
            return Ok(vec![]);
        };
        let bytes = slot
            .latest
            .lock()
            .map_err(|_| "busy")?
            .take()
            .unwrap_or_default();
        Ok(bytes)
    }
}

impl Launch {
    fn publish(&self, frame: &Frame, jpeg: Vec<u8>) {
        if let Ok(mut bytes) = serde_json::to_vec(frame) {
            bytes.push(b'\n');
            bytes.extend_from_slice(&jpeg);
            if let Ok(mut preview) = self.latest.lock() {
                *preview = Some(bytes);
            }
        }
    }
    fn run(self, session: &str, settings: Settings) -> Result<Frame, String> {
        let mut command = python(&self.source);
        if self.source.live() {
            command.env("FRAMESCOUT_FEED", self.feed);
        }
        worker::execute(
            command,
            session,
            settings,
            self.stop.clone(),
            self.source.kind != "photo",
            |frame, jpeg| self.publish(frame, jpeg),
        )
    }
}

#[derive(Serialize)]
struct Selection {
    id: u64,
    name: String,
}

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(3)
        .unwrap()
        .to_path_buf()
}

fn read(path: &Path) -> Result<Vec<u8>, String> {
    let mut bytes = Vec::new();
    let limit = 32 * 1024 * 1024;
    std::fs::File::open(path)
        .and_then(|file| file.take(limit + 1).read_to_end(&mut bytes))
        .map_err(|_| "unreadable_photo")?;
    if bytes.len() as u64 > limit || bytes.is_empty() {
        return Err("unreadable_photo".into());
    }
    Ok(bytes)
}

fn select(path: PathBuf, desktop: &Desktop) -> Result<Selection, String> {
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase();
    if !matches!(ext.as_str(), "png" | "jpg" | "jpeg" | "webp") || !path.is_file() {
        return Err("unreadable_photo".into());
    }
    let digest = format!("{:x}", Sha256::digest(read(&path)?));
    let name = path
        .file_name()
        .ok_or("unreadable_photo")?
        .to_string_lossy()
        .into_owned();
    remember(desktop, 0, "photo", path, name, digest)
}

fn remember(
    desktop: &Desktop,
    slot: usize,
    kind: &'static str,
    path: PathBuf,
    name: String,
    digest: String,
) -> Result<Selection, String> {
    let id = desktop.next.fetch_add(1, Ordering::Relaxed) + 1;
    let mut slots = desktop.slots.lock().map_err(|_| "busy")?;
    let target = slots.get_mut(slot).ok_or("bad_request")?;
    if target.job.is_some() {
        return Err("busy".into());
    }
    target.source = Some(Source {
        kind,
        path,
        digest,
        id,
    });
    Ok(Selection { id, name })
}

#[tauri::command]
async fn open_photo(
    sample: bool,
    desktop: State<'_, Desktop>,
) -> Result<Option<Selection>, String> {
    let path = if sample {
        root().join("apps/desktop/public/manhattan.jpg")
    } else {
        let Some(file) = rfd::AsyncFileDialog::new()
            .add_filter("Photos", &["jpg", "jpeg", "png", "webp"])
            .pick_file()
            .await
        else {
            return Ok(None);
        };
        file.path().to_path_buf()
    };
    select(path, &desktop).map(Some)
}

fn selected(desktop: &Desktop, id: u64) -> Result<Source, String> {
    desktop
        .slots
        .lock()
        .map_err(|_| "busy")?
        .iter()
        .filter_map(|s| s.source.as_ref())
        .find(|source| source.id == id)
        .cloned()
        .ok_or_else(|| "source_changed".into())
}

const VIDEO_EXT: &[&str] = &["mp4", "avi", "mov", "mkv", "webm", "m4v"];

#[tauri::command]
async fn open_video(desktop: State<'_, Desktop>) -> Result<Option<Selection>, String> {
    let Some(file) = rfd::AsyncFileDialog::new()
        .add_filter("Videos", VIDEO_EXT)
        .pick_file()
        .await
    else {
        return Ok(None);
    };
    let path = file.path();
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase();
    if !VIDEO_EXT.contains(&ext.as_str()) || !path.is_file() {
        return Err("unreadable_video".into());
    }
    let name = path
        .file_name()
        .ok_or("unreadable_video")?
        .to_string_lossy()
        .into_owned();
    remember(&desktop, 0, "video", path.into(), name, String::new()).map(Some)
}

fn camera_kind(address: &str) -> Result<&'static str, String> {
    if (1..=2).contains(&address.len()) && address.bytes().all(|c| c.is_ascii_digit()) {
        return Ok("webcam");
    }
    if address.len() > 2048
        || address
            .chars()
            .any(|c| c.is_control() || c.is_whitespace() || c == '\\')
    {
        return Err("invalid_camera".into());
    }
    let url = tauri::Url::parse(address).map_err(|_| "invalid_camera")?;
    if !matches!(url.scheme(), "rtsp" | "http" | "https")
        || !address.contains("://")
        || !url.username().is_empty()
        || url.password().is_some()
        || url.host_str().is_none()
    {
        return Err("invalid_camera".into());
    }
    Ok("network")
}

#[tauri::command]
fn select_camera(
    address: String,
    slot: usize,
    desktop: State<'_, Desktop>,
) -> Result<Selection, String> {
    let kind = camera_kind(&address)?;
    let name = if kind == "webcam" {
        format!("Camera {address}")
    } else {
        "Network stream".into()
    };
    remember(&desktop, slot, kind, address.into(), name, String::new())
}

// Simulation never accepts a COM port, path, URL or physical camera index.
fn simulator(scenario: &str, desktop: &Desktop, slot: usize) -> Result<Selection, String> {
    if !matches!(
        scenario,
        "street" | "colors" | "timeout" | "partial" | "disconnect"
    ) {
        return Err("bad_request".into());
    }
    remember(
        desktop,
        slot,
        "nano_sim",
        format!("nano-sim:{scenario}").into(),
        "Nano simulator".into(),
        String::new(),
    )
}

#[tauri::command]
fn select_simulator(
    scenario: String,
    slot: usize,
    desktop: State<'_, Desktop>,
) -> Result<Selection, String> {
    simulator(&scenario, &desktop, slot)
}

#[tauri::command]
fn latest(session: String, desktop: State<'_, Desktop>) -> Result<tauri::ipc::Response, String> {
    Ok(tauri::ipc::Response::new(desktop.take_preview(&session)?))
}

// A separate app-local database per checkout keeps private indexes out of
// source control and prevents one installation displaying another's history.
async fn with_library<T: Send + 'static>(
    app: tauri::AppHandle,
    op: impl FnOnce(&mut library::Library) -> Result<T, library::Error> + Send + 'static,
) -> Result<T, String> {
    let data = app
        .path()
        .app_local_data_dir()
        .map_err(|_| "library_storage")?;
    tauri::async_runtime::spawn_blocking(move || {
        std::fs::create_dir_all(&data)?;
        let key = format!(
            "{:x}",
            Sha256::digest(root().as_os_str().as_encoded_bytes())
        );
        let mut db = library::Library::open(&data.join(format!("runs-{}.sqlite3", &key[..16])))?;
        op(&mut db)
    })
    .await
    .map_err(|_| "library_database")?
    .map_err(library::Error::code)
}

#[tauri::command]
async fn scan_runs(app: tauri::AppHandle, rebuild: bool) -> Result<(), String> {
    with_library(app, move |db| db.refresh(&root().join("outputs"), rebuild)).await
}
#[tauri::command]
async fn list_runs(app: tauri::AppHandle, query: library::Query) -> Result<library::Page, String> {
    with_library(app, move |db| db.list(query)).await
}
#[tauri::command]
async fn get_run(
    app: tauri::AppHandle,
    run_id: String,
    offset: u32,
) -> Result<library::Inspection, String> {
    with_library(app, move |db| db.get(&run_id, offset)).await
}
#[tauri::command]
fn open_run(run_id: String, file: Option<String>) -> Result<(), String> {
    let base = root().join("outputs");
    let mut explorer = Command::new("explorer.exe");
    if let Some(name) = file {
        let path = library::artifact(&base, &run_id, &name).map_err(library::Error::code)?;
        explorer.arg("/select,").arg(path);
    } else {
        explorer.arg(library::folder(&base, &run_id).map_err(library::Error::code)?);
    }
    explorer.spawn().map_err(|_| "output_failed")?;
    Ok(())
}
#[tauri::command]
async fn run_image(run_id: String) -> Result<tauri::ipc::Response, String> {
    let path = library::artifact(&root().join("outputs"), &run_id, "image.jpg")
        .map_err(library::Error::code)?;
    Ok(tauri::ipc::Response::new(read(&path)?))
}

#[tauri::command]
async fn preview(id: u64, desktop: State<'_, Desktop>) -> Result<tauri::ipc::Response, String> {
    let source = selected(&desktop, id)?;
    if source.kind != "photo" {
        return Err("unreadable_photo".into());
    }
    let bytes = read(&source.path)?;
    if format!("{:x}", Sha256::digest(&bytes)) != source.digest {
        return Err("source_changed".into());
    }
    Ok(tauri::ipc::Response::new(bytes))
}

fn python(source: &Source) -> Command {
    let project = root();
    let mut cmd = Command::new(project.join(".venv/Scripts/python.exe"));
    cmd.current_dir(&project)
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME")
        .env("FRAMESCOUT_PROTOCOL", "2")
        .env("FRAMESCOUT_KIND", source.kind)
        .env("FRAMESCOUT_SOURCE", &source.path)
        .env("FRAMESCOUT_DIGEST", &source.digest)
        .args(["-u", "-m", "framescout.worker"]);
    cmd
}

#[tauri::command]
async fn run_session(
    id: u64,
    session: String,
    settings: Settings,
    desktop: State<'_, Desktop>,
) -> Result<Frame, String> {
    if session.is_empty()
        || session.len() > 64
        || !session
            .bytes()
            .all(|v| v.is_ascii_alphanumeric() || v == b'-')
    {
        return Err("bad_request".into());
    }
    let launch = desktop.begin(id, &session)?;
    let job_id = session.clone();
    let result = tauri::async_runtime::spawn_blocking(move || launch.run(&job_id, settings)).await;
    desktop.finish(&session);
    result.map_err(|_| "worker_exited")?
}

#[tauri::command]
fn cancel(session: String, desktop: State<'_, Desktop>) {
    desktop.stop(Some(&session));
}

fn main() {
    tauri::Builder::default()
        .manage(Desktop::default())
        .invoke_handler(tauri::generate_handler![
            open_photo,
            preview,
            open_video,
            select_camera,
            select_simulator,
            latest,
            open_run,
            scan_runs,
            list_runs,
            get_run,
            run_image,
            run_session,
            cancel
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                let state = window.state::<Desktop>();
                let already_closing = state.closing.load(Ordering::Acquire);
                state.stop(None);
                if state.idle() {
                    return;
                }
                api.prevent_close();
                if already_closing {
                    return;
                }
                // Keep the event loop responsive while both workers finalize.
                let window = window.clone();
                std::thread::spawn(move || {
                    let deadline = std::time::Instant::now() + worker::shutdown_budget();
                    while !window.state::<Desktop>().idle() && std::time::Instant::now() < deadline
                    {
                        std::thread::sleep(std::time::Duration::from_millis(20));
                    }
                    let _ = window.destroy();
                });
            }
        })
        .run(tauri::generate_context!())
        .expect("Could not start FrameScout");
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, Instant};
    pub(super) fn settings() -> Settings {
        Settings {
            model: "yolo26n".into(),
            confidence: 0.25,
            people: false,
            device: "cpu".into(),
            size: 640,
            position: 0.5,
            save: false,
            mode: "detect".into(),
        }
    }
    fn fake(code: &str) -> Command {
        let mut cmd = Command::new(root().join(".venv/Scripts/python.exe"));
        cmd.args(["-u", "-c", code]);
        cmd
    }
    #[test]
    fn selection_invalidates_the_previous_id() {
        let state = Desktop::default();
        let file = root().join("packages/contracts/empty.png");
        let first = select(file.clone(), &state).unwrap();
        let second = select(file, &state).unwrap();
        assert!(selected(&state, first.id).is_err());
        assert!(selected(&state, second.id).is_ok());
    }
    #[test]
    fn fake_worker_failure_and_cancel() {
        for (code, reason) in [
            ("input();print('junk')", "invalid_response"),
            ("input()", "worker_exited"),
        ] {
            let result = worker::execute(
                fake(code),
                "s",
                settings(),
                Arc::default(),
                false,
                |_, _| {},
            );
            assert_eq!(result.unwrap_err(), reason);
        }
        let stop = Arc::new(AtomicBool::new(false));
        let flag = stop.clone();
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(400));
            flag.store(true, Ordering::Release)
        });
        let start = Instant::now();
        let result = worker::execute(
            fake("import time;input();time.sleep(20)"),
            "s",
            settings(),
            stop,
            false,
            |_, _| {},
        );
        assert_eq!(result.unwrap_err(), "interrupted");
        assert!(start.elapsed() < Duration::from_secs(5));
    }
    #[test]
    #[ignore = "requires the local checkpoint and Python environment"]
    fn repeat_real_photo() {
        let state = Desktop::default();
        for (path, count) in [
            ("apps/desktop/public/manhattan.jpg", 13),
            ("packages/contracts/empty.png", 0),
        ] {
            let file = select(root().join(path), &state).unwrap();
            let source = selected(&state, file.id).unwrap();
            let result = worker::execute(
                python(&source),
                "real",
                settings(),
                Arc::default(),
                false,
                |_, _| {},
            )
            .unwrap();
            assert_eq!(
                serde_json::to_value(result).unwrap()["objects"]
                    .as_array()
                    .unwrap()
                    .len(),
                count
            );
        }
    }

    #[test]
    fn restricts_camera_sources() {
        for a in [
            "0",
            "12",
            "https://camera.local/feed",
            "rtsp://192.168.1.12:554/live",
        ] {
            assert!(camera_kind(a).is_ok());
        }
        for a in [
            "-1",
            "100",
            "file:///secret",
            "rtsp://user:pass@host/path",
            "a.mp4",
            "http://",
            "http://foo\nbar",
        ] {
            assert!(camera_kind(a).is_err());
        }
    }

    #[test]
    #[ignore = "requires local weights and a clip via FRAMESCOUT_TEST_CLIP"]
    fn real_clip() {
        let Some(path) = std::env::var_os("FRAMESCOUT_TEST_CLIP") else {
            return;
        };
        let source = Source {
            path: path.into(),
            kind: "video",
            digest: String::new(),
            id: 1,
        };
        let mut options = settings();
        options.mode = "vertical".into();
        options.people = true;
        options.device = std::env::var("FRAMESCOUT_TEST_DEVICE").unwrap_or("cpu".into());
        let stop = Arc::new(AtomicBool::new(false));
        let stopped = worker::execute(
            python(&source),
            "cancel",
            options.clone(),
            stop.clone(),
            true,
            |_, _| stop.store(true, Ordering::Release),
        );
        assert_eq!(stopped.unwrap_err(), "stopped");
        let mut frames = 0;
        let mut tracked = false;
        let final_frame = worker::execute(
            python(&source),
            "clip",
            options.clone(),
            Arc::default(),
            true,
            |f, jpeg| {
                frames += 1;
                assert_eq!(f.frame, frames);
                assert!(jpeg.len() > 100);
                tracked |= f.objects.iter().any(|o| o.track_id.is_some());
            },
        )
        .unwrap();
        println!(
            "{} frames on {}. Crossings {:?}",
            frames, final_frame.device, final_frame.crossings
        );
        assert!(tracked && frames > 1);
        if options.device == "cuda" {
            assert_eq!(final_frame.device, "cuda:0");
        }
        if options.device == "cpu" {
            assert_eq!(final_frame.device, "cpu");
        }
        if let Ok(expected) = std::env::var("FRAMESCOUT_TEST_FRAMES") {
            assert_eq!(frames, expected.parse::<u64>().unwrap());
        }
    }

    #[test]
    fn simulator_is_separate_from_physical_sources() {
        let state = Desktop::default();
        for case in ["street", "colors", "disconnect", "partial", "timeout"] {
            let id = simulator(case, &state, 0).unwrap().id;
            let source = selected(&state, id).unwrap();
            assert_eq!(source.kind, "nano_sim");
            assert_eq!(source.path, PathBuf::from(format!("nano-sim:{case}")));
        }
        for value in [
            "0",
            "nano:COM1",
            "COM9",
            "file.mp4",
            "http://camera.local",
            "../street",
        ] {
            assert!(simulator(value, &state, 0).is_err());
        }
        for value in ["nano:COM1", "nano-sim:street"] {
            assert!(camera_kind(value).is_err());
        }
    }

    #[test]
    #[ignore = "requires local YOLO26n weights"]
    fn simulated_loss_and_restart() {
        let state = Desktop::default();
        for (scenario, expected) in [("disconnect", "nano_disconnect"), ("street", "stopped")] {
            let id = simulator(scenario, &state, 0).unwrap().id;
            let source = selected(&state, id).unwrap();
            let stop = Arc::new(AtomicBool::new(false));
            let mut frames = 0;
            let mut tracked = false;
            let mut options = settings();
            options.size = 320;
            options.mode = "track".into();
            let result = worker::execute(
                python(&source),
                scenario,
                options,
                stop.clone(),
                true,
                |f, jpeg| {
                    frames += 1;
                    let data = serde_json::to_value(f).unwrap();
                    assert_eq!(
                        (data["width"].as_u64(), data["height"].as_u64()),
                        (Some(160), Some(120))
                    );
                    assert_eq!(f.frame, frames);
                    assert!(data["age_ms"].is_number() && data["run_id"].is_null());
                    tracked |= f.objects.iter().any(|o| o.track_id.is_some());
                    assert!(jpeg.len() > 100);
                    if scenario == "street" && frames >= 4 || frames > 12 {
                        stop.store(true, Ordering::Release);
                    }
                },
            );
            assert_eq!(result.unwrap_err(), expected);
            assert!(tracked);
            if scenario == "disconnect" {
                assert_eq!(frames, 10);
            } else {
                assert!(frames >= 4);
            }
        }
    }

    #[test]
    fn isolation_and_shutdown() {
        let state = Desktop::default();
        let a = simulator("street", &state, 0).unwrap().id;
        let b = simulator("colors", &state, 1).unwrap().id;
        assert!(simulator("street", &state, 2).is_err());
        let one = state.begin(a, "one").unwrap();
        assert!(state.begin(b, "one").is_err());
        let two = state.begin(b, "two").unwrap();
        assert!(state.begin(a, "third").is_err());
        assert!(simulator("colors", &state, 0).is_err());
        *one.latest.lock().unwrap() = Some(vec![1]);
        *two.latest.lock().unwrap() = Some(vec![2]);
        assert!(state.take_preview("foreign").unwrap().is_empty());
        assert_eq!(state.take_preview("two").unwrap(), vec![2]);
        assert_eq!(state.take_preview("one").unwrap(), vec![1]);
        state.stop(Some("one"));
        assert!(one.stop.load(Ordering::Acquire));
        assert!(!two.stop.load(Ordering::Acquire));
        state.finish("one");
        let retry = state.begin(a, "retry").unwrap();
        *one.latest.lock().unwrap() = Some(vec![3]);
        assert!(state.take_preview("retry").unwrap().is_empty());
        state.stop(Some("one"));
        assert!(!retry.stop.load(Ordering::Acquire));
        state.stop(None);
        assert!(two.stop.load(Ordering::Acquire) && retry.stop.load(Ordering::Acquire));
        state.finish("two");
        assert!(!state.idle());
        state.finish("retry");
        assert!(state.idle());
        assert!(state.begin(b, "closed").is_err());
    }
    #[test]
    fn duplicate_devices_and_files_are_exclusive() {
        for (kind, a, b) in [
            ("webcam", "0", "00"),
            ("network", "http://cam/live", "http://CAM:80/live"),
        ] {
            let state = Desktop::default();
            let first = remember(&state, 0, kind, a.into(), "A".into(), String::new())
                .unwrap()
                .id;
            let other = remember(&state, 1, kind, b.into(), "B".into(), String::new())
                .unwrap()
                .id;
            let _launch = state.begin(first, "one").unwrap();
            assert_eq!(
                state.begin(other, "two").err().as_deref(),
                Some("source_busy")
            );
            state.finish("one");
            let _launch = state.begin(other, "two").unwrap();
            let file = select(root().join("packages/contracts/empty.png"), &state).unwrap();
            assert!(state.begin(file.id, "photo").is_err());
        }
    }
    #[test]
    #[ignore = "requires local YOLO26n weights"]
    fn two_live_workers_recover_independently() {
        let state = Desktop::default();
        let failed = state
            .begin(simulator("disconnect", &state, 0).unwrap().id, "fault")
            .unwrap();
        let steady = state
            .begin(simulator("street", &state, 1).unwrap().id, "steady")
            .unwrap();
        let mut config = settings();
        config.size = 320;
        config.mode = "track".into();
        let other = config.clone();
        let bg = std::thread::spawn(move || steady.run("steady", other));
        let fault = failed.run("fault", config);
        state.finish("fault");
        let last = state.take_preview("fault").unwrap();
        // The other feed must advance after the first one is gone.
        let _ = state.take_preview("steady");
        let mut received = 0;
        for _ in 0..200 {
            if !state.take_preview("steady").unwrap().is_empty() {
                received += 1;
            }
            if received >= 2 {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        state.stop(Some("steady"));
        let result = bg.join().unwrap();
        state.finish("steady");
        assert_eq!(fault.unwrap_err(), "nano_disconnect");
        let header: serde_json::Value =
            serde_json::from_slice(last.split(|b| *b == b'\n').next().unwrap()).unwrap();
        assert_eq!(header["frame"], 10);
        assert_eq!(received, 2);
        assert_eq!(result.unwrap_err(), "stopped");
    }
}
