# FrameScout

[![Tests](https://github.com/flick2419/FrameScout/actions/workflows/tests.yml/badge.svg)](https://github.com/flick2419/FrameScout/actions/workflows/tests.yml)

Detect objects, follow tracks and count directional crossings on a local computer. Use the Windows desktop viewer or run the same inference pipeline from a terminal.

| Task | Source | Result |
| --- | --- | --- |
| Detect | Photo, file, webcam, stream or Nano | Bounding boxes, confidence and class counts |
| Track IDs | Video or live input | ByteTrack IDs for the current session |
| Count | Video or live input | Left and right or up and down crossing events |
| Review and train | Local YOLO dataset | Editable labels, dataset audit and model comparison |

[Project roadmap and agent guide](AGENTS.md) · [Architecture and event semantics](docs/engineering.md) · [Training and evaluation](#train-and-evaluate) · [Arduino setup](#arduino-nano-33-ble-sense-rev2)

## Windows desktop preview

[Build and run the desktop app](apps/desktop/README.md) with **FrameScout-Desktop.cmd**. Choose **Photo**, **Video** or **Live**. The React and Rust app uses the Python engine for CPU or NVIDIA CUDA inference, ByteTrack IDs, line crossings and optional local video recording. The original **FrameScout.cmd** still launches the Tk viewer, including its experimental Nano support.

Choose **[Live → Dual view](apps/desktop/README.md#dual-view)** to monitor two sources side by side. Each feed has its own settings, counters, stop control and optional recording. Use two Nano simulators to try this without hardware or run the [desktop stability trial](apps/desktop/README.md#stability-trial).

Choose **[Saved runs](apps/desktop/README.md#saved-runs)** to search local recording folders by class, model, status or run ID. Filter by source and date, inspect peak counts and crossing events, preview recorded photos and locate files in Explorer.

## Start on Windows

Install Python 3.13 with Tk, then double-click **FrameScout.cmd**. The first launch creates a virtual environment and installs dependencies. Or run these commands from the project folder in PowerShell.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py
~~~

Select **Open photo or video**, choose a file and press **Start detection**. For a webcam, type 0 in the source box. You can also enter a local network camera's RTSP or HTTP stream URL. Adjust confidence before starting a run. Choose **People only** for crowd counting. The viewer lists the six most frequent classes and the total number of detections.

The default [YOLO26n](https://docs.ultralytics.com/models/yolo26/) weights download on first use and cover 80 common COCO categories. Try the larger s or m models for more detail. Small, distant and overlapping people may be missed or counted twice. The object total describes the current frame. For movement counts choose **Count left / right** or **Count up / down**, adjust the line position and enable **People only** for pedestrian traffic. A return trip counts again. Track IDs are temporary. Use only trusted model files.

For crowd photos, click **Use crowd photo settings** before starting. This uses YOLO26s at 640 pixels, confidence 0.25 and people only. On a local 71-image crowd subset, the mean absolute count error fell from 5.38 to 3.78 people per photo compared with YOLO26n. Both models tended to undercount. See the [evaluation report](docs/evaluation.md) for the dataset, settings and limits.

## Command line

Run the following examples with the virtual environment active, or replace python with the environment's Python executable.

~~~powershell
python detect.py crowd.jpg --people --size 960 --save
python detect.py street.mp4 --headless --save --track
python detect.py entrance.mp4 --people --line vertical --position 0.45 --save
python detect.py 0 --conf 0.35
python detect.py nano:COM15 --size 320
~~~

Press Q or Escape during video, or any key after viewing a photo. Use --limit 100 for a bounded run. Use --device cpu for CPU or --device 0 with a CUDA-enabled PyTorch installation. For a live feed, start with the nano model at size 320.

CLI frame summaries are JSON. Saved runs include a summary.json with completion status, processing time, dropped frames and movement totals. Use **Open saved run** after a desktop session.

Saving is opt-in. Each run creates its own folder under outputs with a JPEG or silent MP4 and detections.jsonl. Each JSON line contains the frame number, counts and detections with label, confidence and pixel coordinates [left, top, right, bottom]. Live recordings use nominal source FPS, so playback time can differ from elapsed time.

## NVIDIA setup

Use a CUDA-enabled [PyTorch wheel](https://pytorch.org/get-started/previous-versions/) compatible with your GPU driver. The following commands target Windows Python 3.13 and the CUDA 13.0 build. Skip this step for CPU use.

~~~powershell
.\.venv\Scripts\python -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu130
.\.venv\Scripts\python -c "import torch; print(torch.cuda.is_available())"
~~~

If the check prints True, select CUDA 0 or pass --device 0. Reduce batch size first if training exhausts video memory.

### Measure prediction time

After the first model download, benchmark the same image and checkpoint on each available device. Use --devices cpu on computers without CUDA.

~~~powershell
python benchmark.py crowd.jpg --devices cpu 0 --repeats 12 --warmup 3
~~~

The command reports median and p95 time for the prediction call, excluding file decoding, model loading, drawing and recording. A single image cannot establish sustained video throughput.

## Train and evaluate

1. Run the example below to test the pipeline on the downloadable COCO8 sample. A single epoch is a setup check.
2. For custom data, create local/dataset/images/train and local/dataset/images/val. Keep frames from the same recording in one split. Put matching YOLO text files under labels/train and labels/val inside the dataset. Use unique filename stems in each folder.
3. Save the example configuration below as local/data.yaml. Replace the absolute path and class names with your own, preserving the class order of existing labels. Each label line has a zero-based class ID followed by normalized center x, center y, width and height.
4. Review both splits. Select a class, drag to add a box, and right-click inside a box to remove it. **Save and next** creates or replaces the label file. **Skip changes** leaves it untouched. Work on a copy. Empty saved labels mark background images.
5. Fine-tune and load the best checkpoint printed by the training script. Keep an independently hand-labeled test set for comparing models. Labels generated by a detector measure agreement with that detector and can reproduce its mistakes.

~~~yaml
path: C:/projects/FrameScout/local/dataset
train: images/train
val: images/val
names: [person, bicycle, car]
~~~

~~~powershell
python train.py
python review.py local/data.yaml --split train
python review.py local/data.yaml --split val
python -m framescout.dataset local/data.yaml --output local/audit.json
python train.py --data local/data.yaml --audit --epochs 30 --batch 4 --size 640
python detect.py crowd.jpg --model runs/train/weights/best.pt
~~~

The strict audit expects the folder layout above and an absolute dataset path. It decodes each image, checks label bounds and class IDs, detects exact decoded duplicates, and fingerprints both splits. Use an empty text file for a background image. The audit cannot determine whether an annotation is correct. Training writes experiment.json beside the trainer's arguments and metrics. Resume an interrupted run with python train.py --resume runs/train/weights/last.pt.

Compare local checkpoints with matching classes on the same validation set. Substitute your actual checkpoint paths.

~~~powershell
python compare.py --data local/data.yaml --baseline yolo26n.pt --candidate runs/train/weights/best.pt --device cpu
~~~

The JSON report in runs/comparison-* recommends review only when mAP50–95 increases and recall falls by at most one percentage point. This is a project default. Inspect minority classes, latency and real camera footage before deploying a candidate. The comparison never overwrites weights.

Training starts from pretrained weights. For random initialization pass --model yolo26n.yaml and plan for a much larger dataset. The training class list defines what the resulting detector can recognize. Repeated runs use distinct directories, so check the printed weights path. See [Ultralytics training](https://docs.ultralytics.com/modes/train/).

## Nano simulator

Use **Live → Nano simulator → Street scene → Start simulator** in the [desktop preview](apps/desktop/README.md#nano-simulator). This exercises the NanoCam packet decoder, local model and tracker without opening a camera or serial port. Try color bars or inject a timeout, partial frame or disconnect after ten frames. Simulation uses an existing photo and does not establish physical camera performance.

~~~powershell
.\.venv\Scripts\python detect.py nano-sim --headless --device cpu --size 320 --track --limit 10
~~~

## Arduino Nano 33 BLE Sense Rev2

**Physical connection deferred** · [Follow hardware validation in issue #1](https://github.com/flick2419/FrameScout/issues/1). The steps below apply to physical hardware only. Confirm the board and camera first. Obtain explicit approval before replacing firmware.

This experimental adapter assumes a separate OV7670 camera wired according to the [Arduino_OV767X example](https://github.com/arduino-libraries/Arduino_OV767X/blob/master/examples/CameraCaptureRawBytes/CameraCaptureRawBytes.ino). Confirm the module and wiring before use. The sketch compiled with Arduino Mbed OS Nano Boards 4.6.0 and Arduino_OV767X 0.0.2. The library reports an architecture warning. Physical camera capture still needs verification.

~~~powershell
arduino-cli core install arduino:mbed_nano
arduino-cli lib install Arduino_OV767X
arduino-cli board list
arduino-cli compile --fqbn arduino:mbed_nano:nano33ble firmware/NanoCam
~~~

Uploading replaces the existing sketch. Save its source first and substitute the actual board port. Close Serial Monitor before running detection.

~~~powershell
arduino-cli upload -p COM15 --fqbn arduino:mbed_nano:nano33ble firmware/NanoCam
python detect.py nano:COM15 --size 320
~~~

The computer requests each frame with the byte F over USB serial. The board replies with an RGB565 line followed by 38,400 big-endian bytes for a 160 x 120 frame. The PC runs YOLO. This low-resolution feed is intended for nearby objects. Use a higher-resolution camera for crowds.

## Development

~~~powershell
python -m pip install pytest ruff==0.17.8
python -m pytest -q
ruff check .
~~~

Keep datasets, model checkpoints, camera credentials and recordings private. The repository excludes local/, runs/, outputs/ and common model and media files. Review staged files before pushing. Dependencies and pretrained models retain their own licenses. See [Ultralytics licensing](https://www.ultralytics.com/license).
