from io import BytesIO

import cv2
import numpy as np
import pytest

from detect import frames, nano_frame


class Port(BytesIO):
    def write(self, data):
        assert data == b"F"
        return 1


def test_color_order():
    data = bytes.fromhex("f800 07e0 001f") * 6400
    frame = nano_frame(Port(b"RGB565\r\n" + data))
    assert frame.shape == (120, 160, 3)
    assert frame[0, :3].tolist() == [[0, 0, 255], [0, 255, 0], [255, 0, 0]]


@pytest.mark.parametrize(
    "data,reason",
    [(b"ERR\n", "initialization"), (b"RGB565\nabc", "Incomplete"), (b"", "header")],
)
def test_bad_packet(data, reason):
    with pytest.raises(RuntimeError, match=reason):
        nano_frame(Port(data))


def test_image(tmp_path):
    file = tmp_path / "snap.png"
    frame = np.full((48, 48, 3), 50, dtype=np.uint8)
    assert cv2.imwrite(str(file), frame)
    [(image, fps, still)] = list(frames(str(file)))
    assert still and fps == 0 and np.array_equal(frame, image)


def test_webcam_release(monkeypatch):
    class Camera:
        released = False

        def get(self, key):
            return 0

        def read(self):
            return True, np.zeros((10, 10, 3), np.uint8)

        def release(self):
            self.released = True

    camera = Camera()
    monkeypatch.setattr(
        cv2, "VideoCapture", lambda index: camera if index == 0 else None
    )
    stream = frames("0")
    assert next(stream)[1:] == (25, False)
    stream.close()
    assert camera.released


def test_missing_source(tmp_path):
    with pytest.raises(ValueError):
        next(frames(str(tmp_path / "missing.mp4")))
