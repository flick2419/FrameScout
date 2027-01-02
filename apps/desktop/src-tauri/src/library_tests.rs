use super::*;
use tempfile::tempdir;

const ID: &str = "20261230-135333-737597";
const LEGACY: &str = "20261229-183220-412636";
const LOG: &str = r#"{"frame":1,"counts":{"person":2},"events":[{"frame":1,"track_id":1,"direction":"right","label":"person"},{"frame":1,"track_id":3,"direction":"right","label":"person"}],"crossings":{"right":2}}
{"frame":2,"counts":{"person":1},"events":[],"crossings":{"right":2}}
"#;
const SUMMARY: &str = r#"{"schema":1,"status":"completed","frames":2,"peak_objects":2,"settings":{"model":"yolo26n.pt","source_type":"video","track":true},"crossings":{"right":2}}"#;

fn fixture(root: &Path) {
    let dir = root.join(ID);
    fs::create_dir_all(&dir).unwrap();
    fs::write(dir.join(FILES[0]), SUMMARY).unwrap();
    fs::write(dir.join(FILES[1]), LOG).unwrap();
    fs::write(dir.join(FILES[3]), b"stub").unwrap();
    let old = root.join(LEGACY);
    fs::create_dir_all(&old).unwrap();
    fs::write(old.join(FILES[1]), "{\"frame\":1,\"counts\":{\"car\":3}}\n").unwrap();
    fs::write(old.join(FILES[2]), b"stub").unwrap();
}
#[test]
fn refresh_rebuild_and_filters() {
    let dir = tempdir().unwrap();
    let root = dir.path().join("outputs");
    let file = dir.path().join("index.sqlite3");
    let mut lib = Library::open(&file).unwrap();
    lib.refresh(&root, false).unwrap();
    assert_eq!(lib.list(Query::default()).unwrap().count, 0);
    fixture(&root);
    for rebuild in [false, false, true] {
        lib.refresh(&root, rebuild).unwrap();
        let page = lib.list(Query::default()).unwrap();
        assert_eq!(page.count, 2);
        assert_eq!(page.rows[0].id, ID);
        let item = lib.get(ID, 0).unwrap();
        assert_eq!(item.event_count, 2);
        assert_eq!(item.run.crossings.unwrap()["right"], 2);
        assert!(item.run.warnings.is_empty());
        assert_eq!(item.run.class_peaks["person"], 2);
        assert_eq!(lib.get(ID, 1).unwrap().events[0].track_id, 3);
    }
    drop(lib);
    let mut lib = Library::open(&file).unwrap();
    let old = lib.get(LEGACY, 0).unwrap();
    assert_eq!(old.run.status, "legacy");
    assert!(old.run.inferred_source && old.run.crossings.is_none());
    assert_eq!(old.run.class_peaks["car"], 3);
    for word in ["PeRsOn", "26n", "completed", "135333"] {
        let page = lib
            .list(Query {
                source: "video".into(),
                search: word.into(),
                start: "20261230".into(),
                end: "20261230".into(),
                offset: 0,
            })
            .unwrap();
        assert_eq!(page.count, 1);
    }
    for q in [
        Query {
            source: "webcam".into(),
            ..Default::default()
        },
        Query {
            search: "%".into(),
            ..Default::default()
        },
        Query {
            end: "20261228".into(),
            ..Default::default()
        },
    ] {
        assert_eq!(lib.list(q).unwrap().count, 0);
    }
    assert!(lib
        .list(Query {
            start: "20260231".into(),
            ..Default::default()
        })
        .is_err());
    fs::rename(root.join(ID), root.join("archived")).unwrap();
    lib.refresh(&root, false).unwrap();
    assert!(lib.get(ID, 0).is_err());
    assert_eq!(lib.list(Query::default()).unwrap().count, 1);
    assert_eq!(
        fs::read_to_string(root.join("archived/summary.json")).unwrap(),
        SUMMARY
    );
}
#[test]
fn damaged_logs_missing_media_and_stale_summaries() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let path = root.join(ID);
    let mut lib = Library::open(&root.join("index.db")).unwrap();
    fs::remove_file(path.join(FILES[3])).unwrap();
    fs::write(path.join(FILES[1]), format!("{LOG}{{")).unwrap();
    for summary in ["broken".into(), SUMMARY.replace("completed", "running")] {
        fs::write(path.join(FILES[0]), summary).unwrap();
        lib.refresh(root, false).unwrap();
        let data = lib.get(ID, 0).unwrap();
        assert_eq!(data.run.frames, Some(2));
        assert_eq!(data.event_count, 2);
        assert!(data.run.warnings.len() >= 3);
    }
    fs::write(path.join(FILES[0]), SUMMARY).unwrap();
    fs::write(
        path.join(FILES[1]),
        "{\"frame\":1,\"counts\":{},\"crossings\":{}}",
    )
    .unwrap();
    lib.refresh(root, false).unwrap();
    let data = lib.get(ID, 0).unwrap();
    assert_eq!(data.event_count, 0);
    assert_eq!(data.run.crossings.unwrap()["right"], 2);
    assert!(data.run.warnings.iter().any(|w| w.contains("disagree")));
}
#[test]
fn rollback_lock_and_newer_index() {
    let dir = tempdir().unwrap();
    let file = dir.path().join("index.db");
    let mut lib = Library::open(&file).unwrap();
    fixture(dir.path());
    lib.refresh(dir.path(), false).unwrap();
    lib.db.execute_batch("CREATE TRIGGER fail_import BEFORE INSERT ON runs BEGIN SELECT RAISE(ABORT,'test'); END;").unwrap();
    assert!(lib.refresh(dir.path(), true).is_err());
    assert_eq!(lib.get(ID, 0).unwrap().event_count, 2);
    let blocker = Connection::open(&file).unwrap();
    blocker.execute_batch("BEGIN IMMEDIATE;").unwrap();
    lib.db.busy_timeout(Duration::from_millis(5)).unwrap();
    assert!(lib.refresh(dir.path(), false).is_err());
    blocker
        .execute_batch("ROLLBACK; PRAGMA user_version=99;")
        .unwrap();
    assert!(matches!(Library::open(&file), Err(Error::Schema)));
    assert_eq!(
        fs::read_to_string(dir.path().join(ID).join(FILES[1])).unwrap(),
        LOG
    );
}
#[test]
fn only_known_artifacts_and_valid_ids() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    for bad in [
        "../",
        "20261301-101010-123456",
        "20261229-999999-999999",
        "..\\private",
    ] {
        assert!(folder(root, bad).is_err());
    }
    for name in [
        "../summary.json",
        "video.exe",
        "image.jpg",
        r"C:\hidden.txt",
    ] {
        assert!(artifact(root, ID, name).is_err());
    }
    assert!(artifact(root, ID, "video.mp4").is_ok());
    #[cfg(unix)]
    std::os::unix::fs::symlink(
        root.join(ID).join("summary.json"),
        root.join(ID).join("image.jpg"),
    )
    .unwrap();
    #[cfg(windows)]
    let _ = std::os::windows::fs::symlink_file(
        root.join(ID).join("summary.json"),
        root.join(ID).join("image.jpg"),
    );
    assert!(artifact(root, ID, "image.jpg").is_err());
}

