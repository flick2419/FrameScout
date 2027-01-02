"""Single-session detection engine shared by desktop and CLI."""

import time
from collections import Counter
from contextlib import closing, nullcontext
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import cv2
import numpy as np

from .analytics import Crossings
from .capture import Latest, frames, source_kind
from .nano_sim import scenario_for
from .recording import Recorder


@dataclass
class Packet:
    view: np.ndarray
    record: dict
    folder: Path | None
    source_frame: np.ndarray | None = None
    captured_at: float | None = None
    device: str | None = None


def objects_from(result):
    boxes = result.boxes
    if boxes is None:
        raise ValueError("Select an object detection checkpoint")
    objects = []
    for row in boxes.data.cpu().tolist():
        x, y, x2, y2, *track, score, cls = row
        objects.append(
            {
                "label": result.names[int(cls)],
                "confidence": round(score, 4),
                "xyxy": [round(v, 1) for v in (x, y, x2, y2)],
                "track_id": int(track[0]) if track else None,
            }
        )
    return objects


def draw_line(view, counter):
    height, width = view.shape[:2]
    if counter.axis == "vertical":
        x = round(counter.position * width)
        start, end = (x, 0), (x, height - 1)
        directions = ("left", "right")
    else:
        y = round(counter.position * height)
        start, end = (0, y), (width - 1, y)
        directions = ("up", "down")
    cv2.line(view, start, end, (135, 232, 84), 2, cv2.LINE_AA)
    title = "   ".join(f"{k.upper()} {counter.totals[k]}" for k in directions)
    scale = min(0.65, width / 380)
    (w, h), baseline = cv2.getTextSize(title, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    cv2.rectangle(view, (0, 0), (w + 16, h + baseline + 12), (29, 22, 14), -1)
    cv2.putText(
        view,
        title,
        (8, h + 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (135, 232, 84),
        1,
        cv2.LINE_AA,
    )


def run(
    source,
    model="yolo26n.pt",
    conf=0.25,
    size=640,
    people=False,
    device=None,
    save=False,
    track=False,
    line=None,
    position=0.5,
    stop=None,
    detector=None,
    feed=None,
):
    kind = source_kind(source)
    if not 0 < conf <= 1 or size < 32 or size % 32:
        raise ValueError(
            "Confidence must be in (0, 1] and size a positive multiple of 32."
        )
    if kind == "photo" and (line or track):
        raise ValueError("Tracking requires a video or live source.")
    counter = Crossings(line, position) if line else None
    track = bool(track or line)
    stop = stop or Event()
    if detector is None:
        from ultralytics import YOLO

        detector = YOLO(model)
    classes = None
    if people:
        classes = [i for i, name in detector.names.items() if name.lower() == "person"]
        if not classes:
            raise ValueError("This model has no person class")
    config = {
        "source_type": kind,
        "model": Path(model).name,
        "size": size,
        "confidence": conf,
        "people": people,
        "device": device or "auto",
        "track": track,
        "line": line,
        "position": position,
    }
    if feed in ("A", "B"):
        config["feed"] = feed
    if kind == "nano_sim":
        config["simulation"] = scenario_for(source)
    raw = frames(source)
    latest = Latest(raw) if kind in {"webcam", "network"} else None
    stream = latest.packets(stop) if latest else raw
    infer = detector.track if track else detector.predict
    options = {"persist": True, "tracker": "bytetrack.yaml"} if track else {}
    with closing(stream), Recorder(config) if save else nullcontext() as recorder:
        for number, (frame, fps, _still) in enumerate(stream, 1):
            if stop.is_set():
                break
            captured_at = latest.captured_at if latest else None
            if kind == "nano_sim":
                captured_at = time.monotonic()
            start = time.perf_counter()
            result = infer(
                frame,
                imgsz=size,
                conf=conf,
                device=device,
                classes=classes,
                verbose=False,
                **options,
            )[0]
            objects = objects_from(result)
            counts = Counter(o["label"] for o in objects)
            view = result.plot()
            events = []
            if counter:
                events = counter.update(number, objects, view.shape)
                draw_line(view, counter)
            record = {
                "frame": number,
                "counts": counts,
                "objects": objects,
                "events": events,
                "crossings": dict(counter.totals) if counter else {},
                "dropped": latest.dropped if latest else 0,
                "processing_ms": round(1000 * (time.perf_counter() - start), 2),
            }
            if recorder:
                if kind == "nano_sim":
                    cv2.rectangle(view, (0, 108), (64, 119), (20, 20, 20), -1)
                    cv2.putText(
                        view,
                        "SIMULATED",
                        (2, 117),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.32,
                        (135, 232, 84),
                        1,
                        cv2.LINE_AA,
                    )
                recorder.append(view, fps, record)
            yield Packet(
                view,
                record,
                recorder.folder if recorder else None,
                frame,
                captured_at,
                str(getattr(getattr(detector, "predictor", None), "device", device)),
            )
            if stop.is_set():
                break
        if stop.is_set() and recorder:
            recorder.cancelled = True
