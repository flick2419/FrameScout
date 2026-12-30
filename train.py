"""Fine-tune a detector and record the inputs needed to reproduce an experiment."""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

from framescout.dataset import audit


def checksum(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", default="coco8.yaml")
    p.add_argument("--model", default="yolo26n.pt")
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--device")
    p.add_argument("--workers", type=int, default=0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--audit",
        action="store_true",
        help="Verify a local FrameScout dataset and fingerprint all images and labels",
    )
    p.add_argument("--lr", type=float, help="Initial learning rate with AdamW")
    p.add_argument(
        "--freeze", type=int, default=0, help="Number of backbone layers to freeze"
    )
    p.add_argument(
        "--resume", type=Path, help="Resume an interrupted run from its trusted last.pt"
    )
    args = p.parse_args()
    if (
        min(args.epochs, args.batch, args.size) < 1
        or args.size % 32
        or min(args.workers, args.freeze) < 0
    ):
        p.error("Invalid training dimensions, workers or frozen layer count.")
    if args.lr is not None and not 0 < args.lr < 1:
        p.error("--lr must be between 0 and 1")
    if args.resume and args.audit:
        p.error("Use the standalone audit before resuming a checkpoint.")
    dataset = audit(args.data) if args.audit else None
    from ultralytics import YOLO

    if args.resume:
        model = YOLO(str(args.resume))
        model.train(resume=True, **({"device": args.device} if args.device else {}))
        print("Best weights:", model.trainer.best)
        return

    model = YOLO(args.model)
    run_info = {
        "schema": 1,
        "dataset": dataset,
        "packages": {
            pkg: version(pkg)
            for pkg in ("ultralytics", "torch", "torchvision", "numpy", "opencv-python")
        },
        "initial_weights_sha256": checksum(args.model)
        if Path(args.model).is_file()
        else None,
    }

    def record(trainer):
        (Path(trainer.save_dir) / "experiment.json").write_text(
            json.dumps(run_info, indent=2), encoding="utf8"
        )

    model.add_callback("on_train_start", record)
    options = {"optimizer": "AdamW", "lr0": args.lr} if args.lr is not None else {}
    model.train(
        data=args.data,
        imgsz=args.size,
        batch=args.batch,
        epochs=args.epochs,
        workers=args.workers,
        seed=args.seed,
        device=args.device,
        freeze=args.freeze,
        project=str(Path("runs").resolve()),
        name="train",
        plots=False,
        **options,
    )
    trainer = model.trainer
    run_info["best_sha256"] = checksum(trainer.best)
    record(trainer)
    print("Best weights:", trainer.best)


if __name__ == "__main__":
    main()
