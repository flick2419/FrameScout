"""Source adapters. Preserve every file frame, but bound latency for live inputs."""

import time
from contextlib import closing
from pathlib import Path
from threading import Condition, Event, Thread

import cv2

from .nano import FPS, nano_frame
from .nano_sim import SimulatedNano, scenario_for


def source_kind(source):
    if source == "nano-sim" or source.startswith("nano-sim:"):
        scenario_for(source)
        return "nano_sim"
    if source.startswith("nano:"):
        if not source[5:].strip():
            raise ValueError("Specify a serial port after nano:")
        return "nano"
    if source.isdecimal():
        return "webcam"
    if source.lower().startswith(("rtsp://", "http://", "https://")):
        return "network"
    if Path(source).is_file():
        return (
            "photo"
            if Path(source).suffix.lower()
            in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
            else "video"
        )
    raise ValueError("Choose an existing file, camera number, stream URL or nano:PORT")


class CaptureError(RuntimeError):
    """Video decoding or live capture failed."""


def frames(source):
    kind = source_kind(source)
    if kind == "nano_sim":
        with closing(SimulatedNano(source)) as port:
            while True:
                yield nano_frame(port), FPS, False
    if kind == "nano":
        from serial import Serial

        with Serial(source[5:], 115200, timeout=4, write_timeout=2) as port:
            time.sleep(1.5)
            port.reset_input_buffer()
            while True:
                yield nano_frame(port), FPS, False
    if kind == "photo":
        frame = cv2.imread(source)
        if frame is None:
            raise ValueError("Unable to decode image")
        yield frame, 0, True
        return
    if kind == "network":
        cap = cv2.VideoCapture(
            source,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                4000,
            ],
        )
    else:
        cap = cv2.VideoCapture(int(source) if kind == "webcam" else source)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        seen = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                if not seen or kind != "video":
                    raise CaptureError("No camera or video frame. Check the source.")
                expected = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                if expected > seen + 1:
                    raise CaptureError(f"Video ended early after {seen} frames")
                return
            seen += 1
            yield frame, fps if 0 < fps <= 240 else 25, False
    finally:
        cap.release()


class Latest:
    """One producer owns the device. A slow consumer only sees the newest frame."""

    def __init__(self, stream):
        self.stream = stream
        self.lock = Condition()
        self.closed = Event()
        self.pending = None
        self.pending_at = self.captured_at = 0.0
        self.error = None
        self.done = False
        self.dropped = 0
        self.thread = Thread(target=self._read, daemon=True)

    def _read(self):
        try:
            with closing(self.stream):
                for packet in self.stream:
                    with self.lock:
                        if self.closed.is_set():
                            break
                        if self.pending is not None:
                            self.dropped += 1
                        self.pending = packet
                        self.pending_at = time.monotonic()
                        self.lock.notify()
        except Exception as exc:  # noqa: BLE001 - propagate capture errors to consumer
            self.error = exc
        finally:
            with self.lock:
                self.done = True
                self.lock.notify()

    def packets(self, stop):
        self.thread.start()
        try:
            while not stop.is_set():
                with self.lock:
                    if self.pending is None:
                        if self.done:
                            if self.error:
                                raise self.error
                            return
                        self.lock.wait(timeout=0.1)
                        continue
                    packet, self.pending = self.pending, None
                    self.captured_at = self.pending_at
                yield packet
        finally:
            self.closed.set()
            self.thread.join(timeout=0.3)
