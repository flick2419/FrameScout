//! Opt-in endurance tests of the real desktop supervisor and simulator workers.
//! Run via stability.py to include process-tree and memory measurements.
use super::*;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const POLL: Duration = Duration::from_millis(33);

struct Feed {
    session: String,
    task: JoinHandle<Result<Frame, String>>,
    started: Instant,
    last: Instant,
    frame: u64,
}

impl Feed {
    fn start(host: &Desktop, slot: usize, cycle: usize) -> Self {
        let session = format!("feed-{slot}-{cycle}");
        let id = simulator("street", host, slot).unwrap().id;
        let job = host.begin(id, &session).unwrap();
        let mut options = tests::settings();
        options.mode = "track".into();
        options.size = 320;
        let started = Instant::now();
        let name = session.clone();
        let task = thread::spawn(move || job.run(&name, options));
        Self {
            session,
            task,
            started,
            last: started,
            frame: 0,
        }
    }

    fn poll(&mut self, host: &Desktop) {
        let bytes = host.take_preview(&self.session).unwrap();
        if bytes.is_empty() {
            assert!(!self.task.is_finished(), "{} exited early", self.session);
            let deadline = if self.frame == 0 { 120 } else { 15 };
            assert!(
                self.last.elapsed() < Duration::from_secs(deadline),
                "{} stalled",
                self.session
            );
            return;
        }
        let (header, image) = bytes.split_at(bytes.iter().position(|b| *b == b'\n').unwrap());
        let event: serde_json::Value = serde_json::from_slice(header).unwrap();
        assert_eq!(event["preview_bytes"], image.len() - 1);
        assert!(image.starts_with(&[10, 255, 216]) && image.ends_with(&[255, 217]));
        assert!(event["run_id"].is_null());
        assert_eq!(event["device"], "cpu");
        assert_eq!(event["width"], 160);
        assert_eq!(event["height"], 120);
        let frame = event["frame"].as_u64().unwrap();
        assert!(frame > self.frame);
        self.frame = frame;
        self.last = Instant::now();
        println!(
            "FS frame {} {} {} {} {} {}",
            self.session,
            self.started.elapsed().as_millis(),
            frame,
            event["processing_ms"],
            event["age_ms"],
            event["dropped"]
        );
    }

    fn stop(self, host: &Desktop) {
        let start = Instant::now();
        host.stop(Some(&self.session));
        let result = self.task.join().unwrap();
        host.finish(&self.session);
        assert_eq!(result.unwrap_err(), "stopped");
        let _ = host.take_preview(&self.session).unwrap();
        println!(
            "FS stopped {} {}",
            self.session,
            start.elapsed().as_millis()
        );
    }
}

fn count(key: &str, default: usize) -> usize {
    let n = std::env::var(key)
        .map(|s| s.parse().unwrap())
        .unwrap_or(default);
    assert!(n > 0);
    n
}

#[test]
#[ignore = "30-minute dual Nano simulator trial with local YOLO26n"]
fn endurance() {
    let seconds = count("FRAMESCOUT_TRIAL_SECONDS", 1800);
    let host = Desktop::default();
    let mut a = Feed::start(&host, 0, 0);
    let mut b = Feed::start(&host, 1, 0);
    while a.frame < 5 || b.frame < 5 {
        a.poll(&host);
        b.poll(&host);
        thread::sleep(POLL);
    }
    let start = Instant::now();
    println!("FS ready {} {}", a.frame, b.frame);
    while start.elapsed() < Duration::from_secs(seconds as u64) {
        a.poll(&host);
        b.poll(&host);
        thread::sleep(POLL);
    }
    println!(
        "FS elapsed {} {} {}",
        start.elapsed().as_millis(),
        a.frame,
        b.frame
    );
    a.stop(&host);
    // Discard anything buffered during A's shutdown, then require fresh progress.
    b.poll(&host);
    let last = b.frame;
    while b.frame < last + 3 {
        thread::sleep(POLL);
        b.poll(&host);
    }
    b.stop(&host);
    assert!(host.slots.lock().unwrap().iter().all(|s| s.job.is_none()));
}

#[test]
#[ignore = "ten cold starts and stops with local YOLO26n"]
fn restarts() {
    let host = Desktop::default();
    for i in 1..=count("FRAMESCOUT_TRIAL_CYCLES", 10) {
        let mut feed = Feed::start(&host, (i - 1) % FEEDS, i);
        while feed.frame < 6 {
            feed.poll(&host);
            thread::sleep(POLL);
        }
        feed.stop(&host);
        assert!(host.slots.lock().unwrap().iter().all(|s| s.job.is_none()));
    }
}
