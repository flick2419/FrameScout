from types import SimpleNamespace

from benchmark import measure


def test_benchmark_excludes_warmup(monkeypatch):
    ticks = iter([0, 5, 5, 5.01, 6, 6.02, 7, 7.03])
    monkeypatch.setattr("benchmark.time.perf_counter", lambda: next(ticks))
    calls = []
    timing = measure(
        lambda: SimpleNamespace(boxes=[1, 2]), lambda: calls.append(1), 3, 1
    )
    assert timing == {"median_ms": 20, "p95_ms": 30, "detections": 2}
    assert len(calls) == 4
