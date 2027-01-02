//! A disposable index over portable, read-only recording folders.
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    fs::{self, File},
    io::{BufRead, BufReader, Read},
    path::{Path, PathBuf},
    time::{Duration, UNIX_EPOCH},
};
use time::{macros::format_description, PrimitiveDateTime};

const FILES: [&str; 4] = ["summary.json", "detections.jsonl", "image.jpg", "video.mp4"];
const SOURCES: [&str; 7] = [
    "photo", "video", "webcam", "network", "nano", "nano_sim", "unknown",
];
const LIMIT: u32 = 40;
const MAX_LINE: u64 = 1024 * 1024;
type Totals = BTreeMap<String, u64>;

#[derive(Debug)]
pub enum Error {
    Database,
    Storage,
    Schema,
    Missing,
    Invalid,
}
impl From<rusqlite::Error> for Error {
    fn from(_: rusqlite::Error) -> Self {
        Self::Database
    }
}
impl From<std::io::Error> for Error {
    fn from(_: std::io::Error) -> Self {
        Self::Storage
    }
}
impl From<serde_json::Error> for Error {
    fn from(_: serde_json::Error) -> Self {
        Self::Database
    }
}
impl Error {
    pub fn code(self) -> String {
        match self {
            Self::Database => "library_database",
            Self::Storage => "library_storage",
            Self::Schema => "library_schema",
            Self::Missing => "run_missing",
            Self::Invalid => "bad_query",
        }
        .into()
    }
}
type Result<T> = std::result::Result<T, Error>;

fn valid_id(id: &str) -> bool {
    id.len() == 22
        && id.is_ascii()
        && PrimitiveDateTime::parse(
            id,
            format_description!("[year][month][day]-[hour][minute][second]-[subsecond digits:6]"),
        )
        .is_ok()
}

// Never follow symbolic links or NTFS junctions outside outputs.
fn linked(meta: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::FileTypeExt;
        if meta.file_type().is_symlink_dir() || meta.file_type().is_symlink_file() {
            return true;
        }
    }
    meta.file_type().is_symlink()
}

pub fn folder(root: &Path, id: &str) -> Result<PathBuf> {
    if !valid_id(id) {
        return Err(Error::Invalid);
    }
    let candidate = root.join(id);
    for dir in [root, candidate.as_path()] {
        let meta = dir.symlink_metadata().map_err(|_| Error::Missing)?;
        if !meta.is_dir() || linked(&meta) {
            return Err(Error::Missing);
        }
    }
    if candidate.canonicalize()?.parent() != Some(root.canonicalize()?.as_path()) {
        return Err(Error::Missing);
    }
    Ok(candidate)
}

pub fn artifact(root: &Path, id: &str, name: &str) -> Result<PathBuf> {
    if !FILES.contains(&name) {
        return Err(Error::Invalid);
    }
    let dir = folder(root, id)?;
    let path = dir.join(name);
    let meta = path.symlink_metadata().map_err(|_| Error::Missing)?;
    if !meta.is_file()
        || linked(&meta)
        || path.canonicalize()?.parent() != Some(dir.canonicalize()?.as_path())
    {
        return Err(Error::Missing);
    }
    Ok(path)
}

#[derive(Serialize, Deserialize, Debug)]
struct Artifact {
    name: String,
    bytes: u64,
}
fn inventory(path: &Path) -> Result<(Vec<Artifact>, String)> {
    let mut files = vec![];
    let mut fingerprint = String::new();
    for name in FILES {
        let meta = match path.join(name).symlink_metadata() {
            Ok(m) => m,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
            Err(e) => return Err(e.into()),
        };
        if !meta.is_file() || linked(&meta) {
            continue;
        }
        let stamp = meta
            .modified()?
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let bytes = meta.len();
        fingerprint.push_str(&format!("{name}/{bytes}/{stamp};"));
        files.push(Artifact {
            name: name.into(),
            bytes,
        });
    }
    Ok((files, fingerprint))
}

