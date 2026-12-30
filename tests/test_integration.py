"""Run explicitly with FRAMESCOUT_INTEGRATION=1, allowing a weight download."""

import json
import os

import cv2
import pytest

from framescout.engine import run


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires real YOLO weights"
)
def test_pretrained_photo_and_tracking(tmp_path, monkeypatch):
    from ultralytics import YOLO
    from ultralytics.utils import ASSETS

    # Resolve the weights once before moving recordings to a temporary directory.
    checkpoint = YOLO("yolo26n.pt")
    monkeypatch.chdir(tmp_path)
    photo = ASSETS / "bus.jpg"
    [image] = list(
        run(str(photo), detector=checkpoint, device="cpu", people=True, save=True)
    )
    assert image.record["counts"]["person"] >= 1
    assert set(image.record["counts"]) == {"person"}
    assert cv2.imread(str(image.folder / "image.jpg")) is not None

    path = tmp_path / "sample.avi"
    frame = cv2.resize(cv2.imread(str(photo)), (480, 640))
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (480, 640))
    try:
        assert out.isOpened()
        for _ in range(4):
            out.write(frame)
    finally:
        out.release()
    packets = list(
        run(
            str(path),
            detector=checkpoint,
            device="cpu",
            people=True,
            line="vertical",
            save=True,
        )
    )
    assert len(packets) == 4
    ids = [
        {o["track_id"] for o in p.record["objects"] if o["track_id"] is not None}
        for p in packets
    ]
    assert set.intersection(*ids)
    assert packets[-1].record["crossings"] == {}
    summary = json.loads((packets[-1].folder / "summary.json").read_text())
    assert summary["status"] == "completed" and summary["frames"] == 4
