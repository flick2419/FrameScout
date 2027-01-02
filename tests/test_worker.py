import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from framescout.worker import WorkerError, read_command, validate

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "packages/contracts"
SAMPLE = ROOT / "apps/desktop/public/manhattan.jpg"
START = {
    "v": 1,
    "command": "start",
    "session_id": "s1",
    "request_id": "r1",
    "source_id": "selected",
    "confidence": 0.25,
    "people": False,
    "model_id": "yolo26n",
}


@contextmanager
def worker(source, cwd=ROOT, kind=None, feed=None):
    env = {
        **os.environ,
        "FRAMESCOUT_PHOTO": str(source),
        "FRAMESCOUT_DIGEST": hashlib.sha256(source.read_bytes()).hexdigest()
        if not kind
        else "",
        "PYTHONPATH": str(ROOT),
    }
    if feed:
        env["FRAMESCOUT_FEED"] = feed
    if kind:
        env.update(
            FRAMESCOUT_PROTOCOL="2", FRAMESCOUT_SOURCE=str(source), FRAMESCOUT_KIND=kind
        )
    with subprocess.Popen(
        [sys.executable, "-u", "-m", "framescout.worker"],
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            assert json.loads(child.stdout.readline())["event"] == "hello"
            yield child
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


def send(child, cmd):
    child.stdin.write(json.dumps(cmd).encode() + b"\n")
    child.stdin.flush()


def collect(child, start=2):
    rows = []
    while True:
        row = json.loads(child.stdout.readline())
        if row.get("preview_bytes"):
            row["jpeg"] = child.stdout.read(row["preview_bytes"])
        rows.append(row)
        if row["event"] == "finished":
            break
    child.stdin.close()
    assert child.wait(timeout=15) == 0
    assert child.stdout.read() == b""
    assert [r["seq"] for r in rows] == list(range(start, start + len(rows)))
    return rows


@pytest.mark.parametrize(
    "patch",
    [
        {"model_id": "../attack"},
        {"confidence": float("nan")},
        {"people": 1},
        {"save": True},
        {"confidence": True},
    ],
)
def test_bad_options(patch):
    with pytest.raises(WorkerError):
        validate({**START, **patch})


def test_invalid_input():
    import io

    for value in [b"junk\n", b"{}\n", b"[" * 4200 + b"\n", b"null\n"]:
        with pytest.raises(WorkerError):
            read_command(io.BytesIO(value))


def test_missing_model(tmp_path):
    with worker(SAMPLE, tmp_path) as child:
        send(child, START)
        rows = collect(child)
        assert rows[-2]["code"] == "missing_model"
        assert rows[-1]["status"] == "failed"
    assert not (tmp_path / "outputs").exists()


def test_invalid_json_reaps():
    with worker(SAMPLE) as child:
        child.stdin.write(b"not JSON\n")
        child.stdin.flush()
        assert collect(child)[0]["code"] == "bad_request"


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires local YOLO26n weights"
)
@pytest.mark.parametrize("source", [SAMPLE, FIXTURES / "empty.png"])
def test_cli_parity(source):
    expected = json.loads((FIXTURES / (source.stem + ".json")).read_text())
    assert hashlib.sha256(source.read_bytes()).hexdigest() == expected["sha256"]
    before = set((ROOT / "outputs").glob("*"))
    with worker(source) as child:
        send(child, START)
        ready, frame, end = collect(child)
        assert ready["event"] == "ready" and end["status"] == "completed"
        assert frame["session_id"] == "s1"
        from collections import Counter

        assert dict(Counter(o["label"] for o in frame["objects"])) == expected["counts"]
        for actual, reference in zip(
            frame["objects"], expected["objects"], strict=True
        ):
            assert actual["label"] == reference["label"]
            assert actual["xyxy"] == pytest.approx(reference["xyxy"], abs=1)
    assert before == set((ROOT / "outputs").glob("*"))


def test_unreadable_photo(tmp_path):
    photo = tmp_path / "broken.jpg"
    photo.write_bytes(b"not an image")
    # A stub checkpoint lets input validation run without importing Torch.
    (tmp_path / "yolo26n.pt").touch()
    with worker(photo, tmp_path) as child:
        send(child, START)
        rows = collect(child)
        assert rows[-2]["code"] == "unreadable_photo"
        assert rows[-1]["status"] == "failed"
    assert not (tmp_path / "outputs").exists()


