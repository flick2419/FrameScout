"""Validate a local detection dataset and fingerprint the exact inputs."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import yaml


def inspect_pair(pair):
    image, label, names = pair
    data = image.read_bytes()
    pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if pixels is None:
        raise ValueError(f"Unreadable image: {image}")
    content = label.read_bytes()
    labels = []
    seen = set()
    for i, line in enumerate(content.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            cls, *coords = line.split()
            category = int(cls)
            x, y, w, h = map(float, coords)
            if category not in names or not all(
                0 < extent <= 1
                and center - extent / 2 >= -1e-5
                and center + extent / 2 <= 1.00001
                for center, extent in ((x, w), (y, h))
            ):
                raise ValueError
            key = (category, x, y, w, h)
            if key in seen:
                raise ValueError
            seen.add(key)
            labels.append(category)
        except ValueError as exc:
            raise ValueError(f"Invalid or repeated box at {label}:{i}") from exc
    digest = hashlib.sha256(pixels)
    digest.update(str(pixels.shape).encode())
    return image, digest.hexdigest(), hashlib.sha256(content).hexdigest(), labels


def audit(config, workers=4):
    config = Path(config).resolve()
    data = yaml.safe_load(config.read_text(encoding="utf8"))
    root = config.parent / Path(data.get("path", "."))
    names = data["names"]
    if isinstance(names, list):
        names = dict(enumerate(names))
    if (
        not names
        or set(names) != set(range(len(names)))
        or len(set(names.values())) != len(names)
    ):
        raise ValueError("Class IDs must start at zero with distinct names")
    fingerprint = hashlib.sha256(json.dumps(names, sort_keys=True).encode())
    seen = {}
    report = {}
    for split in ("train", "val"):
        if Path(data[split]) != Path("images") / split:
            raise ValueError("Audit expects images/train and images/val")
        images = root / "images" / split
        labels = root / "labels" / split
        files = sorted(
            f
            for f in images.iterdir()
            if f.suffix.lower()
            in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
        )
        stems = {f.stem for f in files}
        if (
            not files
            or len(stems) != len(files)
            or stems != {f.stem for f in labels.glob("*.txt")}
        ):
            raise ValueError(
                f"Expected one label file per image and unique stems in {split}"
            )
        counts = Counter()
        empty = 0
        pairs = ((f, labels / (f.stem + ".txt"), names) for f in files)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for path, digest, annotation, classes in pool.map(inspect_pair, pairs):
                if digest in seen:
                    raise ValueError(f"Duplicate image: {path} matches {seen[digest]}")
                seen[digest] = path
                counts.update(classes)
                empty += not classes
                fingerprint.update(
                    json.dumps([split, path.name, digest, annotation]).encode()
                )
        report[split] = {
            "images": len(files),
            "boxes": sum(counts.values()),
            "backgrounds": empty,
            "classes": {name: counts[i] for i, name in sorted(names.items())},
        }
    return {"schema": 1, "fingerprint": fingerprint.hexdigest(), **report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(audit(args.config), indent=2)
    if args.output:
        args.output.write_text(result, encoding="utf8")
    print(result)
