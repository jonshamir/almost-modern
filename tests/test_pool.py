import os
import shutil
from pathlib import Path

import pytest

from tools.space import generate
from tools.space.axes import Location, params_at
from tools.space.generate import cache_key, chars_at
from tools.space.pool import Result, run_parallel, warm


def _double(x, plus=0):
    return 2 * x + plus


def _fail_on_two(x):
    if x == 2:
        raise ValueError("two is right out")
    return x


class _Unpicklable(Exception):
    def __init__(self, a, b):  # pickles, but cannot be unpickled
        super().__init__(f"{a} {b}")


def _raise_unpicklable():
    raise _Unpicklable("no", "way")


def _log_call(x, path, forced=None):
    with open(path, "a") as f:
        f.write(f"{x}\n")
    return x


def test_results_keep_job_order():
    jobs = [(_double, (i,), {"plus": 1}) for i in range(20)]
    results = run_parallel(jobs, workers=4, quiet=True)
    assert results == [Result(2 * i + 1) for i in range(20)]
    assert all(r.ok for r in results)


def test_a_failing_job_does_not_stop_the_others():
    jobs = [(_fail_on_two, (i,), {}) for i in range(5)]
    jobs.insert(1, (_raise_unpicklable, (), {}))
    results = run_parallel(jobs, workers=2, quiet=True)
    assert [r.value for r in results] == [0, None, 1, None, 3, 4]
    assert results[1].error == "_Unpicklable: no way"
    assert results[3].error == "ValueError: two is right out"
    assert [r.ok for r in results] == [True, False, True, False, True, True]


def test_duplicate_jobs_run_once(tmp_path):
    log = tmp_path / "calls"
    a = (_log_call, (1, log), {"forced": {"p": 0, "q": 1}})
    same = (_log_call, (1, log), {"forced": {"q": 1, "p": 0}})
    other = (_log_call, (1, log), {"forced": {"p": 1}})
    results = run_parallel([a, same, other, a], workers=4, quiet=True)
    assert results == [Result(1)] * 4
    assert log.read_text().splitlines() == ["1", "1"]


def test_warm_maps_locations_to_results():
    assert warm(_double, [3, 4, 3], workers=2, quiet=True) == {
        3: Result(None),
        4: Result(None),
    }
    kept = warm(_double, [3], workers=1, quiet=True, keep=True, plus=1)
    assert kept == {3: Result(7)}
    assert warm(_double, [], quiet=True) == {}


def test_progress_is_one_line(capsys):
    run_parallel([(_fail_on_two, (i,), {}) for i in range(3)], workers=1)
    err = capsys.readouterr().err
    assert err.endswith("3/3 done, 1 failed\n")
    assert err.count("\n") == 1
    run_parallel([(_double, (1,), {})], quiet=True)
    assert capsys.readouterr().err == ""


def test_default_workers_leave_two_cores(monkeypatch):
    from tools.space import pool

    monkeypatch.setattr(os, "cpu_count", lambda: 14)
    assert pool.default_workers() == 12
    monkeypatch.setattr(os, "cpu_count", lambda: 1)
    assert pool.default_workers() == 1


@pytest.mark.tex
def test_warm_fills_the_cache(monkeypatch):
    # The workers are separate processes, so they use the real CACHE whatever
    # is patched here: drop these three entries to make them run TeX.
    locs = [
        Location(413, 101, 7.7, 0),
        Location(587, 109, 11.3, -3),
        Location(731, 93, 15.1, -7),
    ]
    keys = [cache_key(params_at(loc), "overlay", {}) for loc in locs]
    for key in keys:
        shutil.rmtree(generate.CACHE / key, ignore_errors=True)
    results = warm(chars_at, locs, quiet=True)
    assert results == {loc: Result(None) for loc in locs}
    assert all((generate.CACHE / key / "chars.pkl").exists() for key in keys)

    def run(*args, **kwargs):
        raise AssertionError("TeX was rerun")

    monkeypatch.setattr(generate, "run_mp", run)
    for loc in locs:
        assert chars_at(loc)