STREAM = dict(
    START, v=2, mode="vertical", position=0.5, device="cpu", size=640, save=False
)


@pytest.mark.parametrize(
    "patch",
    [
        {"mode": "custom"},
        {"device": "1"},
        {"size": 640.0},
        {"save": 1},
        {"position": 0},
        {"position": float("nan")},
    ],
)
def test_bad_stream_options(patch):
    with pytest.raises(WorkerError):
        validate({**STREAM, **patch})


def test_device_policy():
    from types import SimpleNamespace

    from framescout.worker import choose_device

    unavailable = SimpleNamespace(is_available=lambda: False)
    available = SimpleNamespace(is_available=lambda: True)
    assert choose_device("auto", unavailable) == "cpu"
    assert choose_device("auto", available) == "0"
    assert choose_device("cpu", available) == "cpu"
    with pytest.raises(WorkerError, match="cuda_unavailable"):
        choose_device("cuda", unavailable)


@pytest.mark.parametrize(
    "source,kind",
    [
        ("-1", "webcam"),
        ("file:///test", "network"),
        ("rtsp://user:secret@server", "network"),
        ("1", "video"),
    ],
)
def test_bad_sources(source, kind, monkeypatch):
    from framescout.worker import source_for

    monkeypatch.setenv("FRAMESCOUT_KIND", kind)
    monkeypatch.setenv("FRAMESCOUT_SOURCE", source)
    with pytest.raises(WorkerError):
        source_for(STREAM)


def prepare_model(tmp_path):
    import shutil

    shutil.copyfile(ROOT / "yolo26n.pt", tmp_path / "yolo26n.pt")


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires local weights"
)
def test_ordered_clip_and_export(tmp_path):
    import cv2
    import numpy as np

    prepare_model(tmp_path)
    path = tmp_path / "test.avi"
    frame = cv2.resize(cv2.imread(str(SAMPLE)), (960, 640))
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (960, 640))
    assert writer.isOpened()
    for _ in range(6):
        writer.write(frame)
    writer.release()
    with worker(path, tmp_path, "video") as child:
        send(child, {**STREAM, "save": True})
        ready, *frames, end = collect(child)
    assert ready["event"] == "ready" and end["status"] == "completed"
    assert [f["frame"] for f in frames] == list(range(1, 7))
    ids = []
    for f in frames:
        assert f["device"] == "cpu" and f["dropped"] == 0 and f["age_ms"] is None
        assert (
            cv2.imdecode(np.frombuffer(f["jpeg"], dtype=np.uint8), 1).shape
            == frame.shape
        )
        ids.append({o["track_id"] for o in f["objects"] if o["track_id"] is not None})
    assert set.intersection(*ids)
    folder = tmp_path / "outputs" / frames[-1]["run_id"]
    assert json.loads((folder / "summary.json").read_text())["frames"] == 6
    assert len((folder / "detections.jsonl").read_text().splitlines()) == 6
    cap = cv2.VideoCapture(str(folder / "video.mp4"))
    count = 0
    while cap.read()[0]:
        count += 1
    cap.release()
    assert count == 6


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires local weights"
)
def test_loopback_camera_and_stop(tmp_path):
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    import cv2

    prepare_model(tmp_path)
    jpeg = cv2.imencode(".jpg", cv2.resize(cv2.imread(str(SAMPLE)), (480, 320)))[
        1
    ].tobytes()

    class Feed(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header(
                "Content-Type", "multipart/x-mixed-replace; boundary=frame"
            )
            self.end_headers()
            try:
                for _ in range(20 if self.path == "/disconnect" else 1000):
                    self.wfile.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(jpeg)).encode()
                        + b"\r\n\r\n"
                        + jpeg
                        + b"\r\n"
                    )
                    time.sleep(0.01)
            except ConnectionError:
                return

    with ThreadingHTTPServer(("127.0.0.1", 0), Feed) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with worker(
                f"http://127.0.0.1:{server.server_port}/stream", tmp_path, "network"
            ) as child:
                send(child, {**STREAM, "mode": "track", "save": True})
                assert json.loads(child.stdout.readline())["event"] == "ready"
                for i in (1, 2):
                    frame = json.loads(child.stdout.readline())
                    assert frame["frame"] == i and frame["age_ms"] >= 0
                    assert child.stdout.read(frame["preview_bytes"]).startswith(
                        b"\xff\xd8"
                    )
                send(
                    child,
                    {
                        "command": "stop",
                        "session_id": "s1",
                        "request_id": "stop",
                        "v": 2,
                    },
                )
                rows = collect(child, start=5)
                assert rows[-1]["status"] == "stopped"
                folder = tmp_path / "outputs" / frame["run_id"]
                summary = json.loads((folder / "summary.json").read_text())
                assert summary["status"] == "stopped" and summary["frames"] >= 2
                assert summary["dropped"] > 0
            before = set((tmp_path / "outputs").iterdir())
            with worker(
                f"http://127.0.0.1:{server.server_port}/disconnect", tmp_path, "network"
            ) as child:
                send(child, STREAM)
                ready, *packets, error, end = collect(child)
                assert ready["event"] == "ready" and packets
                assert error["code"] == "source_lost" and end["status"] == "failed"
                assert all(frame["run_id"] is None for frame in packets)
            assert before == set((tmp_path / "outputs").iterdir())
        finally:
            server.shutdown()
            thread.join(2)


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires local weights"
)
def test_invalid_clip_no_output(tmp_path):
    prepare_model(tmp_path)
    path = tmp_path / "broken.mp4"
    path.write_bytes(b"invalid video")
    with worker(path, tmp_path, "video") as child:
        send(child, STREAM)
        ready, error, end = collect(child)
        assert ready["event"] == "ready"
        assert error["code"] == "unreadable_video" and end["status"] == "failed"
    assert not (tmp_path / "outputs").exists()


