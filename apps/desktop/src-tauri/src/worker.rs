use serde::{Deserialize, Serialize};
use serde_json::json;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Child, Command, Stdio};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    mpsc, Arc,
};
use std::time::{Duration, Instant};

const STOP: Duration = Duration::from_secs(3);
const COLD_CUDA_STOP: Duration = Duration::from_secs(8);
const REAP: Duration = Duration::from_secs(5);
pub fn shutdown_budget() -> Duration {
    COLD_CUDA_STOP + REAP + Duration::from_millis(500)
}

#[derive(Clone, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct Settings {
    pub model: String,
    pub confidence: f64,
    pub people: bool,
    pub device: String,
    pub size: u32,
    pub mode: String,
    pub position: f64,
    pub save: bool,
}

impl Settings {
    pub fn validate(&self) -> Result<(), String> {
        if !matches!(self.model.as_str(), "yolo26n" | "yolo26s")
            || !(0.05..=0.95).contains(&self.confidence)
            || !(0.05..=0.95).contains(&self.position)
            || !matches!(self.size, 320 | 480 | 640 | 960 | 1280)
            || !matches!(self.device.as_str(), "auto" | "cpu" | "cuda")
            || !matches!(
                self.mode.as_str(),
                "detect" | "track" | "horizontal" | "vertical"
            )
        {
            return Err("bad_request".into());
        }
        Ok(())
    }
}

#[derive(Debug, Serialize, Deserialize)]
pub struct Detection {
    label: String,
    pub track_id: Option<u64>,
    confidence: f64,
    xyxy: [f64; 4],
}

#[derive(Debug, Serialize, Deserialize)]
pub struct Frame {
    width: u32,
    height: u32,
    pub objects: Vec<Detection>,
    pub frame: u64,
    pub device: String,
    dropped: u64,
    age_ms: Option<f64>,
    pub crossings: std::collections::BTreeMap<String, u64>,
    run_id: Option<String>,
    preview_bytes: usize,
    processing_ms: f64,
}

#[derive(Deserialize)]
struct Event {
    v: u32,
    seq: u32,
    session_id: String,
    #[serde(flatten)]
    message: Message,
}

#[derive(Deserialize)]
#[serde(tag = "event", rename_all = "snake_case")]
enum Message {
    Hello {
        devices: Vec<String>,
        models: Vec<String>,
    },
    Ready,
    Frame(Frame),
    Error {
        code: String,
    },
    Finished {
        status: String,
    },
}

#[derive(Default)]
struct Protocol {
    seq: u32,
    ready: bool,
    streaming: bool,
    result: Option<Frame>,
    failure: Option<String>,
    done: bool,
}
impl Protocol {
    fn stop_budget(&self) -> Duration {
        // CUDA can lazily import PyTorch modules while frame two is in
        // flight. Use the actual device, including when Auto selected it.
        if self.streaming
            && self
                .result
                .as_ref()
                .is_some_and(|f| f.frame == 1 && matches!(f.device.as_str(), "cuda" | "cuda:0"))
        {
            COLD_CUDA_STOP
        } else {
            STOP
        }
    }

    fn receive(&mut self, e: Event, id: &str, model: &str) -> Result<(), String> {
        if self.done
            || e.v != 2
            || e.seq != self.seq + 1
            || e.session_id != if self.seq == 0 { "" } else { id }
        {
            return Err("invalid_response".into());
        }
        self.seq = e.seq;
        let pending = self.failure.is_none();
        match e.message {
            Message::Hello { devices, models }
                if self.seq == 1
                    && devices.iter().any(|d| d == "cpu")
                    && models.iter().any(|m| m == model) => {}
            Message::Ready if self.seq == 2 => self.ready = true,
            Message::Frame(frame) if self.ready && pending => {
                if frame.frame != self.result.as_ref().map_or(1, |last| last.frame + 1)
                    || (self.result.is_some() && !self.streaming)
                    || self.streaming != (frame.preview_bytes > 0)
                    || !matches!(frame.device.as_str(), "cpu" | "cuda:0" | "cuda")
                    || frame.processing_ms < 0.0
                    || frame.age_ms.is_some_and(|age| age < 0.0)
                    || frame.width == 0
                    || frame.height == 0
                    || frame.objects.len() > 1000
                    || frame.objects.iter().any(|o| {
                        o.label.len() > 100
                            || !(0.0..=1.0).contains(&o.confidence)
                            || o.xyxy[0] > o.xyxy[2]
                            || o.xyxy[1] > o.xyxy[3]
                    })
                {
                    return Err("invalid_response".into());
                }
                self.result = Some(frame);
            }
            Message::Error { code } if self.seq > 1 && pending => self.failure = Some(code),
            Message::Finished { status } if self.seq > 1 => {
                match status.as_str() {
                    "completed" if pending && self.result.is_some() => (),
                    "stopped" if pending => self.failure = Some("stopped".into()),
                    "failed" if self.failure.is_some() => (),
                    _ => return Err("invalid_response".into()),
                }
                self.done = true;
            }
            _ => return Err("invalid_response".into()),
        }
        Ok(())
    }
}

