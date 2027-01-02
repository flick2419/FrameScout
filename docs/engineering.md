# FrameScout engineering notes

## Operating model

FrameScout is a single-operator desktop application with a headless entry point. Each session owns one decoder, one detector and its tracker state, and at most one recorder. No service listens for incoming connections. In the original viewer, the desktop thread owns Tk widgets. A worker performs inference and sends results over a two-slot queue.

~~~mermaid
flowchart LR
    A[File decoder] -->|Every frame| D[YOLO26]
    B[Camera or RTSP] -->|Latest frame| D
    C[Nano USB] -->|Request and response| D
    D --> E[Optional ByteTrack]
    E --> F[Crossing events]
    F --> G[Optional local recorder]
    G --> H[Desktop or CLI]
~~~

The input adapters live in framescout/capture.py. Network streams request FFmpeg open and read timeouts of five and four seconds. A reader owns the capture until the backend returns. Slow inference overwrites a pending live frame and increments the dropped counter. It never skips buffered frames in a local file. A stalled hardware driver may outlive the short shutdown wait. An interrupted network feed ends the session, which prevents an old track ID being reused after reconnect. Restart the run after restoring connectivity.

## Event semantics

For a vertical line, the anchor is the horizontal center of the tracked box. For a horizontal line, it is the bottom edge. Position is relative to the frame. A track must have two consecutive observations outside a 1.5% band on one side, then two consecutive observations on the other. A return trip counts as another crossing. Missing identities cannot emit events. History expires after 30 processed frames without a sighting. The tracker can change IDs through occlusion. A count records a movement event, not the identity of a person.

Use a fixed camera, pick a line away from occlusions, and verify both directions manually on representative clips. Record ground-truth events with direction and frame. Match one prediction per event with a predeclared time tolerance and report missed and spurious crossings separately. Per-image detection mAP does not validate tracking or counting.

## Run files

| File | Contract |
| --- | --- |
| summary.json | Schema 1. Status, model filename, selected settings, processed and dropped frames, peak detections, directional totals and time statistics. |
| detections.jsonl | One JSON record per processed frame. Frame IDs start at 1. Each object has a label, confidence, pixel corners and nullable track ID. Events are incremental and crossings are cumulative. |
| image.jpg or video.mp4 | Annotated media. Video uses nominal source FPS and contains no audio. |

Processing time includes inference, optional tracking, event updates and drawing. It excludes capture, disk writes and desktop refresh. The first frame includes model warmup. A live recording can play faster than real time. The dropped counter only covers replacement in the application buffer.

A saved session starts as running. The summary is atomically replaced on normal completion, early stop or handled failure. A hard kill may leave a running summary and an unplayable MP4. Line-buffered detection records can still be recovered. Preserve sensitive output only as long as needed. Recording is off by default. Keep credentials out of URLs, shell history, screenshots and debug logs.

If a summary write runs out of space, the recorder closes the log and attempts to discard the unfinished temporary summary. A failed final replacement leaves the prior summary intact, often with status **running**. An error while writing a frame or releasing the encoder produces a **failed** summary if the filesystem still accepts writes. Keep the original folder, restore free space and inspect complete lines before retrying in a new run. Media and JSON writes are separate. A failed frame can reach the encoder before its log record, and a codec may fail silently. Verify decoded frame counts separately.

## Rust desktop and Python worker

The [Windows preview](../apps/desktop/README.md) uses one Python child per active session and [v2 framed messages](../packages/contracts/desktop-v2.schema.json). The host processes every frame header. The UI requests the newest frame through Tauri binary IPC with one read in flight. A one-slot mailbox replaces outdated previews independently of recording. Bounded JPEG bytes and their metadata travel together. The UI drains the last preview on completion, stop or loss of the source. This transport needs no temporary preview files or listening sockets.

