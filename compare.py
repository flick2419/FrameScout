"""Compare a candidate with the deployed baseline under identical validation settings."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from framescout.dataset import audit
from train import checksum


def decision(baseline, candidate):
    if (
        candidate["map50_95"] > baseline["map50_95"]
        and candidate["recall"] >= baseline["recall"] - 0.01
    ):
        return "review_candidate"
    return "keep_baseline"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--baseline", type=Path, default=Path("yolo26n.pt"))
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--device", default="cpu")
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--batch", type=int, default=4)
    args = p.parse_args()
    for path in [args.baseline, args.candidate]:
        if not path.is_file():
            p.error(f"Missing local model: {path}")
    data = audit(args.data)
    from ultralytics import YOLO

    output = Path("runs").resolve() / datetime.now().strftime(
        "comparison-%Y%m%d-%H%M%S-%f"
    )
    output.mkdir(parents=True)
    report = {
        "dataset": data["fingerprint"],
        "device": args.device,
        "size": args.size,
        "batch": args.batch,
    }
    for name, path in [("baseline", args.baseline), ("candidate", args.candidate)]:
        model = YOLO(str(path))
        if list(model.names.values()) != list(data["val"]["classes"]):
            p.error(f"Class order mismatch: {path}")
        result = model.val(
            data=str(args.data.resolve()),
            device=args.device,
            imgsz=args.size,
            batch=args.batch,
            workers=0,
            plots=False,
            verbose=False,
            project=str(output),
            name=name,
        )
        box = result.box
        report[name] = {
            "sha256": checksum(path),
            "map50_95": float(box.map),
            "map50": float(box.map50),
            "precision": float(box.mp),
            "recall": float(box.mr),
            "inference_ms": float(result.speed["inference"]),
        }
    report["decision"] = decision(report["baseline"], report["candidate"])
    summary = json.dumps(report, indent=2, allow_nan=False)
    (output / "comparison.json").write_text(summary, encoding="utf8")
    print(summary)
    print(output)


if __name__ == "__main__":
    main()