#[derive(Deserialize, Serialize, Debug, Default)]
#[serde(default)]
struct Settings {
    source_type: String,
    simulation: Option<String>,
    feed: Option<String>,
    model: String,
    device: String,
    size: Option<u32>,
    confidence: Option<f64>,
    people: Option<bool>,
    track: Option<bool>,
    line: Option<String>,
    position: Option<f64>,
}
#[derive(Deserialize, Debug)]
struct Summary {
    schema: u32,
    status: String,
    settings: Settings,
    frames: u64,
    peak_objects: u64,
    mean_processing_ms: Option<f64>,
    elapsed_seconds: Option<f64>,
    crossings: Totals,
    dropped: Option<u64>,
}
#[derive(Deserialize)]
struct Event {
    track_id: u64,
    label: String,
    direction: String,
}
#[derive(Deserialize)]
struct Record {
    frame: u64,
    counts: Totals,
    #[serde(default)]
    events: Vec<Event>,
    crossings: Option<Totals>,
    dropped: Option<u64>,
}
#[derive(Serialize, Deserialize, Debug, Default)]
pub struct Details {
    id: String,
    status: String,
    settings: Settings,
    inferred_source: bool,
    frames: Option<u64>,
    peak: Option<u64>,
    mean_ms: Option<f64>,
    seconds: Option<f64>,
    dropped: Option<u64>,
    crossings: Option<Totals>,
    class_peaks: Totals,
    files: Vec<Artifact>,
    warnings: Vec<String>,
}
#[derive(Serialize, Debug)]
struct Crossing {
    frame: u64,
    track_id: u64,
    label: String,
    direction: String,
}
#[derive(Serialize, Debug)]
pub struct Inspection {
    run: Details,
    events: Vec<Crossing>,
    event_count: u64,
}

fn direction(key: &str) -> bool {
    matches!(key, "left" | "right" | "up" | "down")
}

fn inspect(db: &Connection, id: &str, path: &Path, files: Vec<Artifact>) -> Result<Details> {
    let mut d = Details {
        id: id.into(),
        files,
        ..Default::default()
    };
    let size = |name: &str| d.files.iter().find(|f| f.name == name).map(|f| f.bytes);
    let summary_size = size(FILES[0]);
    let log_size = size(FILES[1]);
    let photo = size(FILES[2]);
    let video = size(FILES[3]);
    let summary = if summary_size.is_some_and(|n| n <= MAX_LINE) {
        let file = File::open(path.join(FILES[0]))?;
        serde_json::from_reader::<_, Summary>(file.take(MAX_LINE + 1))
            .ok()
            .filter(|s| {
                s.schema == 1
                    && s.frames <= i64::MAX as u64
                    && s.crossings.keys().all(|k| direction(k))
                    && matches!(
                        s.status.as_str(),
                        "running" | "failed" | "completed" | "stopped"
                    )
            })
    } else {
        None
    };
    if let Some(s) = summary {
        d.status = s.status;
        d.settings = s.settings;
        d.frames = Some(s.frames);
        d.peak = Some(s.peak_objects);
        d.mean_ms = s.mean_processing_ms;
        d.seconds = s.elapsed_seconds;
        d.dropped = s.dropped;
        d.crossings = Some(s.crossings);
        if d.status == "running" {
            d.warnings.push(
                "No final summary. The session may still be recording or was interrupted.".into(),
            );
        }
    } else if summary_size.is_some() {
        d.status = "partial".into();
        d.warnings
            .push("Unreadable or unsupported summary. Showing recoverable log data.".into());
    } else {
        d.status = "legacy".into();
        d.warnings
            .push("No summary. Values come from the detection log and available media.".into());
    }
    if !SOURCES.contains(&d.settings.source_type.as_str()) {
        d.inferred_source = true;
        d.settings.source_type = if photo.is_some() {
            "photo"
        } else if video.is_some() {
            "video"
        } else {
            "unknown"
        }
        .into();
    }
    // Schema 1 records the model basename. Never expose a supplied path in search.
    d.settings.model = d
        .settings
        .model
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or("")
        .chars()
        .take(128)
        .collect();
    let media = if d.settings.source_type == "photo" {
        photo
    } else {
        video
    };
    if !media.is_some_and(|n| n > 0) {
        d.warnings.push("Media is missing or empty.".into());
    }
    let Some(log_size) = log_size else {
        d.warnings.push("Detection log is missing.".into());
        return Ok(d);
    };
    let mut reader = BufReader::new(File::open(path.join(FILES[1]))?.take(log_size));
    let mut insert = db.prepare(
        "INSERT INTO crossings(run_id,frame,ordinal,track_id,label,direction) VALUES (?,?,?,?,?,?)",
    )?;
    let mut buffer = Vec::new();
    let mut frames = 0;
    let mut peak = 0;
    let mut totals = None;
    let mut drops = None;
    let mut event_counts = Totals::new();
    loop {
        buffer.clear();
        if reader
            .by_ref()
            .take(MAX_LINE + 1)
            .read_until(b'\n', &mut buffer)?
            == 0
        {
            break;
        }
        let parsed = serde_json::from_slice::<Record>(&buffer)
            .ok()
            .filter(|row| {
                buffer.len() <= MAX_LINE as usize
                    && row.frame == frames + 1
                    && row.counts.len() <= 1024
                    && row
                        .counts
                        .iter()
                        .all(|(key, n)| key.len() <= 128 && *n <= 1_000_000)
                    && row
                        .crossings
                        .as_ref()
                        .is_none_or(|t| t.keys().all(|key| direction(key)))
                    && row.events.iter().all(|e| {
                        direction(&e.direction)
                            && e.label.len() <= 128
                            && e.track_id <= i64::MAX as u64
                    })
            });
        let Some(row) = parsed else {
            d.warnings.push(format!(
                "Log incomplete after frame {frames}. Only the valid prefix is indexed."
            ));
            break;
        };
        frames = row.frame;
        peak = peak.max(row.counts.values().sum::<u64>());
        for (label, n) in row.counts {
            if d.class_peaks.len() < 1024 || d.class_peaks.contains_key(&label) {
                let value = d.class_peaks.entry(label).or_default();
                *value = (*value).max(n);
            }
        }
        drops = row.dropped;
        totals = row.crossings;
        for (ordinal, event) in row.events.iter().enumerate() {
            insert.execute(params![
                id,
                frames,
                ordinal as i64,
                event.track_id,
                event.label,
                event.direction
            ])?;
            *event_counts.entry(event.direction.clone()).or_default() += 1;
        }
    }
    if d.frames.is_none() || d.status == "running" {
        if frames > 0 {
            d.frames = Some(frames);
            d.peak = Some(peak);
            d.dropped = drops;
            d.crossings =
                totals.or_else(|| (!event_counts.is_empty()).then(|| event_counts.clone()));
        }
    } else if d.frames != Some(frames) || (totals.is_some() && d.crossings != totals) {
        d.warnings
            .push("Log and summary disagree. Totals use the final summary.".into());
    }
    if d.crossings.as_ref().is_some_and(|t| *t != event_counts) {
        d.warnings
            .push("Recorded crossing events do not reconcile with the totals.".into());
    }
    if frames == 0 {
        d.warnings.push("No complete frames in the log.".into());
    }
    Ok(d)
}