The engine returns the source pixels for the UI alongside its annotated view for the recorder. Box coordinates remain in source pixels. The UI can therefore filter labels without changing the saved output. The engine reports the predictor's device. Age measures local monotonic time from placing a decoded live frame in the capture slot through preview encoding. It excludes camera-side and network buffering before arrival and rendering after encoding. An old preview can remain visible after disconnection. Read the status before interpreting it.

The worker uses ByteTrack with persistence only within the active process. The last frame carries cumulative line totals even when the UI skipped previews. Per-frame crossing events and track IDs are preserved in the optional schema 1 log. A new session allocates a new tracker. Reconnect is manual. Authentication and a bundled runtime remain future work.

## Two concurrent live feeds

Rust reserves two independent slots. Each owns a selected source ID, a session ID, a stop flag and a one-frame mailbox. Starting a feed allocates a fresh mailbox. A late writer cannot reach a restarted feed. The host serializes admission under one lock and runs inference outside it. It rejects a third slot, duplicate active webcam indices and duplicate parsed network URLs. Different addresses for the same physical device cannot always be recognized. Local files remain exclusive. Closing the window requests both stops together. The worker supervisor retains its per-process deadline and Windows process containment.

Each React workspace owns its inputs, detections, preview URL and controls. The optional schema 1 feed setting is A or B. A timestamp collision is resolved by claiming the next available microsecond with an exclusive directory creation. Pre-existing folders are never opened for writing. The run library accepts older records without a feed field.

