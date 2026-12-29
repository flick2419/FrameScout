"""Local object detection for files, webcams and a Nano camera bridge."""

import argparse
import json
import time
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np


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
    if source.startswith("nano:"):
        from serial import Serial

        with Serial(source[5:], 115200, timeout=4, write_timeout=2) as port:
            time.sleep(1.5)
            port.reset_input_buffer()
            while True:
                yield nano_frame(port), 5, False
    elif (
        source.isdecimal()
        or source.lower().startswith(("rtsp://", "http://", "https://"))
        or Path(source).is_file()
    ):
        if (
            Path(source).suffix.lower()
            in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
            and Path(source).is_file()
        ):
            frame = cv2.imread(source)
            if frame is None:
                raise ValueError("Unable to decode image")
            yield frame, 0, True
            return
        cap = cv2.VideoCapture(int(source) if source.isdecimal() else source)
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            seen = False
            while True:
                ok, frame = cap.read()
                if not ok:
                    if not seen or not Path(source).is_file():
                        raise RuntimeError(
                            "No camera or video frame. Check the source."
                        )
                    break
                seen = True
                yield frame, fps if 0 < fps <= 240 else 25, False
        finally:
            cap.release()
    else:
        raise ValueError(
            "Choose an existing file, camera number, stream URL or nano:PORT"
        )


def detect(
    source,
    model="yolo26n.pt",
    conf=0.25,
    size=640,
    people=False,
    device=None,
    save=False,
):
    from ultralytics import YOLO

    detector = YOLO(model)
    classes = None
    if people:
        classes = [i for i, name in detector.names.items() if name.lower() == "person"]
        if not classes:
            raise ValueError("This model has no person class")
    folder = Path("outputs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    writer = log = None
    with closing(frames(source)) as stream:
        try:
            for number, (frame, fps, still) in enumerate(stream, 1):
                start = time.perf_counter()
                result = detector.predict(
                    frame,
                    imgsz=size,
                    conf=conf,
                    device=device,
                    classes=classes,
                    verbose=False,
                )[0]
                objects = [
                    {
                        "label": result.names[int(cls)],
                        "confidence": round(score, 4),
                        "xyxy": [round(v, 1) for v in (x, y, x2, y2)],
                    }
                    for x, y, x2, y2, score, cls in result.boxes.data.cpu().tolist()
                ]
                counts = Counter(o["label"] for o in objects)
                view = result.plot()
                ms = round(1000 * (time.perf_counter() - start))
                if save:
                    if log is None:
                        folder.mkdir(parents=True)
                        log = (folder / "detections.jsonl").open("w", encoding="utf-8")
                    if still:
                        if not cv2.imwrite(str(folder / "image.jpg"), view):
                            raise OSError("Cannot write image")
                    else:
                        if writer is None:
                            writer = cv2.VideoWriter(
                                str(folder / "video.mp4"),
                                cv2.VideoWriter_fourcc(*"mp4v"),
                                fps,
                                view.shape[1::-1],
                            )
                            if not writer.isOpened():
                                raise OSError("MP4 encoder unavailable")
                        writer.write(view)
                    print(
                        json.dumps(
                            {"frame": number, "counts": counts, "objects": objects}
                        ),
                        file=log,
                    )
                yield view, counts, ms, folder if save else None
        finally:
            if writer is not None:
                writer.release()
            if log is not None:
                log.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "source", help="Image/video path, camera index, stream URL or nano:COM15"
    )
    p.add_argument("--model", default="yolo26n.pt")
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--device")
    p.add_argument("--people", action="store_true")
    p.add_argument("--save", action="store_true")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--limit", type=int)
    args = vars(p.parse_args())
    headless, limit = args.pop("headless"), args.pop("limit")
    try:
        with closing(detect(**args)) as results:
            for n, (view, counts, ms, folder) in enumerate(results, 1):
                print(n, dict(counts), f"{ms} ms")
                if folder and n == 1:
                    print("Saving to", folder)
                if not headless:
                    cv2.imshow("FrameScout", view)
                    if cv2.waitKey(1) & 255 in (27, ord("q")):
                        return
                if limit and n >= limit:
                    break
            if not headless and n == 1:
                cv2.waitKey(0)
    finally:
        if not headless:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
