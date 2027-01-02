# FrameScout project plan and agent guide

**Planning baseline** · 1 January 2027 · [FrameScout on GitHub](https://github.com/flick2419/FrameScout) · Python baseline `3985bc3`

**Build order** · 1. Windows desktop application → 2. Web dashboard → 3. Public website

**Current handoff** · [D3 → D4](docs/handoffs/D3-to-D4.md) · [Roadmap audit](docs/roadmap-audit.md). Read these first. D1–D3 software runs locally. D4 is pending. Physical Nano testing stays in [#1](https://github.com/flick2419/FrameScout/issues/1).

| Find | Go to |
| --- | --- |
| What already works and how to run it | [Baseline](#baseline) · [Commands](#commands) |
| What belongs in each language | [Stack](#stack) · [Architecture](#architecture) · [Contracts](#contracts) |
| What to implement in order | [Desktop](#desktop) · [Dashboard](#dashboard) · [Website](#website) |
| How to judge a model or build | [Model policy](#models) · [Verification and release](#quality) |
| How to continue the work | [Agent handoff](#handoff) · [Decisions still open](#decisions) |

## Product direction

FrameScout answers three questions. What is visible now? What crossed a boundary? How reliable was the result? Operators choose whether to keep evidence.

| Phase | Primary user | Core journey | Completion evidence |
| --- | --- | --- | --- |
| 1. Desktop | Operator with a Windows PC | Install → select an input → detect or count → inspect → optionally save | Installable build tested on a clean machine with recorded CPU, GPU and device results |
| 2. Dashboard | Operator or analyst | Open a saved run → filter events → compare sessions → export a report | Browser totals reconcile with the desktop records, including after a reconnect |
| 3. Website | Visitor, developer or evaluator | See a safe example → understand limits → download a verified build or inspect the code | Accessible public pages with working links, reproducible metrics and no access to private runs |

**Agreed direction.** Rust for the native app, Python for vision and training, React and TypeScript for the interface. Keep inference local by default, preserve the CLI and reuse UI components in the dashboard.

**Proposals.** The protocol, layout, storage design and release checks are working recommendations. Inspect code, tests and releases for shipped behavior.

<a id="baseline"></a>
## Current implementation

See [user instructions](README.md), [runtime semantics](docs/engineering.md), [evaluation](docs/evaluation.md) and [CI](.github/workflows/tests.yml).

| Area | Existing entry points | Behavior to retain |
| --- | --- | --- |
| Desktop | [FrameScout.cmd](FrameScout.cmd), [app.py](app.py) | Tk viewer, model and device selection, confidence, people filter, crowd preset, optional saving, stop and open run |
| CLI and inference | [detect.py](detect.py), [framescout/engine.py](framescout/engine.py) | Headless operation, JSON frame summaries, detection, ByteTrack IDs and directional counts. `run()` yields packets. `detect()` retains the tuple interface. |
| Inputs | [framescout/capture.py](framescout/capture.py) | Photos, video files, webcam indices, RTSP/HTTP streams and `nano:PORT`. Preserve file frames. Favor the latest live frame when inference falls behind. |
| Counting | [framescout/analytics.py](framescout/analytics.py) | Bottom-center anchor, a 1.5% margin on each side, two consecutive observations to establish each side, track history expiry after 30 processed frames |
| Recording | [framescout/recording.py](framescout/recording.py) | Saving is opt-in. Each saved run contains `summary.json`, `detections.jsonl` and either `image.jpg` or a silent `video.mp4`. |
| Dataset and training | [review.py](review.py), [framescout/dataset.py](framescout/dataset.py), [train.py](train.py) | Edit YOLO labels, check split integrity, fingerprint data, train or resume, save experiment details |
| Evaluation | [compare.py](compare.py), [crowd_eval.py](crowd_eval.py), [benchmark.py](benchmark.py) | Compare compatible checkpoints, measure count error and benchmark warmed prediction latency |
| Hardware | [NanoCam.ino](firmware/NanoCam/NanoCam.ino) | Experimental Nano 33 BLE Sense Rev2 plus external OV7670. The computer requests frames over USB serial and runs inference. |

**Known gaps.** The Windows preview requires the checkout and Python. The Tk viewer is single-source. Simulated dual sessions passed. Physical feeds, field accuracy and distribution remain unverified.

<a id="stack"></a>
## Technology choices

| Layer | Choice and responsibility | Stage |
| --- | --- | --- |
| AI and image processing | Python, Ultralytics YOLO26, PyTorch, torchvision, OpenCV, NumPy, Pillow, ByteTrack | Existing. Remain the reference implementation. |
| Compute | CPU fallback and NVIDIA CUDA acceleration | Existing. Test both. Separate GPU dependencies from the basic installation. |
| Native application | Rust, Tauri, Cargo, Serde, asynchronous tasks where needed | Desktop. Own dialogs, capabilities, subprocesses, cancellation, local paths and device lifecycle. |
| Interface | React, TypeScript, Vite, Tailwind CSS, accessible components and shared design tokens | Desktop first. Reuse the domain components in the dashboard. |
| Capture and hardware | OpenCV and pySerial today. Evaluate Rust serial and capture adapters one source at a time. Arduino C++ for firmware. | Desktop. USB first. Bluetooth is exploratory. |
| Local storage | Existing media and JSON files plus a rebuildable SQLite index | Desktop. Preserve portable run folders and keep the index rebuildable. |
| Dashboard service | Python FastAPI, Pydantic, HTTP for queries, WebSockets for live events, generated TypeScript client | Dashboard. Start on loopback with explicit access controls. |
| Optional shared deployment | PostgreSQL, versioned migrations, private object storage, Docker and HTTPS | Only if remote or multi-user operation is selected. Local use must remain possible. |
| Public pages | Static React and TypeScript pages, shared styling, versioned documentation, GitHub Releases | Website. Choose the host at deployment time. |
| Delivery and tests | GitHub Actions, pytest, Ruff, Arduino CLI, Cargo tests, rustfmt, Clippy, TypeScript checks, Vitest, Testing Library, Playwright | Extend existing checks as each stack enters the repository. |
| Runtime optimization | Export to ONNX, test ONNX Runtime from Rust, optionally benchmark TensorRT on NVIDIA hardware | Research after desktop parity. Keep Python training and a working fallback. |

Current dependencies live in [requirements.txt](requirements.txt) and [pyproject.toml](pyproject.toml). The tested Python baseline used Python 3.13, Ultralytics 8.4.265 and OpenCV 5.1.0.95. The GPU evaluation used PyTorch 2.14.1 with CUDA 13.0 and torchvision 0.29.1. Treat those as recorded versions. At setup time verify compatibility and commit reproducible dependency locks for each new build target. Use npm and its lockfile.

<a id="architecture"></a>
## Target architecture

~~~mermaid
flowchart LR
    UI[React desktop UI] -->|Tauri commands| Host[Rust host]
    Host -->|Private child process| Worker[Python inference worker]
    Worker -->|Events and preview| Host
    Host -->|UI events| UI
    CLI[Python CLI] --> Core[FrameScout engine]
    Worker --> Core
    Core -->|Opt-in recording| Runs[Local run folders]
    Host -->|Index saved runs| Index[SQLite]
    Browser[React dashboard] -->|HTTP and WebSocket| API[FastAPI]
    API -->|Read| Index
    API -->|Authorized artifacts| Runs
    Site[Public website] --> Samples[Approved examples and releases]
~~~

**Ownership.** The Rust host validates selected resources, supervises one Python worker per active session and handles cancellation. Use private pipes and narrow Tauri commands. Python owns each source handle, model, tracker and writer. Load the model once per session. When migrating an adapter, give the device one owner. Keep counting logic in the shared engine.

**Shared UI.** Expose a typed client with `start`, `stop`, `subscribe`, `listRuns` and `getRun`. Implement it with Tauri on desktop and HTTP plus WebSockets in browsers. Keep native imports out of shared components and public pages separate from private clients.

**Suggested additions to the existing repository**

~~~text
apps/
  desktop/             React UI and src-tauri/ Rust host
  dashboard/           Browser analytics client
  website/             Public pages and approved examples
packages/
  ui/                  Shared components, styles and accessible controls
  contracts/           Versioned schemas, fixtures and generated TS types
framescout/
  worker.py            Desktop worker entry point
  ...                  Existing engine, capture, analytics and recording
services/
  dashboard/           Proposed FastAPI service
docs/
  decisions/           Short records for consequential architecture changes
~~~

Add folders with the first working feature. Preserve root scripts, tests and firmware paths.

<a id="contracts"></a>
## Interfaces and data

### Desktop process protocol direction

1. Rust launches a known worker executable with explicit arguments, a controlled working directory and private pipes. The worker reports its protocol version, available devices and model capabilities. Reject incompatible versions with a useful message.
2. Use newline-delimited UTF-8 JSON for small control messages. Reserve stdout for valid protocol records and route library output to stderr. Limit record size and validate both ends. Keep logs free of credentials and raw media.
3. Commands carry a request ID. Events carry a session ID and increasing sequence number. Discard late messages from an earlier session. Handle repeated stops safely. A session ends exactly once as `completed`, `stopped` or `failed`.
4. For a single photo, the worker may write a private temporary preview. Rust reads it through a scoped handle and removes it on close or failure. For video, use bounded binary preview transport. Keep full-resolution frames and base64 out of the JSON event stream.
5. On stop, signal cancellation, allow writers to finalize, then terminate an unresponsive child after a tested deadline. A forced exit is an interruption. Preserve recoverable records and let the user restart.

**Current wire format** · See [desktop v2](packages/contracts/desktop-v2.schema.json) and [legacy photo v1](packages/contracts/photo-v1.schema.json). The desktop uses v2. Photo previews stay in memory. Streaming previews use length-delimited JPEG. Per-frame events live in saved logs. Advertised device modes do not guarantee available hardware.

### Saved results and analytics

- **Preserve schema 1.** Read existing runs before writing a new schema. Frame numbers start at one. Boxes are pixel coordinates in left, top, right, bottom order. Track IDs are nullable and session-scoped. Counts describe one frame. Crossing events describe new movements. Direction totals are cumulative. A return trip can count again.
- **Capture time explicitly.** A future schema should include source timestamps when available, elapsed monotonic time, a UTC session start, dimensions, model digest, runtime versions and end reason. Keep source time separate from processing duration. Label unavailable timestamps in legacy imports. Nominal live recording FPS cannot reconstruct elapsed wall time reliably.
- **Index saved runs only.** Suggested tables are `sessions`, `artifacts`, `crossing_events` and `model_versions`. Store run ID, schema, status, timing, model/version, settings and totals. Keep large media outside the database. Use validated relative artifact paths and a unique event key such as run ID, frame and event ordinal. Re-importing a folder must preserve totals.
- **Plan for failure.** Test an incomplete JSONL tail, a missing media file, disk exhaustion, a stale running summary, a locked database and an interrupted migration. Keep original files intact when rebuilding the index. Make deletion scope clear for index entries, media, labels and reports.
- **Keep data local by default.** The operator chooses whether to save or export. Separate temporary previews from saved runs. Use OS-protected storage for credentials. Exclude private footage, identifying paths, tokens, model weights and datasets from Git, CI logs, screenshots and the public site. Check staged files even when ignore rules exist.

<a id="desktop"></a>
## Phase 1 · Desktop application

**Goal** · A person on a Windows PC can install FrameScout, inspect a photo, process a clip, use a camera and save a run without opening a terminal. Keep the Python tools available to developers.

<a id="d1"></a>
### D1 — Prove one photo can cross the desktop boundary

Implemented as a Windows source build. See [setup and tests](apps/desktop/README.md) and [v1 schema](packages/contracts/photo-v1.schema.json). React draws the boxes in memory. Verify on a clean second machine before release.

- [x] Record the existing CLI result on a redistributable fixture with fixed weights, device, confidence and image size. Include a fixture with zero detections.
- [x] Define v1 schemas and a fake worker. Test startup, a valid response, invalid JSON, cancellation and process exit before adding GPU dependencies to the desktop build.
- [x] Create `apps/desktop` with Tauri, Rust, React and TypeScript. Provide photo selection, detection, cancellation, preview, count, status and errors.
- [x] Add `python -m framescout.worker` around `framescout.engine.run` using the development environment. Packaged launch is deferred to D4.
- [x] Wire Rust to start and reap the worker, validate one selected file, accept a model ID, forward structured results and clear temporary files. Run on CPU with YOLO26n before testing CUDA.
- [x] Compare desktop and CLI class counts and boxes on the same fixture with a documented numeric tolerance. Test a missing checkpoint, unreadable photo, user cancellation and a successful second run. Confirm that saving off leaves no retained preview, run folder or child process.
- [x] Document reproducible setup and test commands. Keep `FrameScout.cmd` pointing to the working viewer until the replacement passes the desktop release checks.

**D1 exit still to verify** · Reproduce from a fresh checkout and check every action by keyboard.

### D2 — Match the operator workflow

Build a source picker, live preview, controls, run status and results panel. Keep settings for source, model, device, size, confidence, people filtering, tracking, line direction, line position and saving. Provide the tested crowd preset. Surface empty scenes, loading, stopped, degraded and error states without hiding the last valid result.

- [x] Add local video with ordered frame processing, cancellation and export. Verify decoded input and recorded output frame counts on known clips.
- [x] Add webcam and network feeds with bounded buffering. Display source freshness, dropped frames and processing latency separately. If reconnecting, reset tracker history and mark the interruption.
- [x] Preserve per-frame counts, track overlays and directional events.
- [ ] Add optional short trails, polygon zones and density heatmaps after basic tracking parity. Document whether each metric describes occupancy, an event or time spent in a region.
- [x] Support CPU and CUDA selection. Report the actual device in use. Offer a clear recovery when GPU initialization fails. Keep GPU monitoring optional.
- [x] Add a saved-run library backed by SQLite. Import existing folders, filter by source and date, inspect artifacts and reopen the output location. Verify that indexing the same run twice leaves counts unchanged.

### D3 — Hardware, stability and multiple cameras

- [x] Add the [Nano simulator](apps/desktop/README.md#nano-simulator) with RGB565, fault scenarios and separate saved-run labels. Simulation only.
- [ ] [Issue #1](https://github.com/flick2419/FrameScout/issues/1) · Verify the physical camera model, wiring and current firmware before hardware testing. The proposed OV7670 bridge requests a frame with `F`, expects the line `RGB565`, then reads 38,400 big-endian bytes for a 160 × 120 image. Confirm color order, timeout, partial frame, unplug, reconnect and shutdown. Obtain explicit approval before replacing firmware on a connected board.
- [ ] Keep USB serial as the first path. Measure bandwidth and frame quality before considering Bluetooth or a different camera. Record the hardware revision and real test evidence. Use a higher-resolution feed for crowd validation.
- [x] [Profile](docs/evaluation.md#live-worker-profile) one and two simulators. Two desktop feeds have independent settings, recording, failure handling and cancellation. Physical validation remains open.
- [x] [CPU stability](docs/evaluation.md#desktop-stability-trial) · Two simulated feeds for 30 minutes, ten restarts, no sampled workers left behind. See [commands](apps/desktop/README.md#stability-trial).
- [ ] Benchmark any Rust capture replacement against Python for frame age, throughput, dropped frames, device release and CPU use. Migrate one adapter at a time with a rollback path.

### D4 — Package and release Windows desktop

- [ ] Produce a versioned Windows installer with a bundled Python worker and reproducible runtime. Test a clean CPU-only machine without developer tools, then an NVIDIA machine. Document download size, offline behavior after model setup, storage and optional CUDA installation.
- [ ] Resolve distribution terms for code, dependencies, model weights and examples. Verify downloads against trusted digests. Sign release artifacts where signing is available and clearly disclose unsigned builds. Keep signing material out of the repository.
- [ ] Test install, launch, upgrade, rollback and uninstall while preserving user data. Publish checksums, release notes, supported hardware, limitations and recovery instructions with each approved release.
- [ ] Keep the Tk viewer as a fallback through a verified release. Retire it only after feature parity, a documented migration and an explicit product decision.

**Desktop exit check** · An independent tester can install, analyze a photo, process and save a video, start and stop a camera, open a saved run and recover from a device failure. Attach test evidence and performance measurements. Mark unsupported hardware or experimental features clearly. Defer optional enhancements rather than blocking the basic desktop release on them.

<a id="dashboard"></a>
## Phase 2 · Web dashboard

**Goal** · Let an operator inspect results in a browser without needing a live camera, a GPU or a cloud account. Begin once the desktop run format and index are stable.

| Step | Deliverable | Evidence |
| --- | --- | --- |
| W1. Read-only local service | FastAPI on loopback, scoped access, versioned OpenAPI contract, pagination, health and readiness | Import an existing run and retrieve its exact summary and events. Untrusted origins and unauthenticated clients cannot read runs. |
| W2. Browser workspace | React views for overview, searchable history, run details, crossing timeline, class charts, device health and model comparisons | Totals and filters match known records. Show loading, empty, partial and error states. Check keyboard and small-screen operation. |
| W3. Live updates | Authenticated WebSocket subscriptions with sequence numbers, bounded queues, reconnect and snapshot recovery | A reconnect receives missed state without counting an event twice. Disconnecting the browser leaves inference running. |
| W4. Reports and ML operations | CSV and PDF export, dataset audit summaries, experiment history and training progress | Reports include units, time window, model and data provenance. Background work can be monitored and cancelled safely. |
| W5. Optional shared service | Separate deployment with PostgreSQL, private media storage, authentication, roles, migrations, backups and restore tests | Demonstrate user isolation, access revocation, quotas, retention, restored data and rollback before any external rollout. |

**Proposed read API** · Start with `GET /healthz`, `GET /readyz`, `GET /v1/runs`, `GET /v1/runs/{id}`, `GET /v1/runs/{id}/events` and `GET /v1/artifacts/{id}`. Reserve `/v1/live` for subscriptions. Require authorization before resolving an artifact ID. Never accept arbitrary server paths or shell commands from a browser. Give local clients a short-lived session and check the request origin, including WebSocket handshakes.

**Analytics rules** · Sum crossing events once. Use the last cumulative value as a reconciliation check. Never sum per-frame occupancy to estimate visitors. Describe time buckets, missing samples and time zones. Label frame-based estimates when accurate timing is unavailable. Flag averages from incomplete runs. Sanitize spreadsheet exports and omit sensitive fields by default.

**Dashboard exit check** · An operator can open a known run, reproduce desktop totals, filter events, export a report and recover after losing connectivity. A browser cannot read another user's media or start training without appropriate permissions. Local desktop operation survives a dashboard outage.

<a id="website"></a>
## Phase 3 · Public website

**Goal** · Give visitors a credible demonstration, an honest evaluation and a safe route to install or contribute. Keep the public site independent of private application services.

1. **S1 — Explain.** Build a fast homepage with a real example, product workflow, supported inputs, desktop screenshots, hardware requirements and a clear download action. Publish setup guides, architecture, benchmark methodology, known limitations, FAQ and links to GitHub.
2. **S2 — Demonstrate.** Use a licensed sample with precomputed detections and controls for class filtering, confidence or overlay visibility. Label playback as recorded output. If filtering confidence, explain the lowest score stored in the sample. Consider in-browser inference later if model distribution, download cost and performance are acceptable. Avoid uploads in the first demo.
3. **S3 — Distribute.** Link to a verified release, checksums, version history and issue templates. Add privacy and licensing information, accessible navigation, metadata, sitemap and error pages. Choose hosting and domain after confirming ownership and cost.
4. **S4 — Verify.** Test mobile and desktop layouts, keyboard navigation, focus, contrast, captions, reduced motion, slow connections, broken links and release downloads. Run secret and asset checks against the built site. Test a preview deployment and rollback before publishing.

**Website exit check** · A visitor can try an approved example, see what the metrics mean, find a compatible installer and verify it. The site works when the dashboard is offline and has no route to private datasets, camera streams, logs, checkpoints or credentials.

<a id="models"></a>
## Model and dataset policy

The [evaluation report](docs/evaluation.md) is the detailed record. The local 10K snapshot contains 9,000 training images and 1,000 validation images with 74,217 boxes across 80 classes. The training split includes 198 earlier auto-labeled images. Validation uses COCO labels. Local data is private and is absent from a clean clone.

| Baseline | mAP50–95 | Recall | Crowd mean absolute error | Intended use |
| --- | ---: | ---: | ---: | --- |
| YOLO26n | 42.48% | 53.54% | 5.38 people | Default general preview |
| YOLO26s | 50.17% | 59.79% | 3.78 people | Crowd photo preset, people only, 640 pixels, confidence 0.25 |
| YOLO26n after one epoch | 39.82% | 51.68% | 4.38 people | Experimental checkpoint retained locally |

The crowd comparison covered 71 images with at least ten person labels each. Both pretrained models tended to undercount. A temporary track ID cannot establish identity. These results cannot establish performance on unseen camera locations, count accuracy during movement or sustained FPS.

**Before changing a default**

1. Record the task, target hardware, split, dataset fingerprint, checkpoint digest, class order, input size, confidence, device, runtime versions and seed. Keep adjacent frames from the same recording together. Review labels manually for missed and overlapping objects.
2. Compare against the current baseline under matching conditions. The existing general review rule requires higher mAP50–95 and a recall drop no greater than one percentage point. A passing score invites review. It does not automatically replace a checkpoint.
3. Check per-class results, crowd mean absolute error, signed bias, empty scenes, small objects, day/night footage, p95 latency, memory and dropped frames. Evaluate crossing accuracy on hand-labeled clips by matching direction and time, then report missed, duplicate and spurious events.
4. Use a separate holdout for final claims. Record regressions and the deployment decision. Preserve the previous model and settings for rollback.
5. For a Rust ONNX experiment, compare preprocessing, letterboxing, output decoding, class mapping, box coordinates, confidence and suppression behavior on fixed examples. Benchmark complete sessions including transfer and drawing. Ship an alternate runtime only when its benefit and accuracy tradeoffs are documented.

<a id="commands"></a>
## Development commands

Run in PowerShell from the repository root. Reuse the existing virtual environment. See [setup and optional CUDA](README.md). See [Windows build and test commands](apps/desktop/README.md).

~~~powershell
git status --short --branch
git log -1 --oneline
# Only on first setup
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pytest ruff==0.17.8

# Standard checks
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .

# Real model test may download weights
$env:FRAMESCOUT_INTEGRATION = "1"
.\.venv\Scripts\python -m pytest -q tests/test_integration.py
Remove-Item Env:FRAMESCOUT_INTEGRATION

# Start the existing viewer
.\.venv\Scripts\python app.py
~~~

Examples below require your own local inputs and downloaded weights. Replace filenames as needed. Remove `--save` for an unsaved run. The local 10K configuration is `local/data.yaml` on the original workstation. Check that it resolves to the intended dataset. The older 200-image configuration is separate. Plain `train.py` defaults to the COCO8 example.

~~~powershell
.\.venv\Scripts\python detect.py crowd.jpg --model yolo26s.pt --people --size 640 --conf 0.25 --headless
.\.venv\Scripts\python detect.py entrance.mp4 --people --line vertical --position 0.45 --headless --save
.\.venv\Scripts\python -m framescout.dataset local/data.yaml --output local/audit.json
.\.venv\Scripts\python compare.py --data local/data.yaml --baseline yolo26n.pt --candidate yolo26s.pt --device cpu
.\.venv\Scripts\python crowd_eval.py --data local/data.yaml --models yolo26n.pt yolo26s.pt --device cpu
.\.venv\Scripts\python benchmark.py crowd.jpg --devices cpu --warmup 3 --repeats 12
~~~

Use the [training protocol](docs/evaluation.md#protocol) when a training experiment is actually in scope. Preserve original labels before review. For a clean clone, use small synthetic test fixtures or the opt-in integration test until a dataset is provided.

<a id="quality"></a>
## Verification and release

| Change area | Checks to run and record |
| --- | --- |
| Existing Python | pytest, Ruff lint and formatting, real inference when behavior changes, regression test for the changed path |
| Rust and worker | Formatting, Clippy, unit tests, schema compatibility, process crash, cancellation, malformed messages, resource cleanup and offline startup |
| UI | Type checks, component tests, keyboard and accessibility review, resizing and high-DPI Windows, end-to-end photo and video flows |
| Storage and service | Old run import, idempotence, migration and rollback, artifact isolation, malformed input, access checks, dropped connection recovery and export reconciliation |
| Hardware | Firmware compile and simulated packets in CI. Separately record board, module, wiring, actual frame quality, disconnection and recovery on hardware. |
| Distribution | Clean install, CPU and CUDA paths, dependency and model provenance, release checksums, upgrade, rollback, uninstall and release notes |

**Before beta.** Repeat the [stability trial](apps/desktop/README.md#stability-trial) with physical cameras, CUDA and recording. Include VRAM, cold and warm latency, frame age, drops, shutdown, disk exhaustion and source loss. Extend to the expected deployment duration.

<a id="handoff"></a>
## How a future agent should continue

1. Check the latest request, applicable instructions, working tree, recent commits, source and tests. Preserve unrelated changes.
2. Read the current handoff above. Follow the latest user scope. Deliver a small end-to-end workflow.
3. Before changing contracts, identify affected clients and files. Add compatibility fixtures or migration tests.
4. Record checks passed, failed or untested. Distinguish simulated, prerecorded and physical evidence. Review staged files for private material.
5. Keep this roadmap current. Document commands in the README, runtime changes in engineering notes and measurements in the evaluation report. Link the relevant commit or CI run.

**Standing instruction for every milestone** · Before reporting a milestone complete, create a Markdown handoff in [docs/handoffs](docs/handoffs) named FROM-to-TO.md, including across phases. Preserve earlier handoffs. Refresh the Current handoff link above and roadmap checkboxes. Verify links and commands. Link the handoff in the final reply. A handoff does not start the next milestone.

Include date, scope, Git state, completed behavior, file links, decisions, checks and evidence, simulated versus physical limits, open issues, rollback and the next smallest task with an acceptance test. Record unverified work explicitly. Omit private data. At project end use FROM-to-maintenance.md.

<a id="decisions"></a>
## Decisions still open

| When | Question to resolve | Starting point |
| --- | --- | --- |
| D4 | Worker packaging | Measure bundled CPU runtime size and startup. |
| D2 | Preview transport | Benchmark bounded binary frames before shared memory. |
| D3 | Camera hardware and concurrency | Confirm OV7670, then test one and two feeds. |
| D4 | Redistribution and signing | Review licenses and release ownership. |
| W1–W5 | Remote access and retention | Local read-only first. |
| S1–S3 | Assets, hosting, domain and demo | Static preview using redistributable examples. |

**D2 evidence** · A 42-frame local pan produced five rightward crossings on CUDA after cancellation and restart. CPU recording decoded six of six frames. Loopback HTTP MJPEG exercised live capture, drops and stop. Physical webcam, RTSP and native end-to-end UI operation still need verification. See [setup and checks](apps/desktop/README.md) and [v2 protocol](packages/contracts/desktop-v2.schema.json).

**Saved runs** · [Library guide](apps/desktop/README.md#saved-runs). Nine folders, four legacy runs, 99 frames and ten events across import, refresh and rebuild. Edge layout checks used simulated data.

**Next task** · See the current handoff at the top of this guide.
