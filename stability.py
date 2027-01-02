"""Exercise the two-slot Rust supervisor using only local simulator workers."""

import argparse
import hashlib
import json
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from framescout.stability_report import report

ROOT = Path(__file__).resolve().parent


def build():
    command = [
        "cargo",
        "test",
        "--locked",
        "--no-run",
        "-j",
        "4",
        "--message-format=json-render-diagnostics",
    ]
    out = subprocess.run(
        command, cwd=ROOT / "apps/desktop/src-tauri", stdout=subprocess.PIPE, check=True
    )
    for line in out.stdout.splitlines():
        msg = json.loads(line)
        if (
            msg.get("executable")
            and msg["target"]["name"] == "framescout"
            and msg["profile"]["test"]
        ):
            return msg["executable"]
    raise RuntimeError("Rust test executable not found")


def sample(host, known):
    import psutil

    children = host.children(recursive=True)
    rss = private = handles = 0
    for proc in children:
        known.add(proc)
        try:
            with proc.oneshot():
                info = proc.memory_info()
                rss += info.rss
                if os.name == "nt":
                    private += info.private
                handles += proc.num_handles() if os.name == "nt" else proc.num_fds()
        except psutil.NoSuchProcess:
            continue
    host_info = host.memory_info()
    point = {
        "rss_mib": round(rss / 2**20, 2),
        "handles": handles,
        "children": len(children),
        "host_mib": round(host_info.rss / 2**20, 2),
        "host_handles": host.num_handles() if os.name == "nt" else host.num_fds(),
    }
    if os.name == "nt":
        point["private_mib"] = round(private / 2**20, 2)
        point["host_private_mib"] = round(host_info.private / 2**20, 2)
    return point


def run(exe, kind, count, directory):
    import psutil

    env = dict(
        os.environ,
        FRAMESCOUT_CPU_THREADS="2",
        FRAMESCOUT_TRIAL_SECONDS=str(count),
        FRAMESCOUT_TRIAL_CYCLES=str(count),
    )
    stem = directory / kind
    known = set()
    start = time.monotonic()
    limit = count + 180 if kind == "endurance" else count * 140 + 30
    command = [
        exe,
        "--ignored",
        "--exact",
        "stability::" + kind,
        "--nocapture",
        "--test-threads=1",
    ]
    print(f"Starting {kind} ({count})", flush=True)
    with (
        stem.with_suffix(".log").open("xb") as log,
        stem.with_suffix(".jsonl").open("x", encoding="utf-8") as metrics,
        subprocess.Popen(
            command, env=env, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT
        ) as proc,
    ):
        host = psutil.Process(proc.pid)
        try:
            while proc.poll() is None:
                elapsed = time.monotonic() - start
                if elapsed > limit:
                    raise TimeoutError("Trial exceeded shutdown allowance")
                try:
                    point = sample(host, known)
                except psutil.NoSuchProcess:
                    break
                print(
                    json.dumps({"seconds": round(elapsed, 2), **point}),
                    file=metrics,
                    flush=True,
                )
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        alive = [p for p in known if p.is_running()]
        if alive:
            _, alive = psutil.wait_procs(alive, timeout=5)
        result = {
            "kind": kind,
            "requested": count,
            "elapsed_s": round(time.monotonic() - start, 2),
            "observed_processes": len(known),
            "orphans": len(alive),
            "exit": proc.returncode,
        }
        stem.with_suffix(".json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(json.dumps(result), flush=True)
        if alive or proc.returncode or not known:
            raise RuntimeError(
                f"{kind} failed. See {stem.name}.log and process metrics."
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seconds",
        type=int,
        default=1800,
        help="Dual-feed duration after warmup, zero skips",
    )
    parser.add_argument(
        "--cycles", type=int, default=10, help="Cold starts and stops, zero skips"
    )
    parser.add_argument(
        "--report",
        type=Path,
        metavar="FOLDER",
        help="Summarize completed logs without running any workers",
    )
    args = parser.parse_args()
    if args.report is not None:
        try:
            print(json.dumps(report(args.report), indent=2, allow_nan=False))
        except (OSError, ValueError, TypeError, IndexError, KeyError) as exc:
            parser.error(f"Cannot verify trial: {exc}")
        return
    if min(args.seconds, args.cycles) < 0 or not (args.seconds or args.cycles):
        parser.error("Set at least one positive trial length, with no negative values.")
    checkpoint = ROOT / "yolo26n.pt"
    if not checkpoint.is_file():
        parser.error("A local YOLO26n checkpoint is required.")
    exe = build()
    folder = (
        ROOT / "local" / "stability" / datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    )
    folder.mkdir(parents=True)
    print(folder.relative_to(ROOT), flush=True)
    stages = {"endurance": args.seconds, "restarts": args.cycles}
    with checkpoint.open("rb") as weights:
        digest = hashlib.file_digest(weights, "sha256").hexdigest()
    plan = {"stages": stages, "yolo26n_sha256": digest}
    (folder / "trial.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    for kind, count in stages.items():
        if count:
            run(exe, kind, count, folder)
    print(json.dumps(report(folder), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
