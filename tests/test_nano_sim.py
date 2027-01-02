"""Protocol tests that never enumerate devices or open a serial port."""

from contextlib import closing
from io import BytesIO

import numpy as np
import pytest

from framescout.capture import frames, source_kind
from framescout.nano import NanoPacketError, nano_frame
from framescout.nano_sim import SimulatedNano, rgb565
from framescout.worker import WorkerError, source_for


def test_request_and_wire_format():
    with closing(SimulatedNano("nano-sim:colors")) as device:
        with pytest.raises(ValueError):
            device.write(b"bad")
        assert device.write(b"F") == 1
        with pytest.raises(RuntimeError, match="not consumed"):
            device.write(b"F")
        assert device.readline(32) == b"RGB565\r\n"
        raw = device.read(38401)
        assert len(raw) == 38400
        assert raw[:320] == b"".join(
            bytes.fromhex(value) * 40 for value in ("f800", "07e0", "001f", "ffff")
        )
    assert device.response.closed


def test_color_bars_use_the_shared_decoder():
    with closing(frames("nano-sim:colors")) as stream:
        frame, fps, still = next(stream)
    assert fps == 5 and not still
    assert frame.shape == (120, 160, 3)
    assert frame[0, ::40].tolist() == [
        [0, 0, 255],
        [0, 255, 0],
        [255, 0, 0],
        [255, 255, 255],
    ]


def test_roundtrip_all_rgb565_values():
    pixels = np.arange(65536, dtype=">u2").reshape(256, 256)
    # Quantized upper bits are preserved when encoding BGR.
    bgr = np.stack(
        ((pixels & 31) << 3, ((pixels >> 5) & 63) << 2, (pixels >> 11) << 3), axis=-1
    )
    assert rgb565(bgr.astype(np.uint8)) == pixels.tobytes()


def test_no_serial_access_and_panning(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "serial", None)
    with closing(frames("nano-sim")) as stream:
        a = next(stream)[0]
        b = next(stream)[0]
        assert np.array_equal(a[:, :-2], b[:, 2:])
        assert not np.array_equal(a, b)
    assert source_kind("nano:COM15") == "nano"


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("partial", "nano_partial"),
        ("timeout", "nano_timeout"),
        ("disconnect", "nano_disconnect"),
    ],
)
def test_fault_and_clean_restart(monkeypatch, scenario, code):
    monkeypatch.setattr("framescout.nano_sim.time.sleep", lambda _: None)
    with closing(frames("nano-sim:" + scenario)) as stream:
        first = next(stream)[0]
        for _ in range(9):
            next(stream)
        if scenario == "disconnect":
            with pytest.raises(ConnectionError):
                next(stream)
        else:
            with pytest.raises(NanoPacketError) as error:
                next(stream)
            assert error.value.code == code
    with closing(frames("nano-sim:street")) as retry:
        assert np.array_equal(first, next(retry)[0])


@pytest.mark.parametrize(
    "bad",
    [
        "nano:COM15",
        "nano-sim:COM1",
        "nano-sim:",
        "0",
        "http://camera",
        "street",
        "nano-sim:street:other",
    ],
)
def test_worker_simulator_cannot_select_other_inputs(monkeypatch, bad):
    monkeypatch.setenv("FRAMESCOUT_SOURCE", bad)
    monkeypatch.setenv("FRAMESCOUT_KIND", "nano_sim")
    with pytest.raises(WorkerError, match="bad_request"):
        source_for({"v": 2})


def test_failed_request_does_not_read_payload():
    class Unavailable(BytesIO):
        def write(self, _):
            return 0

    port = Unavailable(b"RGB565\n")
    with pytest.raises(NanoPacketError, match="send"):
        nano_frame(port)
    assert port.tell() == 0
