import cv2
import numpy as np
import pytest

from compare import decision
from framescout.dataset import audit


@pytest.fixture
def data(tmp_path):
    config = tmp_path / "data.yaml"
    config.write_text("names: [person]\ntrain: images/train\nval: images/val\n")
    for i, split in enumerate(("train", "val")):
        images = tmp_path / "images" / split
        labels = tmp_path / "labels" / split
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        assert cv2.imwrite(
            str(images / "sample.png"), np.full((32, 32, 3), i, np.uint8)
        )
        (labels / "sample.txt").write_text("0 0.5 0.5 0.4 0.5\n")
    return config


def test_fingerprint_and_background(data):
    a = audit(data)
    assert a == audit(data)
    assert a["train"]["classes"] == {"person": 1}
    (data.parent / "labels/val/sample.txt").write_text("")
    b = audit(data)
    assert a["fingerprint"] != b["fingerprint"]
    assert b["val"]["backgrounds"] == 1


@pytest.mark.parametrize(
    "text",
    [
        "1 0.4 0.4 0.5 0.5",
        "0 0.9 0.5 0.5 0.5",
        "0 nan 0.5 0.4 0.1",
        "0 0 0 0 0",
        "malformed",
    ],
)
def test_bad_annotation(data, text):
    (data.parent / "labels/val/sample.txt").write_text(text)
    with pytest.raises(ValueError, match="Invalid"):
        audit(data)


def test_leakage(data):
    (data.parent / "images/val/sample.png").write_bytes(
        (data.parent / "images/train/sample.png").read_bytes()
    )
    with pytest.raises(ValueError, match="Duplicate"):
        audit(data)


def test_orphan(data):
    (data.parent / "labels/val/extra.txt").touch()
    with pytest.raises(ValueError, match="label file"):
        audit(data)


def test_promotion_requires_map_and_recall():
    base = {"map50_95": 0.4, "recall": 0.6}
    assert decision(base, base) == "keep_baseline"
    assert decision(base, {"map50_95": 0.5, "recall": 0.57}) == "keep_baseline"
    assert decision(base, {"map50_95": 0.42, "recall": 0.6}) == "review_candidate"
