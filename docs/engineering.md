# FrameScout engineering notes

## Operating model

FrameScout is a single-operator desktop application with a headless entry point. Each session owns one decoder, one detector and its tracker state, and at most one recorder. No service listens for incoming connections. The desktop thread owns Tk widgets. A worker performs inference and sends results over a two-slot queue.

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

## Design references

- [Roboflow Supervision crossing guide](https://github.com/roboflow/supervision/blob/develop/docs/how_to/count_line_crossings.md) informed the anchor and stability checks.
- [Frigate zones](https://github.com/blakeblackshear/frigate/blob/dev/docs/docs/configuration/zones.md) illustrates how spatial filtering and observation time affect event quality.
- [OpenCV discussion of RTSP backlogs](https://forum.opencv.org/t/rtsp-videocapture-read-hangs-if-call-rate-falls-behind-streams-framerate/3328) motivated the one-slot capture buffer.
- [Sanjarbek Jumaboev’s people counter](https://www.linkedin.com/posts/sjbek_computervision-yolov8-objecttracking-activity-7494706093856550912-bW7Y) demonstrates separate counts by direction.
