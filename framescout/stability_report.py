"""Read the supervisor's opt-in trial logs without loading the AI runtime."""

import json
import math
from dataclasses import dataclass
from itertools import pairwise
from statistics import median


def stats(values):
    return {
        "p50": round(median(values), 2),
        "p95": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2),
    }


@dataclass(frozen=True)
class Preview:
    arrival_ms: int
    frame: int
    processing_ms: float
    age_ms: float
    dropped: int


def events(path):
    with path.open(encoding="utf-8") as log:
        for line in log:
            # The test runner prefixes the first line with the test name.
            _, marker, payload = line.partition("FS ")
            if marker:
                event, *args = payload.split()
                yield event, args


def parse_log(path, sessions, seconds):
    frames = {key: [] for key in sessions}
    stops = {}
    start = end = None
    elapsed = None

    for event, args in events(path):
        if event in ("ready", "elapsed") and seconds:
            if event == "ready" and start is None:
                start = [len(rows) for rows in frames.values()]
                if any(not rows or rows[-1].frame < 5 for rows in frames.values()):
                    raise ValueError("Incomplete warmup")
            elif event == "elapsed" and start is not None and end is None:
                elapsed = int(args.pop(0))
                if elapsed < seconds * 1000:
                    raise ValueError("Short overlap")
                end = [len(rows) for rows in frames.values()]
            else:
                raise ValueError("Unexpected trial boundary")
            if list(map(int, args)) != [rows[-1].frame for rows in frames.values()]:
                raise ValueError("Frame counters disagree with trial boundary")
            continue

        key, *fields = args
        if (
            key not in frames
            or key in stops
            or (not seconds and key != sessions[len(stops)])
        ):
            raise ValueError("Stale or unknown session")
        rows = frames[key]
        if event == "stopped":
            (duration,) = fields
            if not rows or int(duration) < 0 or (not seconds and rows[-1].frame < 6):
                raise ValueError("Incomplete session")
            if seconds and (end is None or key != sessions[len(stops)]):
                raise ValueError("Unexpected stop order")
            stops[key] = int(duration)
        elif event == "frame":
            if end is not None and not stops:
                raise ValueError("Expected first stop before survivor check")
            at, number, latency, age, drops = fields
            item = Preview(int(at), int(number), float(latency), float(age), int(drops))
            if (
                item.frame < 1
                or item.arrival_ms < 0
                or item.dropped < 0
                or not all(
                    math.isfinite(x) and x >= 0
                    for x in (item.processing_ms, item.age_ms)
                )
            ):
                raise ValueError("Invalid measurement")
            if rows and (
                item.frame <= rows[-1].frame
                or item.arrival_ms < rows[-1].arrival_ms
                or item.dropped < rows[-1].dropped
            ):
                raise ValueError("Regressing preview counter")
            rows.append(item)
        else:
            raise ValueError("Unexpected test record")
    if len(stops) != len(sessions):
        raise ValueError("Missing stop")
    if not seconds:
        first = [rows[0] for rows in frames.values()]
        return {
            "cycles": len(first),
            "first_preview_ms": stats([p.arrival_ms for p in first]),
            "first_processing_ms": stats([p.processing_ms for p in first]),
            "stop_ms": stats(list(stops.values())),
            "max_stop_ms": max(stops.values()),
        }

    feeds = {}
    for key, lo, hi in zip(sessions, start, end, strict=True):
        rows = frames[key]
        warm = rows[lo:hi]
        if not warm:
            raise ValueError("No preview during overlap")
        baseline = rows[lo - 1]
        count = warm[-1].frame - baseline.frame
        feeds[key] = {
            "processed": count,
            "fps": round(count * 1000 / elapsed, 3),
            "previews": len(warm),
            "skipped_previews": count - len(warm),
            "source_drops": warm[-1].dropped - baseline.dropped,
            "processing_ms": stats([p.processing_ms for p in warm]),
            "age_ms": stats([p.age_ms for p in warm]),
            "max_gap_ms": max(
                b.arrival_ms - a.arrival_ms for a, b in pairwise(rows[lo - 1 : hi])
            ),
            "first_preview_ms": rows[0].arrival_ms,
            "stop_ms": stops[key],
        }
    survivor = frames[sessions[1]]
    extra = survivor[-1].frame - survivor[end[1] - 1].frame
    if extra < 3:
        raise ValueError("Second feed did not advance after first stop")
    return {"overlap_s": elapsed / 1000, "feeds": feeds, "extra_frames": extra}


def resources(path, seconds):
    points = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
    ]
    if not points or not any(p["children"] for p in points):
        raise ValueError("No worker samples")
    fields = ("rss_mib", "handles", "host_mib", "host_handles")
    if "private_mib" in points[0]:
        fields += ("private_mib", "host_private_mib")
    if any(
        not math.isfinite(p[k]) or p[k] < 0
        for p in points
        for k in (*fields, "seconds", "children")
    ):
        raise ValueError("Invalid process sample")
    if any(b["seconds"] <= a["seconds"] for a, b in pairwise(points)):
        raise ValueError("Out-of-order process samples")
    result = {
        "samples": len(points),
        "peak": {k: max(p[k] for p in points) for k in fields},
    }
    # Use fixed windows from process launch, away from startup and shutdown.
    if seconds >= 240:
        for start in (60, seconds - 120):
            window = [p for p in points if start <= p["seconds"] < start + 60]
            if not window:
                raise ValueError("Missing steady-state samples")
            result[f"median_{start}_{start + 60}s"] = {
                k: round(median(p[k] for p in window), 2) for k in fields
            }
    return result


def report(folder):
    summary = {}
    manifest = folder / "trial.json"
    plan = (
        json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else None
    )
    for kind in ("endurance", "restarts"):
        stem = folder / kind
        if not any(
            stem.with_suffix(ext).exists() for ext in (".json", ".log", ".jsonl")
        ):
            if plan is not None and plan["stages"][kind]:
                raise ValueError(f"Missing {kind} trial")
            continue
        result = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
        count = result["requested"]
        if (
            result["kind"] != kind
            or result["exit"] != 0
            or result["orphans"] != 0
            or result["observed_processes"] < 1
            or type(count) is not int
            or count <= 0
            or not math.isfinite(result["elapsed_s"])
            or result["elapsed_s"] <= 0
            or (plan is not None and count != plan["stages"][kind])
        ):
            raise ValueError(f"Unsuccessful {kind} trial")
        seconds = count if kind == "endurance" else 0
        sessions = (
            ["feed-0-0", "feed-1-0"]
            if seconds
            else [f"feed-{(i - 1) % 2}-{i}" for i in range(1, count + 1)]
        )
        summary[kind] = {
            "elapsed_s": result["elapsed_s"],
            "observed_processes": result["observed_processes"],
            "orphans": result["orphans"],
            **parse_log(stem.with_suffix(".log"), sessions, seconds),
            "resources": resources(stem.with_suffix(".jsonl"), seconds),
        }
    if not summary:
        raise ValueError("No trial files found")
    if plan is not None:
        summary["yolo26n_sha256"] = plan["yolo26n_sha256"]
    return summary
