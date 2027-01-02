"""Synthetic logs verify reporting in CI without weights, devices or Rust."""

import json

import pytest

from framescout.stability_report import report

DUAL = """running 1 test
test stability::endurance ... FS frame feed-0-0 2500 1 110 115 0
FS frame feed-1-0 3000 1 120 122 0
FS frame feed-0-0 3700 7 70 70.1 0
FS frame feed-1-0 3800 5 60 60.1 0
FS ready 7 5
FS frame feed-0-0 3900 8 30 32 0
FS frame feed-1-0 4000 6 40 42 0
FS frame feed-0-0 4300 10 50 52 0
FS elapsed 1000 10 6
FS stopped feed-0-0 600
FS frame feed-1-0 5400 13 200 202 0
FS frame feed-1-0 6000 16 120 122 0
FS stopped feed-1-0 700
ok
"""

CYCLES = """FS frame feed-0-1 3200 1 400 403 0
FS frame feed-0-1 4200 6 50 51 0
FS stopped feed-0-1 600
FS frame feed-1-2 2800 1 300 301 0
FS frame feed-1-2 3800 6 51 52 0
FS stopped feed-1-2 400
"""


def trial(folder, kind="endurance", log=DUAL, **updates):
    result = dict(
        kind=kind, requested=1, elapsed_s=7, observed_processes=4, orphans=0, exit=0
    )
    result.update(updates)
    (folder / f"{kind}.json").write_text(json.dumps(result))
    (folder / f"{kind}.log").write_text(log)
    sample = dict(
        seconds=1, children=4, rss_mib=100, handles=110, host_mib=6, host_handles=70
    )
    (folder / f"{kind}.jsonl").write_text(json.dumps(sample) + "\n")
    return report(folder)[kind]


def test_overlap_excludes_warmup_and_shutdown(tmp_path):
    result = trial(tmp_path)
    a, b = result["feeds"].values()
    assert a["fps"] == 3 and a["previews"] == 2
    assert a["first_preview_ms"] == 2500 and a["max_gap_ms"] == 400
    assert a["skipped_previews"] == 1 and a["source_drops"] == 0
    assert a["processing_ms"] == {"p50": 40, "p95": 50}
    assert b["processed"] == 1 and b["age_ms"]["p95"] == 42
    assert b["stop_ms"] == 700 and result["extra_frames"] == 10
    assert result["resources"]["peak"]["rss_mib"] == 100


def test_restart_first_frames_and_stop_latency(tmp_path):
    result = trial(tmp_path, "restarts", CYCLES, requested=2, elapsed_s=10)
    assert result["first_preview_ms"] == {"p50": 3000, "p95": 3200}
    assert result["first_processing_ms"] == {"p50": 350, "p95": 400}
    assert result["stop_ms"] == {"p50": 500, "p95": 600}


@pytest.mark.parametrize(
    "bad",
    [
        DUAL.replace("elapsed 1000", "elapsed 999"),
        DUAL.replace("4300 10", "4300 8"),
        DUAL.replace("4000 6 40", "4000 6 NaN"),
        DUAL.replace("ready 7", "ready 6"),
        DUAL.replace("FS stopped feed-0-0 600", ""),
        DUAL.split("FS frame feed-1-0 5400")[0] + "FS stopped feed-1-0 500",
    ],
)
def test_corrupted_trial(tmp_path, bad):
    with pytest.raises(ValueError):
        trial(tmp_path, log=bad)


@pytest.mark.parametrize(
    "bad", [{"orphans": 1}, {"exit": 1}, {"observed_processes": 0}]
)
def test_failed_process_check(tmp_path, bad):
    with pytest.raises(ValueError):
        trial(tmp_path, **bad)


def test_partial_restart_evidence(tmp_path):
    with pytest.raises(ValueError, match="Missing stop"):
        trial(tmp_path, "restarts", CYCLES, requested=3)


def test_manifest_rejects_missing_second_stage(tmp_path):
    trial(tmp_path)
    plan = {"stages": {"endurance": 1, "restarts": 2}, "yolo26n_sha256": "a" * 64}
    (tmp_path / "trial.json").write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="Missing restarts"):
        report(tmp_path)
    trial(tmp_path, "restarts", CYCLES, requested=2, elapsed_s=10)
    assert report(tmp_path)["yolo26n_sha256"] == "a" * 64


def test_windows_private_memory_and_separate_steady_windows(tmp_path):
    from framescout.stability_report import resources

    sample = dict(
        children=4,
        rss_mib=180,
        handles=110,
        host_mib=7,
        host_handles=70,
        host_private_mib=2,
    )
    rows = [
        dict(sample, seconds=t, private_mib=n)
        for t, n in [(1, 10), (60, 101), (119, 103), (120, 120), (190, 210)]
    ]
    path = tmp_path / "metrics.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)))
    result = resources(path, 240)
    assert result["peak"]["private_mib"] == 210
    assert result["median_60_120s"]["private_mib"] == 102
    assert result["median_120_180s"]["private_mib"] == 120
