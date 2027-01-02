import json
from contextlib import closing
from threading import Event
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from framescout.analytics import Crossings
from framescout.capture import Latest, frames
from framescout.engine import run


def sample(point, tid=7):
    return {
        "label": "person",
        "track_id": tid,
        "xyxy": [point - 2, 0, point + 2, point],
    }


@pytest.mark.parametrize(
    "axis,forward,reverse",
    [("vertical", "right", "left"), ("horizontal", "down", "up")],
)
def test_direction_and_jitter(axis, forward, reverse):
    line = Crossings(axis)
    events = []
    for n, x in enumerate([20, 22, 51, 49, 65, 35, 72, 75, 80, 80, 40, 38], 1):
        events.extend(line.update(n, [sample(x), sample(x, None)], (100, 100)))
    assert [e["direction"] for e in events] == [forward, reverse]
    assert line.totals == {forward: 1, reverse: 1}


def test_stale_or_intermittent_id_does_not_count():
    line = Crossings()
    for n, x in [(1, 20), (2, 20), (3, 80), (5, 80), (44, 80), (45, 80)]:
        assert not line.update(n, [sample(x)], (100, 100))
    line.update(77, [], (100, 100))
    assert not line.tracks


def test_latest_discards_backlog_and_forwards_failure():
    def input_stream():
        yield from range(4)
        raise RuntimeError("offline")

    reader = Latest(input_stream())
    # Start consumption only after the producer has filled the single slot.
    original = reader.thread.start

    def start_and_wait():
        original()
        reader.thread.join(timeout=2)

    reader.thread.start = start_and_wait
    stream = reader.packets(Event())
    assert next(stream) == 3
    assert reader.dropped == 3
    with pytest.raises(RuntimeError, match="offline"):
        next(stream)


def test_live_read_cancelled():
    released = Event()

    def stream():
        try:
            yield 1
            released.wait(timeout=2)
        finally:
            released.set()

    stop = Event()
    packets = Latest(stream()).packets(stop)
    assert next(packets) == 1
    stop.set()
    released.set()
    assert list(packets) == []


class FakeData:
    def __init__(self, rows):
        self.rows = rows

    def cpu(self):
        return self

    def tolist(self):
        return self.rows


class Detector:
    def __init__(self):
        self.names = {0: "person"}
        self.values = iter([10, 20, 70, 80])

    def predict(self, frame, **kwargs):
        return self.result(frame, [[1, 2, 3, 4, 0.8, 0]])

    def track(self, frame, **kwargs):
        assert kwargs["persist"] and kwargs["tracker"] == "bytetrack.yaml"
        assert kwargs["classes"] == [0]
        x = next(self.values)
        return self.result(frame, [[x, 2, x + 5, 4, 77, 0.95, 0]])

    def result(self, frame, rows):
        return [
            SimpleNamespace(
                names=self.names,
                plot=frame.copy,
                boxes=SimpleNamespace(data=FakeData(rows)),
            )
        ]


@pytest.fixture
def video(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "private-name.avi"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (100, 100))
    assert out.isOpened()
    for _ in range(4):
        out.write(np.zeros((100, 100, 3), np.uint8))
    out.release()
    return str(path)


def test_tracked_recording(video):
    packets = list(
        run(video, save=True, detector=Detector(), people=True, line="vertical")
    )
    folder = packets[-1].folder
    summary = (folder / "summary.json").read_text()
    assert "private-name" not in summary
    assert json.loads(summary)["status"] == "completed"
    assert json.loads(summary)["crossings"] == {"right": 1}
    rows = [
        json.loads(line)
        for line in (folder / "detections.jsonl").read_text().splitlines()
    ]
    assert len(rows) == 4 and rows[-1]["events"][0]["track_id"] == 77
    assert len(list(frames(str(folder / "video.mp4")))) == 4


def test_close_finalizes(video):
    with closing(run(video, save=True, detector=Detector())) as stream:
        folder = next(stream).folder
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["status"] == "stopped" and summary["frames"] == 1


def test_failure_finalizes(video):
    model = Detector()

    def fail(*args, **kwargs):
        raise RuntimeError("prediction failure")

    stream = run(video, save=True, detector=model)
    folder = next(stream).folder
    # Inject a failed render into the next inference.
    model.result = fail
    with pytest.raises(RuntimeError, match="prediction"):
        next(stream)
    assert json.loads((folder / "summary.json").read_text())["status"] == "failed"


def test_no_outputs_by_default(video, tmp_path):
    assert len(list(run(video, detector=Detector()))) == 4
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize(
    "options",
    [{"conf": -1}, {"size": 33}, {"line": "bad"}, {"position": 1, "line": "vertical"}],
)
def test_invalid_settings(video, options):
    with pytest.raises(ValueError):
        next(run(video, detector=Detector(), **options))


def test_parallel_recordings_claim_distinct_timestamp_folders(tmp_path):
    from framescout.recording import Recorder

    with Recorder({}, tmp_path) as first:
        concurrent = Recorder({}, tmp_path)
        concurrent.folder = first.folder
        with concurrent as second:
            assert first.folder != second.folder
            assert first.log.name != second.log.name
            assert len(second.folder.name) == 22
            second.cancelled = True
    assert (
        json.loads((first.folder / "summary.json").read_text())["status"] == "completed"
    )
    assert (
        json.loads((second.folder / "summary.json").read_text())["status"] == "stopped"
    )
