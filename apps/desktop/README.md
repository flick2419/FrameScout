# FrameScout desktop · Windows preview

React and TypeScript provide the controls and overlays. Rust owns the Tauri window, native file dialogs, private pipes and worker lifetime. The Python engine runs detection and tracking locally. Use one photo, one video or up to two live sources.

## Try it

After building, double-click **FrameScout-Desktop.cmd** at the repository root. The first view loads example results from an earlier CPU run. No camera opens and no model runs at startup.

| Source | How to start |
| --- | --- |
| Photo | Choose **Run detection** on the sample or **Open photo** to select a static JPEG, PNG or WebP up to 32 MiB and 40 megapixels. **Use crowd preset** selects YOLO26s, people only, size 640 and confidence 25%. Photo previews stay in memory. |
| Video | Choose **Open video**, select MP4, MOV, AVI, MKV, M4V or WebM, then **Run detection**. Codec support depends on OpenCV. Analysis processes frames in order as fast as inference permits. The display may skip previews. |
| Live | Choose **Webcam** and an index from 0 to 99, usually 0. Or choose **Network** and enter a direct RTSP, HTTP or HTTPS stream URL. Use trusted streams without credentials or tokens. Select **Start camera**. After a disconnect check the source and restart for fresh track IDs and counts. |

**Device** starts on CPU. **Auto** chooses GPU 0 when PyTorch reports CUDA available and CPU otherwise. **CUDA** explicitly requests GPU 0. The footer reports the actual device after inference starts. For CUDA errors try a smaller input size, select CPU or check [GPU setup](../../README.md). A cold start can take several seconds.

**Tracking** defaults to ByteTrack on video and live sources. Choose **Detect only** for independent frames or a count direction to track across a movable line. Position is measured from the left for a vertical line and from the top for a horizontal line. IDs last for one session. The object total describes the current frame. Left, right, up and down count cumulative crossing events. A return crossing can count again. **Labels** and the class filter affect the preview only.

**Save run** starts off. When enabled for video or live input it writes an annotated silent MP4, detections.jsonl and summary.json under outputs. **Stop** asks the worker to finalize the recording. After processing, **Open run** opens the folder. A forced interruption may leave a partial file. Live recordings use nominal FPS, so their playback duration can differ from elapsed time. The original file stays unchanged.

**Age** is the time from arrival in the local capture buffer through preview encoding. **Dropped** counts live frames replaced before inference. Footer milliseconds cover processing including tracking and drawing. See [metric definitions](../../docs/engineering.md). A paused feed retains the last frame and displays a warning after two seconds.

## Dual view

1. Choose **Live → Dual view**. Feed A keeps its current selection and can stay running. Feed B starts idle with the Nano simulator, YOLO26n, CPU, 320 px and saving off.
2. Select a source in each pane and start each feed separately. Choose distinct webcam indices or network URLs. Two simulators may use the same scenario. No camera is opened by switching layouts.
3. Open **Settings & counts** in either pane to change detection and recording options before starting. While it runs you can still filter the preview by class. Track IDs and counts apply only to that feed and session.
4. Choose **Stop** on one pane to leave the other running. Stop B before switching to **Single feed**. Stop both before leaving Live or opening Saved runs. Saved desktop sessions include a searchable Feed A or Feed B label. A label identifies a pane and can be reused for a different camera later.

**Test without hardware.** Choose the Nano simulator in both panes, set A to Street scene and B to Disconnect. Start A, then B. After B shows ten good frames, its next request fails. A should continue. Change B to Street scene and start it again. Switch on Save run separately for each pane if you want to inspect recordings.

