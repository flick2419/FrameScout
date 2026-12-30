"""Measure warmed-up, end-to-end prediction latency on one local image."""

import argparse
import json
import math
import statistics
import time
from pathlib import Path

import cv2

from train import checksum


def measure(predict, synchronize, repeats, warmup):
    samples = []
    for i in range(warmup + repeats):
        start = time.perf_counter()
        result = predict()
        synchronize()
        elapsed = time.perf_counter() - start
        if i >= warmup:
            samples.append(elapsed * 1000)
    return {
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(sorted(samples)[math.ceil(0.95 * repeats) - 1], 3),
        "detections": len(result.boxes),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--model", type=Path, default=Path("yolo26n.pt"))
    parser.add_argument("--devices", nargs="+", default=["cpu"], choices=["cpu", "0"])
    parser.add_argument("--size", type=int, default=640)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1 or args.warmup < 0 or args.size < 32 or args.size % 32:
        parser.error(
            "Use positive repeats, nonnegative warmup and a multiple of 32 for size."
        )
    if not args.model.is_file() or not args.image.is_file():
        parser.error("Provide a local image and an existing checkpoint.")
    frame = cv2.imread(str(args.image))
    if frame is None:
        parser.error("Image could not be decoded")
    import torch
    from ultralytics import YOLO

    if "0" in args.devices and not torch.cuda.is_available():
        parser.error("CUDA requested but unavailable.")
    report = {
        "warmup": args.warmup,
        "repeats": args.repeats,
        "size": args.size,
        "weights_sha256": checksum(args.model),
        "torch": torch.__version__,
        "devices": {},
    }
    for device in args.devices:
        model = YOLO(str(args.model))

        def predict(model=model, device=device):
            return model.predict(frame, imgsz=args.size, device=device, verbose=False)[
                0
            ]

        sync = torch.cuda.synchronize if device == "0" else lambda: None
        label = torch.cuda.get_device_name(0) if device == "0" else "cpu"
        report["devices"][label] = measure(predict, sync, args.repeats, args.warmup)
        del model
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
