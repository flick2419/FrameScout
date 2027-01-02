"""Opt-in media, event log and atomic session summary."""

import json
import time
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

import cv2


class Recorder:
    def __init__(self, config, root=Path("outputs")):
        self.folder = root / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.config = config
        self.writer = None
        self.shape = None
        self.count = 0
        self.cancelled = False
        self.last = {}
        self.peak = 0
        self.elapsed_ms = 0

    def __enter__(self):
        # Concurrent workers can see the same wall-clock tick. Claim a fresh
        # timestamp atomically without sharing or truncating an existing run.
        original = self.folder
        for offset in range(100):
            try:
                self.folder.mkdir(parents=True)
                break
            except FileExistsError:
                stamp = datetime.strptime(original.name, "%Y%m%d-%H%M%S-%f")
                self.folder = original.with_name(
                    (stamp + timedelta(microseconds=offset + 1)).strftime(
                        "%Y%m%d-%H%M%S-%f"
                    )
                )
        else:
            raise FileExistsError("Could not reserve a recording folder")

        self.log = (self.folder / "detections.jsonl").open(
            "x", encoding="utf-8", buffering=1
        )
        # __exit__ is not called if opening the recording fails.
        try:
            self.started = time.monotonic()
            self.summary("running")
        except BaseException:
            self.log.close()
            raise
        return self

    def summary(self, status):
        document = {
            "schema": 1,
            "status": status,
            "settings": self.config,
            "frames": self.count,
            "peak_objects": self.peak,
            "mean_processing_ms": round(self.elapsed_ms / self.count, 2)
            if self.count
            else None,
            "elapsed_seconds": round(time.monotonic() - self.started, 3),
            "crossings": self.last.get("crossings", {}),
            "dropped": self.last.get("dropped", 0),
        }
        tmp = self.folder / "summary.tmp"
        try:
            tmp.write_text(json.dumps(document, indent=2), encoding="utf8")
            tmp.replace(self.folder / "summary.json")
        except OSError:
            # Keep the previous atomic summary and the recoverable JSONL prefix.
            with suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise

    def append(self, view, fps, record):
        if not fps:
            if not cv2.imwrite(str(self.folder / "image.jpg"), view):
                raise OSError("Cannot write image")
        else:
            if self.writer is None:
                self.shape = view.shape
                self.writer = cv2.VideoWriter(
                    str(self.folder / "video.mp4"),
                    cv2.VideoWriter_fourcc(*"mp4v"),
                    fps,
                    view.shape[1::-1],
                )
                if not self.writer.isOpened():
                    raise OSError("MP4 encoder unavailable")
            if view.shape != self.shape:
                raise ValueError("Frame size changed during recording")
            self.writer.write(view)
        self.log.write(json.dumps(record, allow_nan=False) + "\n")
        self.count += 1
        self.elapsed_ms += record["processing_ms"]
        self.peak = max(self.peak, len(record["objects"]))
        self.last = record

    def __exit__(self, kind, *_):
        try:
            with self.log:
                if self.writer is not None:
                    self.writer.release()
        except Exception:
            self.summary("failed")
            raise
        status = (
            "stopped"
            if self.cancelled or kind in (GeneratorExit, KeyboardInterrupt)
            else "completed"
        )
        if kind is not None and kind not in (GeneratorExit, KeyboardInterrupt):
            status = "failed"
        self.summary(status)
