"""Profile one or two independent Nano simulator workers. No cameras or saving."""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from framescout.stability_report import stats

ROOT = Path(__file__).resolve().parent


def resources(processes):
    # The Windows virtual environment launcher can spawn a second interpreter.
    rss = cpu = 0
    for item in processes:
        rss += item.memory_info().rss
        times = item.cpu_times()
        cpu += times.user + times.system
    return rss, cpu


def profile(slot, args):
    import psutil

    def send(command, **fields):
        message = dict(
            v=2, command=command, request_id=command, session_id=session, **fields
        )
        child.stdin.write(json.dumps(message).encode() + b"\n")
        child.stdin.flush()

    session = f"feed-{slot}"
    config = dict(
        source_id="selected",
        model_id="yolo26n",
        size=args.size,
        confidence=0.25,
        mode="track",
        people=False,
        position=0.5,
        device=args.device,
        save=False,
    )
    env = dict(
        os.environ,
        FRAMESCOUT_PROTOCOL="2",
        FRAMESCOUT_CPU_THREADS=str(args.threads),
        FRAMESCOUT_KIND="nano_sim",
        FRAMESCOUT_SOURCE="nano-sim:street",
    )
    started = time.monotonic()
    with subprocess.Popen(
        [sys.executable, "-u", "-m", "framescout.worker"],
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as child:
        try:
            process = psutil.Process(child.pid)
            send("start", **config)
            samples = []
            peak = 0
            while True:
                row = json.loads(child.stdout.readline(262145))
                if row["event"] == "error":
                    raise RuntimeError(row["code"])
                if row["event"] == "finished":
                    if row["status"] != "stopped" or len(samples) < args.frames:
                        raise RuntimeError("Incomplete run")
                    break
                if row["event"] != "frame":
                    continue
                if row["session_id"] != session or row["frame"] != len(samples) + 1:
                    raise RuntimeError("Unexpected frame sequence")
                size = row["preview_bytes"]
                if not 0 < size <= 4194304 or len(child.stdout.read(size)) != size:
                    raise RuntimeError("Invalid preview")
                arrived = time.monotonic()
                if not samples:
                    processes = [process, *process.children(recursive=True)]
                rss, cpu = resources(processes)
                peak = max(peak, rss)
                samples.append((arrived, row, cpu))
                if len(samples) == args.frames:
                    send("stop")
            child.stdin.close()
            if child.wait(timeout=15) != 0:
                raise RuntimeError("Worker failed to close")
        finally:
            if child.poll() is None:
                child.kill()
    warm = samples[args.warmup : args.frames]
    span = warm[-1][0] - warm[0][0]
    return dict(
        session=session,
        device=warm[-1][1]["device"],
        first_preview_s=round(samples[0][0] - started, 2),
        fps=round((len(warm) - 1) / span, 2),
        processing_ms=stats([s[1]["processing_ms"] for s in warm]),
        age_ms=stats([s[1]["age_ms"] for s in warm]),
        dropped=warm[-1][1]["dropped"],
        sampled_peak_rss_mib=round(peak / 2**20),
        mean_cpu_cores=round((warm[-1][2] - warm[0][2]) / span, 2),
        start=warm[0][0],
        end=warm[-1][0],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feeds", type=int, choices=[1, 2], default=1)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument(
        "--size", type=int, choices=[320, 480, 640, 960, 1280], default=320
    )
    parser.add_argument(
        "--threads",
        type=int,
        choices=[0, 1, 2, 3, 4, 8],
        default=2,
        help="CPU threads per worker after warmup. Zero keeps runtime defaults.",
    )
    parser.add_argument("--frames", type=int, default=50)
    parser.add_argument("--warmup", type=int, default=5)
    args = parser.parse_args()
    if args.warmup < 0 or args.frames - args.warmup < 2:
        parser.error("At least two measured frames are required after warmup.")
    if not (ROOT / "yolo26n.pt").is_file():
        parser.error("Place the YOLO26n checkpoint in the project root.")
    with ThreadPoolExecutor(max_workers=args.feeds) as pool:
        workers = list(pool.map(lambda i: profile(i, args), range(args.feeds)))
    overlap = min(w.pop("end") for w in workers) - max(w.pop("start") for w in workers)
    print(
        json.dumps(
            dict(**vars(args), overlap_s=round(max(0, overlap), 2), workers=workers),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
