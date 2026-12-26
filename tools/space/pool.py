"""Run generation in parallel processes: each job is one call of a function.

    warm(chars_at, locations)              # fill build/cache, then
    chars = [chars_at(loc) for loc in locations]   # read it serially

`fn` must be a module-level function and its arguments picklable. Workers are
fresh interpreters (spawn, the macOS default): they import `fn`'s module again,
so module globals patched in the caller do not reach them, and a script that
calls this needs an `if __name__ == "__main__":` guard.

Sharing tools.space.generate's cache is safe, also for two processes on one
key: each run has its own directory (mkdtemp), which is TeX's working and
output directory, and its files are renamed into CACHE/<key>/ atomically, the
marker last. Two runs of one key do the work twice, so equal jobs are run
once here. A process killed mid-run leaves its <key>.tmp-* directory behind.

A job that raises does not stop the others. A worker process that dies
(crash, out of memory) does: every job not yet finished then reports
BrokenProcessPool.
"""

from __future__ import annotations

import os
import pickle
import sys
from collections.abc import Callable, Hashable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

Job = tuple[Callable[..., Any], tuple, dict]


@dataclass(frozen=True)
class Result:
    value: Any = None
    error: str | None = None  # "ExceptionType: message"

    @property
    def ok(self) -> bool:
        return self.error is None


def default_workers() -> int:
    """All the cores but two."""
    return max(1, (os.cpu_count() or 1) - 2)


def _failure(e: Exception) -> Result:
    return Result(error=f"{type(e).__name__}: {e}")


def _call(fn: Callable, args: tuple, kwargs: dict, keep: bool) -> Result:
    """In the worker. The exception is turned into text here because some
    cannot be unpickled, which would break the pool."""
    try:
        value = fn(*args, **kwargs)
    except Exception as e:
        return _failure(e)
    return Result(value if keep else None)


def _freeze(x: Any) -> Hashable:
    """A hashable stand-in for `x`, equal for equal dicts, lists and sets."""
    if isinstance(x, dict):
        return dict, frozenset((k, _freeze(v)) for k, v in x.items())
    if isinstance(x, (list, tuple)):
        return type(x), tuple(map(_freeze, x))
    if isinstance(x, (set, frozenset)):
        return frozenset(map(_freeze, x))
    try:
        hash(x)
    except TypeError:
        return type(x), pickle.dumps(x)
    return x


def run_parallel(
    jobs: Sequence[Job],
    workers: int | None = None,
    quiet: bool = False,
    keep: bool = True,
) -> list[Result]:
    """Call fn(*args, **kwargs) for each (fn, args, kwargs), in `workers`
    processes (default: all cores but two); results in job order. Equal jobs
    are called once and share a result. With keep=False the values are dropped
    in the worker, for calls made only to fill a cache."""
    if workers is None:
        workers = default_workers()
    keys = [(fn, _freeze(args), _freeze(kwargs)) for fn, args, kwargs in jobs]
    unique = dict(zip(keys, jobs))
    if not unique:
        return []
    done: dict[Hashable, Result] = {}
    failed = 0
    with ProcessPoolExecutor(min(workers, len(unique))) as pool:
        futures = {
            pool.submit(_call, fn, args, kwargs, keep): key
            for key, (fn, args, kwargs) in unique.items()
        }
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception as e:  # not picklable, or the worker died
                result = _failure(e)
            done[futures[future]] = result
            failed += not result.ok
            if not quiet:
                note = f", {failed} failed" if failed else ""
                line = f"\rpool: {len(done)}/{len(unique)} done{note}"
                print(line, end="", file=sys.stderr, flush=True)
    if not quiet:
        print(file=sys.stderr)
    return [done[key] for key in keys]


def warm(
    fn: Callable,
    locations: Iterable[Hashable],
    workers: int | None = None,
    quiet: bool = False,
    keep: bool = False,
    **kwargs: Any,
) -> dict[Any, Result]:
    """fn(loc, **kwargs) for each location in parallel, as {loc: Result}. The
    values are None unless keep=True: call `fn` again to read them from its
    cache."""
    locations = list(locations)
    jobs = [(fn, (loc,), kwargs) for loc in locations]
    return dict(zip(locations, run_parallel(jobs, workers, quiet, keep)))
