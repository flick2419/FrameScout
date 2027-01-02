"""Single-session worker for photos, videos and live cameras. Private pipes are owned by the desktop host."""

import hashlib
import json
import math
import os
import re
import sys
import time
from contextlib import closing
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit

VERSION = 2 if os.environ.get("FRAMESCOUT_PROTOCOL") == "2" else 1
MAX_COMMAND = 4096
MODELS = ("yolo26n", "yolo26s")
MAX_PHOTO = 32 * 1024 * 1024


class WorkerError(Exception):
    pass


def read_command(pipe):
    raw = pipe.readline(MAX_COMMAND + 1)
    if not raw.endswith(b"\n") or len(raw) > MAX_COMMAND:
        raise WorkerError("bad_request")
    try:
        command = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise WorkerError("bad_request") from exc
    if not isinstance(command, dict):
        raise WorkerError("bad_request")
    if type(command.get("v")) is not int or command["v"] != VERSION:
        raise WorkerError("protocol_version")
    for field in ("session_id", "request_id"):
        if not re.fullmatch(
            r"[a-zA-Z0-9_-]{1,64}", str(command.get(field, ""))
        ) or not isinstance(command[field], str):
            raise WorkerError("bad_request")
    return command


def validate(cmd):
    expected = {
        "v",
        "session_id",
        "request_id",
        "command",
        "model_id",
        "confidence",
        "people",
        "source_id",
    }
    if cmd.get("v") == 2:
        expected.update(("device", "mode", "position", "size", "save"))
        if (
            cmd.get("device") not in ("cpu", "auto", "cuda")
            or cmd.get("mode") not in ("detect", "track", "vertical", "horizontal")
            or type(cmd.get("position")) not in (float, int)
            or not 0.05 <= cmd["position"] <= 0.95
            or type(cmd.get("size")) is not int
            or cmd["size"] not in (320, 480, 640, 960, 1280)
            or type(cmd.get("save")) is not bool
        ):
            raise WorkerError("bad_request")
    if (
        set(cmd) != expected
        or cmd["command"] != "start"
        or cmd["source_id"] != "selected"
    ):
        raise WorkerError("bad_request")
    if cmd["model_id"] not in MODELS or not isinstance(cmd["people"], bool):
        raise WorkerError("bad_request")
    value = cmd["confidence"]
    if (
        type(value) not in (int, float)
        or not 0.05 <= value <= 0.95
        or not math.isfinite(value)
    ):
        raise WorkerError("bad_request")


def watch_stop(pipe, session, stop):
    try:
        command = read_command(pipe)
        if command.get("command") == "stop" and command["session_id"] == session:
            stop.set()
    except (WorkerError, OSError):
        stop.set()


def check_photo(source):
    if not source.is_file() or source.suffix.lower() not in {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
    }:
        raise WorkerError("unreadable_photo")
    if source.stat().st_size > MAX_PHOTO:
        raise WorkerError("unreadable_photo")
    from PIL import Image

    try:
        with Image.open(source) as im:
            if im.width * im.height > 40000000 or getattr(im, "is_animated", False):
                raise WorkerError("unreadable_photo")
            im.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise WorkerError("unreadable_photo") from exc
    with source.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != os.environ.get("FRAMESCOUT_DIGEST"):
        raise WorkerError("source_changed")


