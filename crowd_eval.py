"""Evaluate per-image person counts on annotated crowded scenes."""

import argparse
import json
import statistics
from pathlib import Path

import yaml


def crowd_sample(config, minimum):
    data = yaml.safe_load(config.read_text(encoding="utf8"))
    root = config.parent / Path(data.get("path", "."))
    values = data["names"]
    ids = [i for i in range(len(values)) if values[i] == "person"]
    if not ids:
        raise ValueError("The dataset must include a person class")
    if Path(data["val"]) != Path("images/val"):
        raise ValueError("Expected images/val in the dataset config")
    sample = []
    for file in sorted((root / "images/val").iterdir()):
        if file.suffix.lower() not in {
            ".jpg",
            ".jpeg",
            ".png",
            ".bmp",
            ".webp",
            ".tif",
            ".tiff",
        }:
            continue
        labels = (root / "labels/val" / (file.stem + ".txt")).read_text(
            encoding="utf-8-sig"
        )
        count = sum(
            int(row.split()[0]) == ids[0] for row in labels.splitlines() if row.strip()
        )
        if count >= minimum:
            sample.append((file, count))
    if not sample:
        raise ValueError("No validation images meet the minimum person count")
    return sample


def summarize(errors):
    return {
        "images": len(errors),
        "mean_absolute_error": round(statistics.mean(map(abs, errors)), 3),
        "mean_signed_error": round(statistics.mean(errors), 3),
        "exact_counts": errors.count(0),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--models", type=Path, nargs="+", required=True)
    parser.add_argument("--minimum", type=int, default=10)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--size", type=int, default=640)
    args = parser.parse_args()
    if (
        args.minimum < 1
        or not 0 < args.confidence <= 1
        or args.size < 32
        or args.size % 32
    ):
        parser.error("Check minimum count, confidence and inference size")
    if not all(path.is_file() for path in args.models):
        parser.error("Use existing local model files")
    sample = crowd_sample(args.data.resolve(), args.minimum)
    from ultralytics import YOLO

    from train import checksum

    report = {
        "minimum": args.minimum,
        "confidence": args.confidence,
        "size": args.size,
        "labeled_people": sum(n for _, n in sample),
        "results": [],
    }
    for path in args.models:
        model = YOLO(str(path))
        classes = [i for i, label in model.names.items() if label == "person"]
        if not classes:
            parser.error(f"{path.name} has no person class")
        errors = []
        for image, expected in sample:
            [prediction] = model.predict(
                str(image),
                classes=classes,
                device=args.device,
                conf=args.confidence,
                imgsz=args.size,
                verbose=False,
            )
            errors.append(len(prediction.boxes) - expected)
        report["results"].append(
            {"model": path.name, "sha256": checksum(path), **summarize(errors)}
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