The [worker measurements](evaluation.md#live-worker-profile) support a provisional limit of two live feeds. After first inference the desktop live worker limits CPU inference to two PyTorch threads. The profiler can override that limit with its threads option. Photo, video, CLI and CUDA execution retain their existing policies.

## Stability measurements

The [trial runner](../stability.py) compiles the [native tests](../apps/desktop/src-tauri/src/stability.rs) once. They exercise the same admission, worker, cancellation and binary mailbox paths as the app. The harness polls about every 33 ms, checks each delivered JPEG's length and markers and validates the device, frame order, dimensions and absence of recording. It fails if the first preview takes 120 seconds or a later gap reaches 15 seconds. These are stall limits for a test, not performance goals. If a stop goes unacknowledged for three seconds, the supervisor forces the worker closed and reports an interruption even when saving was off. A stop immediately after the first CUDA stream preview gets eight seconds. The second frame can trigger deferred PyTorch module imports. The actual device determines the allowance, including with Auto. Window close blocks new sessions and waits off the UI thread for both slots, with a 13.5-second upper bound that includes worker exit.

- The timed window begins after both counters reach at least five frames. Throughput uses the change in frame number divided by measured wall time. Preview skips count counter gaps seen by the polling client. Source drops refer only to the capture slot. A request-driven simulator has no such queue.
- Processing and age percentiles use previews observed during overlap. The largest arrival gap includes the interval from the final warmup preview to the first measured preview. First preview time includes Python startup and model loading. Cold cycles launch new processes but may reuse the OS file cache. Medians use the central value or midpoint. P95 uses nearest rank.
- The second worker must advance by at least three frames after polling away any preview buffered during the first stop. Stop time includes worker exit and slot cleanup. The harness checks every slot is idle at the end of each cycle.
- Each sample covers the Rust test host separately from the sum of its descendants, including launchers. The sampler waits a second between measurements. RSS can include shared pages and varies under memory pressure. Windows private bytes measure private committed memory. The report compares median values 60–120 seconds after process launch with the minute ending 60 seconds before the requested duration, for trials of at least four minutes. Sampling can miss peaks and short-lived processes. Known descendants are checked again after exit with a five-second grace period.

See [commands](../apps/desktop/README.md#stability-trial) and [measurements](evaluation.md#desktop-stability-trial). The hardware checks in [issue #1](https://github.com/flick2419/FrameScout/issues/1) remain separate.

## NanoCam simulation

The [simulator](../framescout/nano_sim.py) handles the same request as the [sketch](../firmware/NanoCam/NanoCam.ino). One F byte triggers a line containing RGB565 and 38,400 big-endian payload bytes. The [shared decoder](../framescout/nano.py) limits header reads to 32 bytes and rejects incomplete packets. Only the existing Python hardware adapter imports pySerial. The desktop simulator command accepts five named scenarios. It cannot select a port, webcam or arbitrary file.

A simulator session requests a new frame after each inference with a minimum interval of 200 ms between requests. There is no producer backlog. Age begins at decoded frame availability and excludes serial transport. The reported drop counter measures replacement in a live buffer and stays zero for request-driven sources. The synthetic pan and color bars test protocol handling. They cannot validate physical throughput, scene quality, hardware color order or accuracy.

Saved runs use schema 1 with source_type **nano_sim** and an additional simulation setting. Physical records retain **nano**. The simulator test runs two separate workers to check isolation. The desktop supports two simultaneous live sessions. Physical work and acceptance checks are tracked in [issue #1](https://github.com/flick2419/FrameScout/issues/1).

~~~powershell
.\.venv\Scripts\python -m pytest -q tests/test_inputs.py tests/test_nano_sim.py
# Requires the local YOLO26n checkpoint
$env:FRAMESCOUT_INTEGRATION = "1"
.\.venv\Scripts\python -m pytest -q tests/test_worker.py -k nano_sim_sessions
Remove-Item Env:FRAMESCOUT_INTEGRATION
cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml simulated_loss_and_restart -- --ignored
~~~

## Local saved-run library

[The Rust indexer](../apps/desktop/src-tauri/src/library.rs) owns the disposable SQLite database. It isolates each checkout with a hash of the root path in the app-local filename. No media, source addresses or model paths are required for lookup. See [the desktop guide](../apps/desktop/README.md#saved-runs) for import, filtering and recovery.

The initial migration runs in a transaction and sets SQLite user_version to 1. The host refuses unknown versions. Each scan stages valid run IDs and replaces changed entries in one immediate transaction. Unchanged entries are recognized by artifact name, byte length and modification timestamp. Use Rebuild index after a change that preserves all three. Foreign keys cascade from a run to its indexed crossings. The event key uses the run ID, one-based frame and zero-based event ordinal. An I/O or SQL failure rolls back the scan. Index operations run off the UI thread.

A run lives directly below outputs. IDs must parse as recorder timestamps. The host recognizes only summary.json, detections.jsonl, image.jpg and video.mp4. Artifact commands validate IDs, filenames and directory containment again at access time. The host streams the log one line at a time and caps each line and summary at 1 MiB. The index stores aggregate details, file sizes and events. Search pages contain up to 40 runs. Search uses literal substrings with SQLite's default ASCII case folding.

A final schema 1 summary supplies the displayed totals. The indexer compares them with the last available cumulative counts and incremental events. It never sums cumulative counts across frames. Legacy, damaged and unfinished runs use the contiguous valid prefix of the log when available. Legacy MP4 media implies video for filtering, but cannot establish whether the original source was a camera or a file. Device settings describe the recorded configuration. A historical auto setting cannot identify the actual accelerator.

## Design references

- [Roboflow Supervision crossing guide](https://github.com/roboflow/supervision/blob/develop/docs/how_to/count_line_crossings.md) informed the anchor and stability checks.
- [Frigate zones](https://github.com/blakeblackshear/frigate/blob/dev/docs/docs/configuration/zones.md) illustrates how spatial filtering and observation time affect event quality.
- [OpenCV discussion of RTSP backlogs](https://forum.opencv.org/t/rtsp-videocapture-read-hangs-if-call-rate-falls-behind-streams-framerate/3328) motivated the one-slot capture buffer.
- [Sanjarbek Jumaboev’s people counter](https://www.linkedin.com/posts/sjbek_computervision-yolov8-objecttracking-activity-7494706093856550912-bW7Y) demonstrates separate counts by direction.
