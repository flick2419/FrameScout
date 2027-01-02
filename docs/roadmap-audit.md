# FrameScout roadmap audit before D4

2 January 2027 · [Agent guide](../AGENTS.md) · [D4 handoff](handoffs/D3-to-D4.md)

The comparison uses the 1 January plan supplied in the conversation, the evolving local guide and the working tree on main over Python baseline 3985bc3. Git has no committed copy of the original guide at that revision. This is a requirements review of the local preview. No installer or release was built in this review.

## Desktop requirements

| Original requirement | Evidence and status | Work still open |
| --- | --- | --- |
| Keep the original viewer and CLI | [Tk launcher](../FrameScout.cmd), [viewer](../app.py), [CLI](../detect.py), [shared engine](../framescout/engine.py). Separate [native launcher](../FrameScout-Desktop.cmd). | Preserve both launchers. No retirement decision. |
| D1 fixtures and parity | [Street](../packages/contracts/manhattan.json) and [empty](../packages/contracts/empty.json) fixtures. [Worker tests](../tests/test_worker.py) compare the v1 photo worker to recorded CLI labels, counts and boxes within one pixel. The Rust v2 photo check verifies counts. | Prove packaged v2 box parity as well. Verify a clean build from the subsequent [D3 checkpoint](https://github.com/flick2419/FrameScout/commit/0f3aa2a101426972e6fadfd31f573c051c21e9ab). |
| D1 UI and failure handling | [React](../apps/desktop/src/App.tsx), [UI tests](../apps/desktop/src/App.test.tsx), [Rust host](../apps/desktop/src-tauri/src/main.rs) and [supervisor](../apps/desktop/src-tauri/src/worker.rs) cover selection, digest validation, errors, cancel, stale sessions, malformed responses and retry. Photo preview is in memory. | Complete keyboard, accessibility, resize and high-DPI review. Repeat on a clean Windows machine. |
| D2 inputs and recording | [Capture](../framescout/capture.py) preserves file order and uses one pending live frame. Six-frame CPU export and loopback HTTP MJPEG stop and loss tests exist. Native saving covers video and live inputs. Tk and CLI also save photos. | Physical webcam, RTSP, long recorded sessions and native photo saving parity remain open. Reconnect is manual. |
| D2 settings, tracking and counts | [Controls](../apps/desktop/src/SessionSettings.tsx) expose CPU, Auto, CUDA, YOLO26n/s, size, confidence, people, crowd preset, tracking and line controls. [Crossings](../framescout/analytics.py) retain the anchor, margin, confirmation and expiry rules. CUDA clip recovery passed. | Trails, polygon zones, heatmaps and GPU monitoring are optional. Validate movement accuracy against hand labels before field claims. |
| D2 library | [SQLite migration](../apps/desktop/src-tauri/src/library_v1.sql) and [tests](../apps/desktop/src-tauri/src/library_tests.rs) cover reindexing, rollback, locks, isolation and incomplete files. Prior local import found nine folders including four legacy runs, 99 frames and ten crossings. | Preserve originals during installed-path migration. Rebuild the index from saved folders. |
| D3 hardware | [Sketch](../firmware/NanoCam/NanoCam.ino), [decoder](../framescout/nano.py) and [simulator](../framescout/nano_sim.py) implement the F request, RGB565 header and 38,400-byte 160 × 120 payload. | [Issue #1](https://github.com/flick2419/FrameScout/issues/1) confirmed open. Verify wiring, firmware, USB throughput, color, timeout, unplug and reconnect on hardware later. No firmware replacement without explicit approval. |
| D3 concurrency and reliability | [Measurements](evaluation.md#desktop-stability-trial) cover one and two workers, independent stops, fault isolation and ten cold restarts. [Storage tests](../tests/test_recording.py) inject write failures. A separate native UI check closed an active simulated feed without leftover workers. | Two physical feeds, sustained CUDA and VRAM, real disk exhaustion and long recording remain unverified. Python still owns capture. Benchmark Rust only if an adapter is proposed. |
| D4 installer and desktop exit | [Tauri configuration](../apps/desktop/src-tauri/tauri.conf.json) has bundling disabled. Version 0.1.0 identifies a preview. | All distribution checks remain open. See the [handoff](handoffs/D3-to-D4.md). |

## Contracts, data and later phases

- **Architecture.** The app uses Tauri, Rust, React, TypeScript, Vite, Tailwind and Python. [Worker v2](../packages/contracts/desktop-v2.schema.json) uses private pipes, bounded JSON and binary previews. [Photo v1](../packages/contracts/photo-v1.schema.json) remains for legacy tests. The [client](../apps/desktop/src/client.ts) invokes native commands and polls the latest preview. Shared browser components, subscription APIs and generated types remain proposals. Device modes in hello are capabilities. Check the returned device on actual inference.
- **Portable data.** [Schema 1](engineering.md#run-files) remains authoritative. SQLite stores runs and crossings keyed by run, frame and ordinal. Separate artifact and model tables were proposals. Direction totals are cumulative. Never sum occupancy as visitors. Source timestamps, explicit UTC timing and model digests per run are future work. No new run schema was introduced.
- **Models.** Local file counts matched 9,000 training and 1,000 validation images with matching label-file counts. The existing private audit reports 67,449 + 6,768 boxes across 80 classes. This review did not decode or relabel all images. The [evaluation record](evaluation.md#model-choice) agrees with all three baseline rows and the 71-image crowd subset. Keep YOLO26n general and YOLO26s people-only at 640 and 0.25 for crowds. The one-epoch experiment remains local. Training, label review, comparison and benchmarking stay separate from the installer.
- **Build and privacy.** npm and Cargo lockfiles exist locally. [Python requirements](../requirements.txt) do not lock the full CPU or CUDA runtime. [CI](../.github/workflows/tests.yml) defines Python, inference, firmware and Windows desktop checks. A remote green build for these local edits has not been verified. Keep private recordings, datasets, paths, logs, weights and signing material out of Git and release builds.
- **W1–W5 and S1–S4.** No dashboard, hosted service or public site is implemented here. Preserve the order in the [roadmap](../AGENTS.md#dashboard). Start with authenticated read-only loopback access once the desktop format and index are stable. Later browser analytics, reconnect, reports and optional sharing must reconcile against desktop records. [Public pages](../AGENTS.md#website) must use approved examples and verified downloads only.

## Verification at handoff

| Check | Result |
| --- | --- |
| Fresh default Python, UI and Rust suites | 86 passed and 7 skipped in Python, 13 passed in Vitest, 15 passed and 7 ignored in Rust |
| Reanalysis of saved local stability reports | 1,800.001 s with 8,982 frames each and ten cycles. Final short repeat 10.016 s with 50 frames each and two cycles. No sampled descendants survived either run. |
| Earlier D3 integration evidence | 93 Python, 13 UI and 20 Rust regression tests passed. The two stability tests ran separately. The 30-minute test preceded the shutdown change. The short repeat used the updated build. |

The default suites overlap the full suites. Do not add their totals. This review did not rerun training, hardware tests, the full endurance interval or remote CI.
