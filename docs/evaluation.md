# FrameScout evaluation

## Model choice

Use YOLO26n for the initial preview and YOLO26s for crowd photos. The desktop preset selects the latter and filters for people. The one-epoch training experiment remains a local checkpoint. Its lower overall detection score and recall did not meet the review threshold.

| Checkpoint | mAP50–95 | mAP50 | Precision | Recall | Mean absolute count error |
| --- | ---: | ---: | ---: | ---: | ---: |
| YOLO26n | 42.48% | 58.03% | 67.46% | 53.54% | 5.38 |
| YOLO26s | 50.17% | 66.36% | 72.42% | 59.79% | 3.78 |
| YOLO26n after one epoch | 39.82% | 55.46% | 64.46% | 51.68% | 4.38 |

The first four metrics cover all 80 classes on 1,000 COCO validation images with 6,768 boxes. The last column covers 71 images with at least ten labeled people each, totaling 908 person labels. It is the mean absolute difference between the predicted and labeled person counts per image. YOLO26s underestimated the labels by 3.41 people per image on average, with exact counts on two photos. The preset is an aid for estimating a crowd. Review obscured people and distant groups manually.

These are local validation results used for model selection. They cannot establish performance on an independent camera feed or on directional crossing events. The crowd subset excludes empty and lightly populated scenes and cannot measure false alarms in those settings.

## Protocol

