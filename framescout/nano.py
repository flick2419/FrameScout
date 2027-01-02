"""Shared NanoCam request and RGB565 decoder for serial and simulated devices."""

import numpy as np

WIDTH, HEIGHT, FPS = 160, 120, 5
PAYLOAD_SIZE = WIDTH * HEIGHT * 2


class NanoPacketError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def nano_frame(port):
    if port.write(b"F") != 1:
        raise NanoPacketError("nano_write", "Failed to send NanoCam request.")
    header = port.readline(32).rstrip(b"\r\n")
    if not header:
        raise NanoPacketError("nano_timeout", "Timed out waiting for NanoCam header.")
    if header == b"ERR":
        raise NanoPacketError(
            "nano_init",
            "Camera initialization failed. Check wiring and restart the board.",
        )
    if header != b"RGB565":
        raise NanoPacketError(
            "nano_header", "No NanoCam header. Check firmware and serial port."
        )
    data = port.read(PAYLOAD_SIZE)
    if len(data) != PAYLOAD_SIZE:
        raise NanoPacketError(
            "nano_partial", "Incomplete camera frame. Reconnect the board."
        )
    pixels = np.frombuffer(data, dtype=">u2").reshape(HEIGHT, WIDTH)
    bgr = np.stack((pixels & 31, (pixels >> 5) & 63, pixels >> 11), axis=-1)
    return (bgr * 255 // [31, 63, 31]).astype(np.uint8)
