"""Fine-tune a detector on a YOLO-format dataset."""

import argparse
from pathlib import Path


def main():
    from ultralytics import YOLO

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", default="coco8.yaml")
    p.add_argument("--model", default="yolo26n.pt")
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--device", default=None)
    args = p.parse_args()
    model = YOLO(args.model)
    model.train(
        data=args.data,
        imgsz=args.size,
        batch=args.batch,
        epochs=args.epochs,
        workers=0,
        seed=42,
        device=args.device,
        project=str(Path("runs").resolve()),
        name="train",
        plots=False,
    )
    print("Best weights:", model.trainer.best)


if __name__ == "__main__":
    main()
