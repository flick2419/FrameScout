"""Inject storage faults in private test folders, without filling a real disk."""

import errno
import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from framescout.recording import Recorder


def no_space(*args):
    raise OSError(errno.ENOSPC, "No space left on device")


def partial_summary(path, *args, **kwargs):
    assert path.name == "summary.tmp"
    path.write_bytes(b'{"schema":')
    no_space()


def test_no_space_starting_does_not_leak_log(tmp_path, monkeypatch):
    session = Recorder({}, tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_text", partial_summary)
        with pytest.raises(OSError) as failure, session:
            pytest.fail("Recording should never have started")
    assert failure.value.errno == errno.ENOSPC
    assert session.log.closed
    assert not (session.folder / "summary.json").exists()
    assert not (session.folder / "summary.tmp").exists()
    with Recorder({}, tmp_path) as retry:
        assert retry.folder != session.folder


def test_no_space_finalizing_keeps_existing_summary(tmp_path, monkeypatch):
    with pytest.raises(OSError) as failure, Recorder({}, tmp_path) as session:
        path = session.folder / "summary.json"
        initial = path.read_bytes()
        monkeypatch.setattr(Path, "write_text", partial_summary)
    assert failure.value.errno == errno.ENOSPC
    assert session.log.closed
    assert path.read_bytes() == initial
    assert not (session.folder / "summary.tmp").exists()
    assert json.loads(initial)["status"] == "running"


def test_no_space_mid_run_preserves_completed_records(tmp_path, monkeypatch):
    writer = Mock()
    monkeypatch.setattr("framescout.recording.cv2.VideoWriter", lambda *args: writer)
    image = np.zeros((12, 12, 3), dtype=np.uint8)
    row = {"frame": 1, "objects": [], "processing_ms": 1.0}
    with pytest.raises(OSError) as failure, Recorder({}, tmp_path) as session:
        session.append(image, 5, row)
        monkeypatch.setattr(session.log, "write", no_space)
        session.append(image, 5, {**row, "frame": 2})
    assert failure.value.errno == errno.ENOSPC
    writer.release.assert_called_once()
    assert session.log.closed
    summary = json.loads((session.folder / "summary.json").read_text())
    assert summary["status"] == "failed" and summary["frames"] == 1
    assert json.loads((session.folder / "detections.jsonl").read_text()) == row


def test_encoder_failure_closes_log_and_marks_failure(tmp_path):
    with pytest.raises(OSError) as failure, Recorder({}, tmp_path) as session:
        session.writer = Mock()
        session.writer.release.side_effect = no_space
        session.cancelled = True
    assert failure.value.errno == errno.ENOSPC
    assert session.log.closed
    summary = json.loads((session.folder / "summary.json").read_text())
    assert summary["status"] == "failed"
