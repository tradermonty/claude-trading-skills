"""The bootstrap must not hold every resample path in memory, and must keep its draws."""

import random
import tracemalloc

import auditor_stats as st


def reference_paths(n, length, resamples, seed):
    """The original eager algorithm, kept here as the byte-identity reference."""
    rng = random.Random(seed)
    draw = rng.random
    out = []
    for _ in range(resamples):
        idx = int(draw() * n)
        path = [idx]
        for _step in range(n - 1):
            if length == 1 or draw() < 1.0 / length:
                idx = int(draw() * n)
            else:
                idx = (idx + 1) % n
            path.append(idx)
        out.append(tuple(path))
    return tuple(out)


def test_paths_are_identical_to_the_reference_for_every_length():
    for length in (1, 2, 7, 14, 400):
        assert st.index_paths(120, length, 25, 20261066) == reference_paths(
            120, length, 25, 20261066
        )


def test_intervals_are_unchanged_for_the_same_seed():
    rs = [0.001 * ((i * 7) % 11 - 5) for i in range(150)]
    rc = [0.0008 * ((i * 5) % 13 - 6) for i in range(150)]
    a = st.paired_interval(rs, rc, "annualized_return", "higher_is_better", 252, 0.95, 500, 7)
    b = st.paired_interval(rs, rc, "annualized_return", "higher_is_better", 252, 0.95, 500, 7)
    assert a == b
    # Recompute one length from the reference paths to pin the whole pipeline.
    length = a["lengths"][0]["block_length"]
    gs = [1.0 + r for r in rs]
    gc = [1.0 + r for r in rc]
    values = []
    for idx in reference_paths(150, length, 500, 7):
        ms = st.series_metric([gs[i] for i in idx], [rs[i] for i in idx], "annualized_return", 252)
        mc = st.series_metric([gc[i] for i in idx], [rc[i] for i in idx], "annualized_return", 252)
        values.append(ms - mc)
    values.sort()
    assert (
        a["lengths"][0]["lower"] == round(st.percentile(values, 0.025), 10)
        or abs(a["lengths"][0]["lower"] - st.percentile(values, 0.025)) < 1e-9
    )


def test_peak_memory_is_bounded_for_a_large_bootstrap():
    n, resamples = 1500, 600  # the eager cache would hold n * resamples = 900k indices per length
    rs = [0.0004 * ((i * 7) % 11 - 5) for i in range(n)]
    rc = [0.0003 * ((i * 5) % 13 - 6) for i in range(n)]
    tracemalloc.start()
    try:
        st.bootstrap_improvements(rs, rc, "total_return", "higher_is_better", 252, 10, resamples, 3)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024 * 1024, peak