@pytest.mark.skipif(
    os.getenv("FRAMESCOUT_INTEGRATION") != "1", reason="Requires local weights"
)
def test_nano_sim_sessions_are_isolated(tmp_path):
    """Two independent workers. One fails mid-recording while the other continues."""
    import cv2

    prepare_model(tmp_path)
    with (
        worker("nano-sim:street", tmp_path, "nano_sim", "A") as healthy,
        worker("nano-sim:partial", tmp_path, "nano_sim", "B") as broken,
    ):
        send(healthy, {**STREAM, "session_id": "good", "size": 320, "save": True})
        send(broken, {**STREAM, "session_id": "fault", "size": 320, "save": True})
        assert json.loads(healthy.stdout.readline())["event"] == "ready"
        first = json.loads(healthy.stdout.readline())
        assert first["frame"] == 1 and first["session_id"] == "good"
        assert healthy.stdout.read(first["preview_bytes"]).startswith(b"\xff\xd8")
        ready, *packets, error, end = collect(broken)
        assert ready["event"] == "ready" and error["code"] == "nano_partial"
        assert end["status"] == "failed" and end["session_id"] == "fault"
        assert [f["frame"] for f in packets] == list(range(1, 11))
        assert all((f["width"], f["height"]) == (160, 120) for f in packets)
        # Drain previously buffered frames and verify continued service.
        for number in range(2, 14):
            frame = json.loads(healthy.stdout.readline())
            assert frame["frame"] == number and frame["session_id"] == "good"
            assert frame["run_id"] == first["run_id"] and frame["dropped"] == 0
            assert healthy.stdout.read(frame["preview_bytes"]).endswith(b"\xff\xd9")
        send(
            healthy,
            {"command": "stop", "session_id": "good", "request_id": "stop", "v": 2},
        )
        assert collect(healthy, start=16)[-1]["status"] == "stopped"

    folder = tmp_path / "outputs" / packets[-1]["run_id"]
    other = tmp_path / "outputs" / first["run_id"]
    assert other != folder
    assert set((tmp_path / "outputs").iterdir()) == {folder, other}
    good = json.loads((other / "summary.json").read_text())
    assert good["status"] == "stopped" and good["frames"] >= 13
    assert good["settings"]["feed"] == "A"
    assert len((other / "detections.jsonl").read_text().splitlines()) == good["frames"]
    assert (other / "video.mp4").stat().st_size > 0
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["status"] == "failed" and summary["frames"] == 10
    assert summary["settings"]["source_type"] == "nano_sim"
    assert summary["settings"]["simulation"] == "partial"
    assert summary["settings"]["feed"] == "B"
    cap = cv2.VideoCapture(str(folder / "video.mp4"))
    try:
        assert cap.isOpened()
        assert sum(cap.read()[0] for _ in range(11)) == 10
    finally:
        cap.release()