def source_for(cmd):
    if cmd["v"] == 1:
        source = os.environ.get("FRAMESCOUT_PHOTO", "")
        kind = "photo"
    else:
        source = os.environ.get("FRAMESCOUT_SOURCE", "")
        kind = os.environ.get("FRAMESCOUT_KIND")
    if kind == "photo":
        if cmd.get("mode", "detect") != "detect" or cmd.get("save"):
            raise WorkerError("bad_request")
        check_photo(Path(source))
    elif kind == "video":
        path = Path(source)
        if (
            not path.is_absolute()
            or not path.is_file()
            or path.suffix.lower()
            not in {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
        ):
            raise WorkerError("unreadable_video")
    elif kind == "nano_sim":
        from .nano_sim import scenario_for

        try:
            scenario_for(source)
        except ValueError as exc:
            raise WorkerError("bad_request") from exc
    elif kind == "webcam":
        if not re.fullmatch(r"[0-9]{1,2}", source):
            raise WorkerError("invalid_camera")
    elif kind == "network":
        try:
            url = urlsplit(source)
            if (
                url.scheme not in ("rtsp", "http", "https")
                or not url.hostname
                or url.username is not None
                or len(source) > 2048
                or any(c.isspace() for c in source)
            ):
                raise WorkerError("invalid_camera")
        except ValueError as exc:
            raise WorkerError("invalid_camera") from exc
    else:
        raise WorkerError("bad_request")
    return source, kind


def choose_device(requested, cuda):
    if requested != "cpu":
        if cuda.is_available():
            return "0"
        if requested == "cuda":
            raise WorkerError("cuda_unavailable")
    return "cpu"


def preview(image):
    import cv2

    h, w = image.shape[:2]
    scale = min(1, 1280 / max(w, h))
    if scale < 1:
        image = cv2.resize(
            image,
            (max(1, round(w * scale)), max(1, round(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok or data.nbytes > 4 * 1024 * 1024:
        raise WorkerError("preview_failed")
    return data.tobytes()


def infer(cmd, stop, send):
    model = Path(cmd["model_id"] + ".pt")
    if not model.is_file():
        raise WorkerError("missing_model")
    source, kind = source_for(cmd)
    import torch

    from .capture import CaptureError
    from .engine import run
    from .nano import NanoPacketError

    if stop.is_set():
        return
    device = choose_device(cmd.get("device", "cpu"), torch.cuda)
    mode = cmd.get("mode", "detect")
    send("ready")
    stream = run(
        source,
        model=str(model.resolve()),
        device=device,
        size=cmd.get("size", 640),
        conf=cmd["confidence"],
        people=cmd["people"],
        stop=stop,
        save=cmd.get("save", False),
        track=mode != "detect",
        line=mode if mode in ("vertical", "horizontal") else None,
        position=cmd.get("position", 0.5),
        feed=os.getenv("FRAMESCOUT_FEED")
        if kind in ("webcam", "network", "nano_sim")
        else None,
    )
    try:
        with closing(stream):
            for packet in stream:
                # Ultralytics configures CPU pools on first inference. Bound them
                # afterwards for live sessions so independent workers can coexist.
                if (
                    packet.record["frame"] == 1
                    and device == "cpu"
                    and kind in ("webcam", "network", "nano_sim")
                ):
                    threads = int(os.getenv("FRAMESCOUT_CPU_THREADS", "2"))
                    if threads > 0:
                        torch.set_num_threads(min(threads, torch.get_num_threads()))
                h, w = packet.view.shape[:2]
                frame = {
                    "width": w,
                    "height": h,
                    "objects": packet.record["objects"],
                    "processing_ms": packet.record["processing_ms"],
                }
                if cmd["v"] == 1:
                    send("frame", **frame)
                    continue
                jpeg = b"" if kind == "photo" else preview(packet.source_frame)
                age = (
                    None
                    if packet.captured_at is None
                    else round(1000 * (time.monotonic() - packet.captured_at), 1)
                )
                send(
                    "frame",
                    binary=jpeg,
                    preview_bytes=len(jpeg),
                    **frame,
                    frame=packet.record["frame"],
                    device=packet.device,
                    dropped=packet.record["dropped"],
                    age_ms=age,
                    crossings=packet.record["crossings"],
                    run_id=packet.folder.name if packet.folder else None,
                )
    except NanoPacketError as exc:
        raise WorkerError(exc.code) from exc
    except ConnectionError as exc:
        raise WorkerError(
            "nano_disconnect" if kind == "nano_sim" else "source_lost"
        ) from exc
    except CaptureError as exc:
        raise WorkerError(
            "unreadable_video" if kind == "video" else "source_lost"
        ) from exc
    except torch.cuda.OutOfMemoryError as exc:
        raise WorkerError("cuda_memory") from exc
    except OSError as exc:
        raise WorkerError(
            "output_failed" if cmd.get("save") else "inference_failed"
        ) from exc
    except (RuntimeError, ValueError) as exc:
        if device == "0" and "cuda" in str(exc).lower():
            raise WorkerError("cuda_unavailable") from exc
        if kind == "photo" and isinstance(exc, ValueError):
            raise WorkerError("unreadable_photo") from exc
        raise


def serve(pipe, output, predict=infer):
    session = ""
    seq = 0
    stop = Event()

    def send(event, binary=b"", **fields):
        nonlocal seq
        seq += 1
        record = {
            "v": VERSION,
            "session_id": session,
            "seq": seq,
            "event": event,
            **fields,
        }
        output.write(
            (json.dumps(record, allow_nan=False, separators=(",", ":")) + "\n").encode()
        )
        if binary:
            output.write(binary)
        output.flush()

    send(
        "hello",
        devices=["cpu", "cuda"] if VERSION == 2 else ["cpu"],
        models=list(MODELS),
    )
    status = "failed"
    try:
        cmd = read_command(pipe)
        session = cmd["session_id"]
        validate(cmd)
        Thread(target=watch_stop, args=(pipe, session, stop), daemon=True).start()
        predict(cmd, stop, send)
        status = "stopped" if stop.is_set() else "completed"
    except WorkerError as exc:
        send("error", code=str(exc))
    except Exception:  # noqa: BLE001 - keep paths and library details out of the protocol
        send("error", code="inference_failed")
    send("finished", status=status)


if __name__ == "__main__":
    # Duplicate before importing native libraries so even C stdout cannot corrupt JSON.
    with os.fdopen(os.dup(sys.stdout.fileno()), "wb") as output:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        with os.fdopen(os.dup(sys.stdin.fileno()), "rb", buffering=0) as pipe:
            serve(pipe, output)