The FPS readout estimates processed frames per second from changes in frame number and preview arrival time over at least a second. It can fluctuate or hold the last value while a feed is stalled. A buffer drop is counted before inference. Skipped display updates are excluded. For resource measurements and caveats see [the simulator profile](../../docs/evaluation.md#live-worker-profile).

## Nano simulator

1. Select **Live** and change **Webcam** to **Nano simulator**. No connected board, physical camera or COM port is required.
2. Choose **Street scene** for a moving crop of the bundled photo or **Color bars** to check red, green, blue and white in that order. Choose **Start simulator**. Detection and ByteTrack run locally. The simulated input is 160 × 120 at up to five requests per second. Model input size controls inference resolution only.
3. For recovery testing, choose **Timeout**, **Short frame** or **Disconnect**. Each sends ten complete frames, then fails on request 11. The timeout scenario emulates an expired read immediately. The last good preview remains visible. Choose **Street scene** and start again for a fresh tracker.
4. **Save run** is optional and resets on a scenario change. Saved MP4 frames carry a SIMULATED label. Use the **Nano simulator** source filter in Saved runs. A fault closes the recording with failed status, retaining complete frames.

The physical USB connection is deferred to [issue #1](https://github.com/flick2419/FrameScout/issues/1).

## Saved runs

Choose **Saved runs** in the top toolbar when the detector is idle. Closing the library with **Escape** or the close button keeps the current input and results. The library reads the same outputs directory used by the original viewer and CLI. It never starts inference or changes a recording.

- Search for a detected class such as person, a model filename, a status or part of a run ID. The source filter includes webcam, network and Nano sessions. Both date limits include the entire day. Dates reflect the recorder's local folder timestamp. Original time zones are unavailable.
- Select a row to inspect settings, duration, frame count, peak detections, dropped frames and directional totals. A class peak is the maximum simultaneous count in a single frame. Each crossing event shows the frame, track ID, class and direction. Events are paged in groups of 20.
- Annotated photos up to 32 MiB can appear in the detail pane. **Open folder** opens Explorer. Selecting a file reveals it in Explorer, where you can play an MP4 or inspect a JSON file.
- The library scans automatically on opening. To import an existing recording, place the complete timestamped folder directly under **outputs** and choose **Refresh**. Keep the original folder name such as 20261230-135333-737597. Refresh updates changed runs and removes missing folders from the index. **Rebuild index** rereads all logs without changing media or deleting files.
- **Legacy** means the summary is missing. The app recovers available counts from complete log records and labels inferred source types. **Unfinalized** can indicate an active or interrupted recording. Missing files, damaged log tails and discrepancies display warnings. Check the original files before relying on incomplete totals.

SQLite is bundled with the desktop host. Local search data, including class names and event metadata, is stored under %LOCALAPPDATA%\dev.framescout.desktop in a separate SQLite file per checkout. Images and videos remain in the run folders. If the database is locked, close other instances and retry. For a damaged database, close FrameScout, move the affected index and any matching journal files to a private backup directory and reopen Saved runs to regenerate it. Keep the original outputs directory intact. A newer database version requires the corresponding app version.

## Build on Windows

Use Python 3.13, Node.js 24 with npm, stable Rust for x86_64 MSVC with Cargo, rustfmt and Clippy, Visual Studio C++ build tools, Windows SDK and WebView2. Run PowerShell in the repository root. Skip environment creation if it already exists. Use your working GPU environment if you have one. CPU runs without CUDA packages.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pytest ruff==0.17.8
# Download a trusted checkpoint once if missing. Omit the second model if unnecessary.
.\.venv\Scripts\python -c "from ultralytics import YOLO; YOLO('yolo26n.pt'); YOLO('yolo26s.pt')"
$env:Path = "$HOME\.cargo\bin;$env:Path"
Set-Location apps/desktop
npm.cmd ci
npm.cmd run build
Set-Location src-tauri
cargo build --locked --features tauri/custom-protocol
Set-Location ../../..
.\FrameScout-Desktop.cmd
~~~

The embedded UI build uses the project root resolved at compile time and its existing .venv. Rebuild if you move the checkout or change the frontend. The executable in src-tauri/target/debug is a development build tied to this checkout. A standalone installer is planned for D4. For frontend hot reload run `npm.cmd run tauri -- dev` from apps/desktop with Cargo on PATH. A normal browser tab cannot access the native commands.

## Verify

Run from the project root with the same toolchain. Real-model tests require local weights. The integration flag also enables the original real-inference tests.

~~~powershell
$env:FRAMESCOUT_INTEGRATION = "1"
.\.venv\Scripts\python -m pytest -q
Remove-Item Env:FRAMESCOUT_INTEGRATION
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
Set-Location apps/desktop
npm.cmd test
npm.cmd run build
Set-Location src-tauri
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked -- --include-ignored --skip stability:: --test-threads=1
~~~

The [reference fixtures](../../packages/contracts) capture the CLI results for the street photo and a generated plain gray image. Expect seven cars, four traffic lights and two people on the sample, and zero objects on the gray input. These are predictions, not hand-verified labels. The integration checks compare class counts and box coordinates within one original-image pixel using the recorded YOLO26n checkpoint at confidence 0.25 and size 640. Investigate differences before changing reference data.

For a native cancellation and GPU check, use a local clip with visible people spanning enough frames to stop after the first result. From the repository root in a shell with Cargo on PATH, set the expected number of frames to match the clip. Without FRAMESCOUT_TEST_CLIP the native real_clip test skips its media checks.

~~~powershell
$env:FRAMESCOUT_TEST_CLIP = (Resolve-Path .\local\motion.mp4).Path
$env:FRAMESCOUT_TEST_FRAMES = "42"
$env:FRAMESCOUT_TEST_DEVICE = "cuda"
cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml real_clip -- --ignored --nocapture
~~~

The opt-in Python tests create a six-frame video from the included photo, decode the saved result and simulate an HTTP MJPEG feed on loopback. They do not access your webcam. The local motion clip is private and absent from a clean checkout.

To check the library without weights or a camera, run the following commands in **apps/desktop/src-tauri**. The second test reads existing recordings into a temporary database and reports aggregate totals for the first page.

~~~powershell
cargo test --locked library
cargo test --locked local_recordings -- --ignored --nocapture
~~~

## Stability trial

Run from the repository root after the Windows build setup, with Cargo on PATH, psutil installed in the virtual environment and yolo26n.pt present. The test drives the native supervisor and two CPU workers with the Nano street simulator. It never opens a camera, records media or launches the webview.

~~~powershell
# Quick check of both stages
.\.venv\Scripts\python stability.py --seconds 10 --cycles 2
# Full trial takes over 30 minutes
.\.venv\Scripts\python stability.py
~~~

The default run measures 1,800 seconds after both feeds warm up, stops A, checks that B keeps advancing and stops B. It then runs ten fresh workers in sequence, alternating slots. Set either length to zero to skip that stage. Leave the machine awake. Keep the checkout and test binary unchanged until both stages finish.

The script prints a JSON report and keeps raw logs and process samples under the timestamped **local/stability** directory. To recheck results, pass that exact directory to `python stability.py --report FOLDER`. The report command needs only Python. A missing stop, short overlap, failed process, surviving sampled descendant or missing planned stage fails verification. Inspect both the [measurement definitions](../../docs/engineering.md#stability-measurements) and [local results](../../docs/evaluation.md#desktop-stability-trial) before comparing machines.

## Private protocol

The desktop uses [v2](../../packages/contracts/desktop-v2.schema.json). The Python worker also accepts [v1](../../packages/contracts/photo-v1.schema.json) for the original CPU photo checks. Rust passes source details to the child through its environment. File selection issues an opaque ID and the host checks photo digests. The UI cannot supply arbitrary file paths or shell commands. Use trusted local checkpoints only.

JSON commands are limited to 4 KiB and events to 256 KiB. Each header ends in LF. A video or live frame immediately appends exactly preview_bytes of JPEG, bounded to 4 MiB and 1280 pixels on the long side. Photo frames use zero bytes. Objects use original pixel coordinates. Each session starts with hello and uses consecutive sequence and frame numbers. Rust closes stdin on finished, reaps the worker and rejects malformed or stale events. A Windows kill-on-close job contains the launcher and interpreter. The host allows three seconds to acknowledge a stop, extended to eight seconds immediately after the first CUDA stream preview while the second frame may still be loading dependencies. It uses a 120-second inactivity timeout and allows five seconds for exit after the terminal event. A forced exit raises a warning even with saving off.

## Sample credit

[Yellow Cabs in NYC by Ferdinand Stöhr](https://commons.wikimedia.org/wiki/File:Yellow_Cabs_in_NYC_(Unsplash).jpg), via Wikimedia Commons, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The sample is the 1280 × 853 rendition. Only this approved fixture and the solid-color test PNG are exempted from the image ignore rules.