The dataset combines 198 earlier auto-labeled training images with 9,802 photos from [COCO 2017](https://cocodataset.org/) via [the 10K collection](https://huggingface.co/datasets/benjamintli/coco2017-10k) and [the validation split](https://huggingface.co/datasets/benjamintli/coco2017). All validation images come from COCO validation. Training and validation totals are 9,000 and 1,000. Images and model files are excluded from this repository.

The trial fine-tuned YOLO26n for one epoch using AdamW, an initial learning rate of 0.0001, ten frozen layers, seed 42, batch size 8 and a 640-pixel input. The comparisons used Ultralytics 8.4.265, PyTorch 2.14.1 with CUDA 13.0 and an RTX 3060 Laptop GPU. Both comparisons used the same dataset fingerprint and 640-pixel input. Count evaluation used confidence 0.25. The detection metrics use the validator's confidence sweep.

Run the same protocol on a local dataset with matching classes. Replace the checkpoint path with the one printed by the trainer. Results depend on the data. Download both official models first through the desktop viewer.

~~~powershell
python train.py --data local/data.yaml --audit --epochs 1 --batch 8 --device 0 --size 640 --freeze 10 --lr 0.0001
python compare.py --data local/data.yaml --candidate runs/train/weights/best.pt --device 0 --batch 8
python compare.py --data local/data.yaml --candidate yolo26s.pt --device 0 --batch 8
python crowd_eval.py --data local/data.yaml --models yolo26n.pt yolo26s.pt runs/train/weights/best.pt --device 0 --minimum 10 --confidence 0.25
~~~

## Live worker profile

The local D3 trial used the 160 × 120 Nano simulator street scene at up to 5 requests per second. The host was a Windows laptop with a Ryzen 9 5900HX, 16 GB RAM and an RTX 3060 Laptop GPU with 6 GiB VRAM. Workers used Ultralytics 8.4.265, PyTorch 2.14.1+cu130, YOLO26n, confidence 0.25, ByteTrack, all classes and saving off. Checkpoint SHA-256 was 9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef.

Each worker emitted 50 frames. The first five were excluded from rate, CPU and latency calculations. Paired values are per worker, in launch order. Both workers overlapped for at least 8.8 seconds of the measured interval. Sampled RSS covers the Python launcher and its interpreter at preview arrivals, including warmup. Shared pages may appear in both working sets. CPU cores are process CPU seconds per wall second. All simulator drop counters were zero because the source waits for each request.

| Device and input | Workers | CPU threads | First preview (s) | Processed FPS | Processing p50 / p95 (ms) | Age p95 (ms) | Sampled peak RSS (MiB) | Mean CPU cores |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| CPU 320 | 1 | 2 | 6.99 | 4.99 | 38.82 / 54.04 | 54.3 | 603 | 1.19 |
| CPU 320 | 2 | runtime default | 8.26, 7.99 | 4.92, 4.89 | 88.54 / 197.92, 87.56 / 209.51 | 198.4, 209.9 | 599, 599 | 3.77, 3.71 |
| CPU 320 | 2 | 2 each | 7.24, 7.54 | 5.00, 5.00 | 54.73 / 76.55, 54.29 / 75.54 | 76.9, 75.9 | 603, 603 | 1.27, 1.25 |
| CUDA 640 | 2 | runtime default | 11.76, 11.61 | 4.87, 4.88 | 200.48 / 216.18, 200.41 / 214.09 | 216.5, 214.4 | 1144, 1143 | 0.94, 0.94 |

These short trials support two CPU workers at size 320 on this machine. The preview caps concurrency at two. The CUDA check used a different size and demonstrates simultaneous execution only. The measurements cover subprocesses and binary preview reads. They exclude webview rendering, physical camera buffering and GPU memory. Performance on real cameras and memory limits on other PCs remain unverified.

Run from the root with local YOLO26n weights and psutil installed. The profiling tool uses the worker protocol directly and never opens a camera.

~~~powershell
.\.venv\Scripts\python profile_live.py --feeds 1
.\.venv\Scripts\python profile_live.py --feeds 2 --threads 0
.\.venv\Scripts\python profile_live.py --feeds 2
.\.venv\Scripts\python profile_live.py --feeds 2 --device cuda --size 640
~~~

## Desktop stability trial

On 2 January 2027, the Windows Rust supervisor ran two independent Python workers for **1,800.001 seconds of overlap** after five warmup frames each. The machine, checkpoint and simulator were the same as in the [short trial](#live-worker-profile). Each worker ran ByteTrack on CPU at input size 320 with two PyTorch threads after the first prediction. Both used the 160 × 120 street pan, capped at five requests per second. Saving was off. The workstation also ran development checks during the first part of this trial.

| Feed | Processed / previews | FPS | Processing p50 / p95 (ms) | Age p50 / p95 (ms) | Longest preview gap (ms) | First preview (s) | Stop (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 8,982 / 8,982 | 4.990 | 44.70 / 91.25 | 44.9 / 91.7 | 605 | 11.750 | 1.523 |
| B | 8,982 / 8,982 | 4.990 | 44.50 / 91.44 | 44.7 / 91.9 | 427 | 11.716 | 1.186 |

Both source drop counters stayed at zero by design. There were no missing preview numbers during the timed window. After A stopped, B progressed from the most recent buffered frame, 8,995, to 8,998 before its own stop. Both workers exited within the three-second cancellation allowance. None of six observed descendants remained after shutdown.

Across 1,449 process samples, the descendants' combined working set peaked at 1,222.55 MiB and the Rust test host peaked at 6.62 MiB. Median worker-tree RSS fell from 1,221.37 MiB at 60–120 seconds to 435.53 MiB at 1,680–1,740 seconds. Median handles moved from 1,126 to 1,110, with 70 on the host throughout. A separate 142-sample check from second 355 to 1,797 measured combined Windows private committed memory between 2,085.60 and 2,090.92 MiB. The lower final RSS does not imply a smaller memory requirement. These samples cannot rule out slow growth over a longer deployment.

Ten subsequent cold starts alternated slots in the same supervisor. Each reached six frames and stopped. All 30 observed descendants exited. Across these cycles the median / p95 times were 5.831 / 6.537 seconds to first preview, 453.09 / 562.02 ms for first-frame processing and 909.5 / 1,020 ms for stopping. The highest sampled descendant RSS in this stage was 608.73 MiB.

During a separate cancellation check on the local 42-frame clip, the second CUDA frame took 3.84 seconds. Profiling showed deferred PyTorch imports. The initial three-second stop deadline caused forced termination. With the extended allowance for this startup interval, cancellation completed normally and the restarted clip processed all 42 frames on CUDA with five rightward crossings. The 30-minute CPU trial preceded the change to forced-exit reporting. Both measured stops and all ten restarts finished below the original deadline.

After the shutdown changes, a 10.016-second repeat delivered 50 of 50 previews per feed and two more cold cycles passed without surviving descendants. In the rebuilt Windows app, Feed A remained idle while Feed B displayed live simulator tracks. Closing the window with Alt+F4 left no FrameScout host or worker and no new recording folder. Separate tests injected disk-full errors, a partial Nano packet and a loopback HTTP stream disconnect. The local suites passed 93 Python tests, 20 Rust regression tests and 13 UI tests. The two long-running Rust checks were run separately.

See the [trial commands](../apps/desktop/README.md#stability-trial) and [metric definitions](engineering.md#stability-measurements). The 30-minute trial covers the native supervisor, preview mailbox and real CPU inference on synthetic inputs. It excludes webview rendering, webcam drivers, USB hardware, sustained recording, CUDA and VRAM. Physical acceptance remains in [issue #1](https://github.com/flick2419/FrameScout/issues/1).
