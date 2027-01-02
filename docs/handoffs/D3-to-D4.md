# FrameScout · D3 → D4 handoff

2 January 2027 · [Roadmap](../../AGENTS.md#desktop) · [Audit and evidence](../roadmap-audit.md) · [Build guide](../../apps/desktop/README.md)

## Start here in a fresh session

D3 software and simulated stability checks passed locally. **D4 has not started.** When the user starts D4, first prove a bundled CPU worker can analyze one photo offline outside the checkout. Keep the working Tk viewer, CLI and development preview available. Leave physical Arduino work in [open issue #1](https://github.com/flick2419/FrameScout/issues/1). Dashboard and website follow the desktop phase.

**Source checkpoint** · [0f3aa2a](https://github.com/flick2419/FrameScout/commit/0f3aa2a101426972e6fadfd31f573c051c21e9ab) contains the D1–D3 desktop sources, worker, contracts, tests and CI on top of Python baseline 3985bc3. Use main including this handoff for future work. Check the working tree before editing and preserve unrelated changes. A fresh checkout needs the documented development setup and trusted local weights. Private recordings, datasets, logs and build directories are excluded. This checkpoint is source only.

## What must keep working

- Rust owns selection, per-session cancellation, two live slots and Windows child containment. Python owns the detector, ByteTrack, capture and opt-in recording. React consumes [v2](../../packages/contracts/desktop-v2.schema.json) through [native commands](../../apps/desktop/src/client.ts). Preserve v1 photo compatibility and schema 1 saved runs.
- [Prior test results](../evaluation.md#desktop-stability-trial) include a 30-minute simulated dual CPU trial, ten restarts and a separate CUDA clip. The updated host distinguishes forced interruption from a normal stop. A stop after the first CUDA stream frame allows eight seconds for delayed imports. Other stop acknowledgments allow three seconds. Exit after the terminal message allows five seconds.
- The original [Tk launcher](../../FrameScout.cmd) and [CLI](../../detect.py) are fallbacks. The [desktop launcher](../../FrameScout-Desktop.cmd) uses a checkout-bound debug build. Do not redirect either launcher to a prototype.

## Packaging dependencies to resolve

| Current dependency | D4 requirement |
| --- | --- |
| [Rust host](../../apps/desktop/src-tauri/src/main.rs) derives root from CARGO_MANIFEST_DIR and starts .venv/Scripts/python.exe | Resolve the installed worker from a trusted app resource directory. Keep the development path explicit. Never take an executable path from the UI. |
| [Worker](../../framescout/worker.py) finds model IDs as relative .pt files and [simulator](../../framescout/nano_sim.py) locates the street sample relative to source | Separate installed resources and trusted model storage from the working directory. Test a missing or invalid model and recovery. Use the approved photo and gray fixture. |
| [Recorder](../../framescout/recording.py) writes relative outputs. [Library](../../apps/desktop/src-tauri/src/library.rs) receives the checkout output root and the host derives the index name from the checkout | Agree on writable per-user storage for runs and a disposable index. Make worker, library and Explorer agree. Support existing folders without silently moving or deleting them. |
| [Tauri](../../apps/desktop/src-tauri/tauri.conf.json) disables bundling. Python dependencies are only partly pinned | Lock a reproducible Windows x64 CPU runtime separately from optional CUDA. Record exact versions, size, cold start and offline behavior. Installer format and packaging tool remain undecided. |

## First acceptance test

1. Build an isolated worker prototype using the existing inference path. Stage it outside the repository with the required runtime and an already provisioned trusted YOLO26n model. Keep model redistribution undecided.
2. From an unrelated working directory on a clean CPU-only Windows environment, exercise the same private v2 pipes without the checkout, system Python, developer tools or network access. Check hello, ready, frame and exactly one terminal event.
3. At 640 px and 0.25 confidence compare [street](../../packages/contracts/manhattan.json) and [empty](../../packages/contracts/empty.json) with their recorded labels and boxes. Expect seven cars, four traffic lights and two people on the street fixture and zero on gray. Allow one pixel per coordinate. Confirm CPU, no saved run with saving off and no surviving worker.
4. Exercise a missing model, cancellation and successful retry. Record OS, device, build identity, runtime versions, checkpoint digest, startup time and evidence. A developer-machine test alone leaves the clean-machine check open.

## Remaining D4 acceptance and rollback

- Connect the bundled worker to the Windows host. Produce a versioned installer and test photo, ordered video with decoded export, tracking, live start/stop, device loss, restart and saved-run retrieval. Include keyboard, high-DPI, CPU-only and NVIDIA checks. Mark simulated and physical evidence separately.
- Verify install, offline launch after model setup, upgrade, rollback and uninstall while preserving runs. Test legacy imports and index rebuild. Use disposable test data. Roll back to the previous working build or development launcher and rebuild the index from original folders if needed.
- Before distribution, review project, dependency, checkpoint and example rights, verify trusted digests, sign where available and disclose unsigned artifacts. Record installer size, storage, supported hardware, limitations, recovery steps, checksums and release notes. Keep signing material private. Publish only an approved release.
- At D4 completion, create **docs/handoffs/D4-to-W1.md**, refresh the pointer in [AGENTS.md](../../AGENTS.md#handoff), and include outstanding desktop gates. W1 begins with a local read-only service after the run format and index are stable.

## Recheck the source build

PowerShell from the repository root with the existing virtual environment, npm dependencies and Cargo on PATH. These checks passed during this review. See the [audit](../roadmap-audit.md#verification-at-handoff) for counts and the [desktop guide](../../apps/desktop/README.md#verify) for opt-in model, GPU and stability tests.

~~~powershell
git status --short --branch
git log -1 --oneline
.\.venv\Scripts\python -m pytest -q
npm.cmd --prefix apps/desktop test
cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml -j 4
~~~