/// The Windows venv launcher can spawn a second interpreter. Keep both in a
/// kill-on-close job so a timeout or an abrupt host shutdown releases the tree.
#[cfg(windows)]
fn contain(child: &Child) -> Result<std::os::windows::io::OwnedHandle, String> {
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use windows_sys::Win32::System::JobObjects::*;
    // SAFETY: CreateJobObjectW returns a new owned handle. On success it is
    // transferred exactly once. The limit structure is live for the whole call.
    unsafe {
        let raw = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if raw.is_null() {
            return Err("worker_unavailable".into());
        }
        let job = OwnedHandle::from_raw_handle(raw);
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            raw,
            JobObjectExtendedLimitInformation,
            (&info as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
            std::mem::size_of_val(&info) as u32,
        ) == 0
            || AssignProcessToJobObject(raw, child.as_raw_handle()) == 0
        {
            return Err("worker_unavailable".into());
        }
        Ok(job)
    }
}

struct Guard(Child);
impl Drop for Guard {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

// Each frame header is immediately followed by its length-delimited JPEG.
// Never scan for a delimiter inside binary data or allocate an unbounded payload.
fn read_packet(reader: &mut impl BufRead) -> Result<Option<(Event, Vec<u8>)>, String> {
    let mut line = Vec::new();
    let n = reader
        .by_ref()
        .take(262145)
        .read_until(b'\n', &mut line)
        .map_err(|_| "worker_exited")?;
    if n == 0 {
        return Ok(None);
    }
    if n > 262144 || !line.ends_with(b"\n") {
        return Err("invalid_response".into());
    }
    let event: Event = serde_json::from_slice(&line).map_err(|_| "invalid_response")?;
    let mut jpeg = Vec::new();
    if let Message::Frame(f) = &event.message {
        if f.preview_bytes > 4 * 1024 * 1024 {
            return Err("invalid_response".into());
        }
        if f.preview_bytes > 0 {
            jpeg.resize(f.preview_bytes, 0);
            reader
                .read_exact(&mut jpeg)
                .map_err(|_| "invalid_response")?;
            if !jpeg.starts_with(&[255, 216]) || !jpeg.ends_with(&[255, 217]) {
                return Err("invalid_response".into());
            }
        }
    }
    Ok(Some((event, jpeg)))
}

pub fn execute(
    mut cmd: Command,
    id: &str,
    settings: Settings,
    stop: Arc<AtomicBool>,
    streaming: bool,
    mut preview: impl FnMut(&Frame, Vec<u8>),
) -> Result<Frame, String> {
    settings.validate()?;
    if !streaming && (settings.mode != "detect" || settings.save) {
        return Err("bad_request".into());
    }
    if stop.load(Ordering::Acquire) {
        return Err("stopped".into());
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    let mut child = Guard(
        cmd.stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "worker_unavailable")?,
    );
    #[cfg(windows)]
    let _job = contain(&child.0)?;
    let mut input = child.0.stdin.take();
    let output = child.0.stdout.take().ok_or("worker_unavailable")?;
    let start = json!({"v":2,"command":"start","source_id":"selected","model_id":settings.model,
        "device":settings.device,"size":settings.size,"mode":settings.mode,"position":settings.position,"save":settings.save,
        "request_id":"detect","session_id":id,"confidence":settings.confidence,"people":settings.people});
    writeln!(input.as_mut().ok_or("worker_unavailable")?, "{start}")
        .map_err(|_| "worker_exited")?;
    let (tx, rx) = mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let mut reader = BufReader::new(output);
        loop {
            match read_packet(&mut reader) {
                Ok(Some(packet)) => {
                    if tx.send(Ok(packet)).is_err() {
                        break;
                    }
                }
                Ok(None) => break,
                Err(error) => {
                    let _ = tx.send(Err(error));
                    break;
                }
            }
        }
    });
    let mut state = Protocol {
        streaming,
        ..Default::default()
    };
    let mut deadline = Instant::now() + Duration::from_secs(120);
    let mut stopping = false;
    loop {
        if stop.load(Ordering::Acquire) && !stopping && !state.done {
            stopping = true;
            deadline = Instant::now() + state.stop_budget();
            let cancel = json!({"v":2,"session_id":id,"request_id":"cancel","command":"stop"});
            if let Some(pipe) = input.as_mut() {
                let _ = writeln!(pipe, "{cancel}");
            }
        }
        if Instant::now() >= deadline {
            // Only a cooperative stop can acknowledge cleanup. A forced exit
            // is an interruption even if no recording was requested.
            return Err(if stopping { "interrupted" } else { "timeout" }.into());
        }
        match rx.recv_timeout(Duration::from_millis(30)) {
            Ok(packet) => {
                let (event, jpeg) = packet?;
                state.receive(event, id, &settings.model)?;
                if !jpeg.is_empty() {
                    preview(state.result.as_ref().ok_or("invalid_response")?, jpeg);
                }
                if state.done {
                    drop(input.take());
                    deadline = Instant::now() + REAP;
                } else if !stopping {
                    deadline = Instant::now() + Duration::from_secs(120);
                }
            }
            Err(mpsc::RecvTimeoutError::Timeout) => continue,
            Err(mpsc::RecvTimeoutError::Disconnected) => break,
        }
    }
    if !state.done {
        return Err("worker_exited".into());
    }
    while let Some(remaining) = deadline.checked_duration_since(Instant::now()) {
        if let Some(status) = child.0.try_wait().map_err(|_| "worker_exited")? {
            if status.success() {
                if let Some(code) = state.failure {
                    return Err(code);
                }
                return state.result.ok_or_else(|| "invalid_response".into());
            }
            return Err("worker_exited".into());
        }
        std::thread::sleep(remaining.min(Duration::from_millis(15)));
    }
    Err(if stopping { "interrupted" } else { "timeout" }.into())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_bad_streams() {
        for bad in [
            r#"not-json"#,
            r#"{"v":1,"seq":2,"session_id":"","event":"ready"}"#,
            r#"{"v":1,"seq":1,"session_id":"","event":"hello","devices":["cpu"],"models":["yolo26n"]}"#,
        ] {
            let result = serde_json::from_str(bad)
                .map_err(|_| "invalid_response".to_string())
                .and_then(|event| Protocol::default().receive(event, "abc", "yolo26n"));
            assert!(result.is_err());
        }
    }
    #[test]
    fn validates_session_and_terminal_event() {
        let mut state = Protocol::default();
        for value in [
            json!({"v":2,"seq":1,"session_id":"","event":"hello","devices":["cpu"],"models":["yolo26n"]}),
            json!({"v":2,"seq":2,"session_id":"s","event":"ready"}),
            json!({"v":2,"seq":3,"session_id":"s","event":"frame","width":320,"height":240,"objects":[],"processing_ms":1.0,"device":"cpu","preview_bytes":0,"frame":1,"crossings":{},"dropped":0}),
            json!({"v":2,"seq":4,"session_id":"s","event":"finished","status":"completed"}),
        ] {
            state
                .receive(serde_json::from_value(value).unwrap(), "s", "yolo26n")
                .unwrap();
        }
        assert!(state.done && state.result.unwrap().objects.is_empty());
    }

    fn frame_header(frame: u64, n: usize) -> serde_json::Value {
        json!({"v":2,"seq":frame+2,"session_id":"s","event":"frame","width":320,"height":240,"objects":[],"processing_ms":1.0,"device":"cpu","preview_bytes":n,"frame":frame,"crossings":{},"dropped":0,"run_id":null,"age_ms":null})
    }

    #[test]
    fn extended_stop_only_during_cuda_startup() {
        let mut state = Protocol {
            streaming: true,
            ..Default::default()
        };
        assert_eq!(state.stop_budget(), STOP);
        state.result = Some(serde_json::from_value(frame_header(1, 5)).unwrap());
        assert_eq!(state.stop_budget(), STOP);
        state.result.as_mut().unwrap().device = "cuda:0".into();
        assert_eq!(state.stop_budget(), COLD_CUDA_STOP);
        state.result.as_mut().unwrap().frame = 2;
        assert_eq!(state.stop_budget(), STOP);
    }

    #[test]
    fn binary_reader_bounds_and_alignment() {
        for n in [3, 5, 6, 4194305] {
            let mut bytes = format!("{}\n", frame_header(1, n)).into_bytes();
            bytes.extend_from_slice(&[255, 216, 10, 217]);
            assert!(read_packet(&mut bytes.as_slice()).is_err());
        }
        let mut bytes = Vec::new();
        for frame in 1..=2 {
            writeln!(bytes, "{}", frame_header(frame, 5)).unwrap();
            bytes.extend_from_slice(&[255, 216, 10, 255, 217]);
        }
        let mut source = bytes.as_slice();
        let mut state = Protocol {
            seq: 2,
            ready: true,
            streaming: true,
            ..Default::default()
        };
        for _ in 1..=2 {
            let (event, data) = read_packet(&mut source).unwrap().unwrap();
            state.receive(event, "s", "yolo26n").unwrap();
            assert_eq!(data.len(), 5);
        }
        assert!(read_packet(&mut source).unwrap().is_none());
        let mut skipped = frame_header(4, 5);
        skipped["seq"] = json!(5);
        assert!(state
            .receive(serde_json::from_value(skipped).unwrap(), "s", "yolo26n")
            .is_err());
    }
}
