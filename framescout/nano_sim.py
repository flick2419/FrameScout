"""In-memory, request-driven NanoCam simulator. Never opens a device."""

import time
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np

from .nano import FPS, HEIGHT, PAYLOAD_SIZE, WIDTH

FAULT_FRAME = 11
SCENARIOS = ("street", "colors", "timeout", "partial", "disconnect")
SAMPLE = Path(__file__).resolve().parents[1] / "apps/desktop/public/manhattan.jpg"


def scenario_for(source):
    if source == "nano-sim":
        return "street"
    prefix, _, scenario = source.partition(":")
    if prefix != "nano-sim" or scenario not in SCENARIOS:
        raise ValueError("Unknown Nano simulator scenario")
    return scenario


def rgb565(frame):
    """Pack OpenCV BGR pixels in the expected big-endian NanoCam wire order."""
    blue, green, red = cv2.split(frame.astype(np.uint16))
    pixels = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
    return pixels.astype(">u2").tobytes()


class SimulatedNano:
    """Answer one F request at a time. No background capture or queued frames."""

    def __init__(self, source):
        self.scenario = scenario_for(source)
        self.number = 0
        self.response = BytesIO()
        self.next_at = 0.0
        if self.scenario == "colors":
            colors = np.array(
                [[0, 0, 255], [0, 255, 0], [255, 0, 0], [255, 255, 255]],
                dtype=np.uint8,
            )
            self.scene = np.tile(colors.repeat(WIDTH // 4, axis=0), (HEIGHT, 1, 1))
        else:
            image = cv2.imread(str(SAMPLE))
            if image is None:
                raise FileNotFoundError("Missing simulator street sample")
            # Pan a 4:3 window across the approved street photo at constant speed.
            self.scene = cv2.resize(
                image[160:700, :], (284, HEIGHT), interpolation=cv2.INTER_AREA
            )

    def write(self, request):
        if request != b"F":
            raise ValueError("NanoCam expects an F request")
        if self.response.tell() != self.response.getbuffer().nbytes:
            raise RuntimeError("Previous response was not consumed")
        wait = self.next_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.next_at = time.monotonic() + 1 / FPS
        self.number += 1
        if self.number >= FAULT_FRAME:
            if self.scenario == "disconnect":
                raise ConnectionError("Simulated USB disconnect")
            if self.scenario == "timeout":
                # Emulate an expired read without blocking the UI for a serial timeout.
                self.response = BytesIO()
                return 1
        span = self.scene.shape[1] - WIDTH
        x = abs(span - (self.number - 1) * 2 % (2 * span)) if span else 0
        payload = rgb565(self.scene[:, x : x + WIDTH])
        if self.scenario == "partial" and self.number >= FAULT_FRAME:
            payload = payload[: PAYLOAD_SIZE // 2]
        self.response = BytesIO(b"RGB565\r\n" + payload)
        return 1

    def readline(self, limit):
        return self.response.readline(limit)

    def read(self, size):
        return self.response.read(size)

    def close(self):
        self.response.close()