pub struct Library {
    db: Connection,
}
impl Library {
    pub fn open(file: &Path) -> Result<Self> {
        let mut db = Connection::open(file)?;
        db.busy_timeout(Duration::from_millis(800))?;
        db.pragma_update(None, "foreign_keys", true)?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        match tx.pragma_query_value(None, "user_version", |r| r.get::<_, i64>(0))? {
            0 => tx.execute_batch(include_str!("library_v1.sql"))?,
            1 => (),
            _ => return Err(Error::Schema),
        }
        tx.commit()?;
        Ok(Self { db })
    }

    pub fn refresh(&mut self, root: &Path, rebuild: bool) -> Result<()> {
        let tx = self
            .db
            .transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute_batch(
            "CREATE TEMP TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY); DELETE FROM seen;",
        )?;
        if root.try_exists()? {
            if linked(&root.symlink_metadata()?) {
                return Err(Error::Storage);
            }
            for entry in fs::read_dir(root)? {
                let entry = entry?;
                let Some(id) = entry.file_name().to_str().map(str::to_owned) else {
                    continue;
                };
                if !valid_id(&id) || !entry.file_type()?.is_dir() {
                    continue;
                }
                let path = match folder(root, &id) {
                    Ok(dir) => dir,
                    Err(Error::Missing) => continue,
                    Err(e) => return Err(e),
                };
                let (files, stamp) = inventory(&path)?;
                if files.is_empty() {
                    continue;
                }
                tx.execute("INSERT INTO seen VALUES (?)", [&id])?;
                if !rebuild
                    && tx
                        .prepare("SELECT 1 FROM runs WHERE id=? AND signature=?")?
                        .exists(params![id, stamp])?
                {
                    continue;
                }
                tx.execute("DELETE FROM runs WHERE id=?", [&id])?;
                // Event foreign keys are deferred until this whole run is indexed.
                let d = inspect(&tx, &id, &path, files)?;
                let terms = format!(
                    "{} {} {} {} {}",
                    id,
                    d.settings
                        .feed
                        .as_ref()
                        .map(|f| format!("Feed {f}"))
                        .unwrap_or_default(),
                    d.settings.model,
                    d.status,
                    d.class_peaks.keys().cloned().collect::<Vec<_>>().join(" ")
                );
                tx.execute("INSERT INTO runs(id,signature,source,model,status,frames,warning,terms,details) VALUES(?,?,?,?,?,?,?,?,?)",
                    params![id,stamp,d.settings.source_type,d.settings.model,d.status,d.frames,!d.warnings.is_empty(),terms,serde_json::to_string(&d)?])?;
            }
        }
        tx.execute("DELETE FROM runs WHERE id NOT IN (SELECT id FROM seen)", [])?;
        tx.commit()?;
        Ok(())
    }