#[test]
#[ignore = "read the optional local outputs into a disposable database"]
fn local_recordings() {
    let root = crate::root().join("outputs");
    let dir = tempdir().unwrap();
    let mut lib = Library::open(&dir.path().join("index.db")).unwrap();
    let mut before = None;
    for rebuild in [false, false, true] {
        lib.refresh(&root, rebuild).unwrap();
        let page = lib.list(Query::default()).unwrap();
        let mut totals = (page.count, 0, 0, 0);
        for item in page.rows {
            let data = lib.get(&item.id, 0).unwrap();
            totals.1 += data.event_count;
            totals.2 += data.run.frames.unwrap_or_default();
            totals.3 += usize::from(data.run.status == "legacy");
        }
        println!(
            "Runs {}, events {}, frames {}, legacy {}",
            totals.0, totals.1, totals.2, totals.3
        );
        if let Some(previous) = before {
            assert_eq!(previous, totals);
        }
        before = Some(totals);
    }
}

#[test]
fn separates_simulated_and_physical_nano_runs() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fixture(root);
    let path = root.join(ID).join(FILES[0]);
    let mut lib = Library::open(&root.join("index.db")).unwrap();
    let mut summary: serde_json::Value = serde_json::from_str(SUMMARY).unwrap();
    summary["settings"]["source_type"] = "nano_sim".into();
    summary["settings"]["simulation"] = "street".into();
    summary["settings"]["feed"] = "B".into();
    fs::write(path, summary.to_string()).unwrap();
    lib.refresh(root, false).unwrap();
    for (source, count) in [("nano", 0), ("nano_sim", 1)] {
        assert_eq!(
            lib.list(Query {
                source: source.into(),
                ..Default::default()
            })
            .unwrap()
            .count,
            count
        );
    }
    let matches = lib
        .list(Query {
            search: "Feed B".into(),
            ..Default::default()
        })
        .unwrap();
    assert_eq!(matches.count, 1);
    assert_eq!(matches.rows[0].feed.as_deref(), Some("B"));
    let run = lib.get(ID, 0).unwrap().run;
    assert_eq!(run.settings.simulation.as_deref(), Some("street"));
    assert!(!run.inferred_source);
}
