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