    pub fn list(&self, q: Query) -> Result<Page> {
        if q.search.len() > 200 || (!q.source.is_empty() && !SOURCES.contains(&q.source.as_str())) {
            return Err(Error::Invalid);
        }
        for date in [&q.start, &q.end] {
            if !date.is_empty() && !valid_id(&format!("{date}-000000-000000")) {
                return Err(Error::Invalid);
            }
        }
        let end = if q.end.is_empty() {
            "99999999".to_owned()
        } else {
            q.end
        };
        if q.start > end {
            return Err(Error::Invalid);
        }
        let filter=" FROM runs WHERE id>=?1 AND id<=?2 AND (?3='' OR source=?3) AND instr(lower(terms),lower(?4))>0";
        let high = format!("{end}-235959-999999");
        let count = self.db.query_row(
            &format!("SELECT count(*){filter}"),
            params![q.start, high, q.source, q.search.trim()],
            |r| r.get(0),
        )?;
        let mut stmt=self.db.prepare(&format!("SELECT id,source,model,status,frames,warning,json_extract(details,'$.settings.feed'){filter} ORDER BY id DESC LIMIT ?5 OFFSET ?6"))?;
        let rows = stmt
            .query_map(
                params![q.start, high, q.source, q.search.trim(), LIMIT, q.offset],
                |r| {
                    Ok(Item {
                        id: r.get(0)?,
                        source: r.get(1)?,
                        model: r.get(2)?,
                        status: r.get(3)?,
                        frames: r.get(4)?,
                        warning: r.get(5)?,
                        feed: r.get(6)?,
                    })
                },
            )?
            .collect::<std::result::Result<Vec<_>, _>>()?;
        Ok(Page {
            rows,
            count,
            limit: LIMIT,
        })
    }

    pub fn get(&self, id: &str, offset: u32) -> Result<Inspection> {
        if !valid_id(id) {
            return Err(Error::Invalid);
        }
        let json: String = self
            .db
            .query_row("SELECT details FROM runs WHERE id=?", [id], |r| r.get(0))
            .optional()?
            .ok_or(Error::Missing)?;
        let run = serde_json::from_str(&json)?;
        let event_count =
            self.db
                .query_row("SELECT count(*) FROM crossings WHERE run_id=?", [id], |r| {
                    r.get(0)
                })?;
        let mut stmt=self.db.prepare("SELECT frame,track_id,label,direction FROM crossings WHERE run_id=? ORDER BY frame,ordinal LIMIT 20 OFFSET ?")?;
        let events = stmt
            .query_map(params![id, offset], |r| {
                Ok(Crossing {
                    frame: r.get(0)?,
                    track_id: r.get(1)?,
                    label: r.get(2)?,
                    direction: r.get(3)?,
                })
            })?
            .collect::<std::result::Result<Vec<_>, _>>()?;
        Ok(Inspection {
            run,
            events,
            event_count,
        })
    }
}
#[derive(Deserialize, Default)]
pub struct Query {
    search: String,
    source: String,
    start: String,
    end: String,
    offset: u32,
}
#[derive(Serialize, Debug)]
struct Item {
    id: String,
    source: String,
    model: String,
    status: String,
    frames: Option<u64>,
    warning: bool,
    feed: Option<String>,
}
#[derive(Serialize, Debug)]
pub struct Page {
    rows: Vec<Item>,
    count: u64,
    limit: u32,
}

#[cfg(test)]
#[path = "library_tests.rs"]
mod tests;
