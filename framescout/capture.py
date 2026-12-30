"""Source adapters. Preserve every file frame, but bound latency for live inputs."""

import time
from contextlib import closing
from pathlib import Path
from threading import Condition, Event, Thread

import cv2
import numpy as np


def source_kind(source):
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


def nano_frame(port):
    port.write(b"F")
    header = port.readline().strip()
    if header == b"ERR":
        raise RuntimeError(
            "Camera initialization failed. Check wiring and restart the board."
        )
    if header != b"RGB565":
        raise RuntimeError("No NanoCam header. Check firmware and serial port.")
    data = port.read(160 * 120 * 2)
    if len(data) != 38400:
        raise RuntimeError("Incomplete camera frame. Reconnect the board.")
    pixels = np.frombuffer(data, dtype=">u2").reshape(120, 160)
    bgr = np.stack((pixels & 31, (pixels >> 5) & 63, pixels >> 11), axis=-1)
    return (bgr * 255 // [31, 63, 31]).astype(np.uint8)


def frames(source):
    kind = source_kind(source)
    if kind == "nano":
        from serial import Serial

        with Serial(source[5:], 115200, timeout=4, write_timeout=2) as port:
            time.sleep(1.5)
            port.reset_input_buffer()
            while True:
                yield nano_frame(port), 5, False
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
                    raise RuntimeError("No camera or video frame. Check the source.")
                expected = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                if expected > seen + 1:
                    raise RuntimeError(f"Video ended early after {seen} frames")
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
                yield packet
        finally:
            self.closed.set()
            self.thread.join(timeout=0.3)
