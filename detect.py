"""FrameScout command line and backwards-compatible detection generator."""

import argparse
import json
import sys
from contextlib import closing

import cv2

from framescout.capture import frames, nano_frame, source_kind
from framescout.engine import run

__all__ = ["detect", "frames", "nano_frame"]


def detect(*args, **kwargs):
    with closing(run(*args, **kwargs)) as stream:
        for packet in stream:
            yield (
                packet.view,
                packet.record["counts"],
                round(packet.record["processing_ms"]),
                packet.folder,
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "source", help="File, camera index, stream URL, nano-sim or nano:PORT"
    )
    p.add_argument("--model", default="yolo26n.pt")
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--size", type=int, default=640)
    p.add_argument("--device")
    p.add_argument("--people", action="store_true")
    p.add_argument("--save", action="store_true")
    p.add_argument("--track", action="store_true")
    p.add_argument(
        "--line",
        choices=["vertical", "horizontal"],
        help="Count directional crossings using ByteTrack",
    )
    p.add_argument(
        "--position",
        type=float,
        default=0.5,
        help="Line position as a fraction of width or height",
    )
    p.add_argument("--headless", action="store_true")
    p.add_argument("--limit", type=int)
    args = vars(p.parse_args())
    headless, limit = args.pop("headless"), args.pop("limit")
    if limit is not None and limit < 1:
        p.error("--limit must be positive")
    try:
        photo = source_kind(args["source"]) == "photo"
        with closing(run(**args)) as stream:
            for packet in stream:
                row = packet.record
                print(
                    json.dumps({k: v for k, v in row.items() if k != "objects"}),
                    flush=True,
                )
                if packet.folder and row["frame"] == 1:
                    print("Saving to", packet.folder, file=sys.stderr)
                if not headless:
                    cv2.imshow("FrameScout", packet.view)
                    if cv2.waitKey(0 if photo else 1) & 255 in (27, ord("q")):
                        break
                if limit and row["frame"] >= limit:
                    break
    except (ValueError, RuntimeError, OSError) as exc:
        p.exit(1, f"FrameScout: {exc}\n")
    except KeyboardInterrupt:
        pass
    finally:
        if not headless:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
