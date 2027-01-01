"""Master placement: the masters chosen by measurement.

    place()                                  # search, from DEFAULT and the corners
    place(start=read_masters(MASTERS), search=False)   # the committed set, measured

Test points (test_points): the 21 anchors, the 16 corners and 32 edge
midpoints of AXES, and a Sobol sample of the box (seeded). A point passes
when tools.space.measure.measure_point finds no failure there: at an anchor
every check exact, elsewhere every glyph within INTERP_UNITS of direct
generation.

The loop (spec §3):

1. Start from DEFAULT and the 16 corners: plan (font_plan), build, and
   measure every test point, one point per job in the pool.
2. While a point fails, add a master at the worst failing point, the
   anchors first (the worst anchor, then the worst other point).
3. Prune: try removing each master but DEFAULT, the last added first, and
   keep the removal if every point that passed still passes.

The budget (`budget_per_glyph`, WOFF2 bytes per glyph). While an anchor
fails, masters are added for the anchors whatever the size (anchors win
over the budget). Once every anchor passes, a font over the budget is
pruned, and if it is still over, the search stops there with the other
points failing (`over_budget`, spec: "stop with a report").

A failing point at a master's own location cannot be fixed by masters: the
search stops with PlacementError naming it (spec: such failures go to Jon).

Every time the master set changes the plans are made again, and each plan
field that changed, per glyph, is logged (spec §1c: drift is visible).

Speed. Prune trials are built with the current plans (a plan made across
more masters is valid for fewer: the paint is common and every decision
holds in a subset), so a trial replans and rebuilds nothing (outline
cache); the removals accumulate, and the pruned set is planned afresh and
measured once (if that loses a point, the pass is repeated with fresh plans
per trial). So the plans, and their drift, are made per accepted set, not
per trial. A master set that repeats stops the search. Plans are kept on disk by
the digests of each glyph's Chars (cached_font_plan), outlines by Char and
plan (masters.master_outlines), and comparisons and the logged paint by
location (measure.PointCache).

    python -m tools.space.place                    # search; writes MASTERS and the notes
    python -m tools.space.place --from-committed   # MASTERS, built and measured
    python -m tools.space.place --from-committed --strict   # CI: every point passes
    python -m tools.space.place --build-only       # MASTERS, built only (byte-identity checks)
    python -m tools.space.place --build-only --record   # ... and its sha256 recorded in MASTERS
    python -m tools.space.place --notes            # the committed notes, from --from-committed's run
    python -m tools.space.place --dry-run --max-points 8   # timing only

The search writes MASTERS (with the TTF's sha256), DATA_NOTE and EVIDENCE;
wall-clock times go to build/place/timings.md only. --from-committed never
touches those: it writes its reports under build/place/committed/ and fails
(exit 1) only if an anchor fails, the TTF differs from the recorded one, or
another point fails although the placement was within budget (over budget,
the search stopped with points failing by design; it says so). --build-only
writes build/place/committed-font/ and prints the sha256 and whether they are
the ones in MASTERS; it exits 0 either way (CI's check_builds and --strict
judge them). With --record it writes them, and the toolchain, into MASTERS'
"font" and changes nothing else there. --notes writes DATA_NOTE and EVIDENCE
from the placement --from-committed saved (build/place/placement.pkl), saying
so in their first lines. --fixed writes what a search does, with no search.
--dry-run measures the starting set at --max-points points, three times
(cold, with the references cached, all cached), and writes
build/place/dry-run.md only.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import itertools
import json
import pickle
import platform
import shutil
import subprocess
import sys
import time
import warnings
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from scipy.stats import qmc

from tools.build.variable import ROOT, BuildReport, build_variable, installed_versions, location_text
from tools.geom.plan import GlyphPlan, PlanError
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space.generate import CACHE
from tools.space.masters import (
    Master,
    canonical,
    char_digest,
    engine_digest,
    glyph_chars,
    masters_at,
    plan_chars,
    write_atomic,
)
from tools.space.measure import INTERP_UNITS, MEASURE_CACHE, PointResult, measure_point, point_key
from tools.space.pool import run_parallel

TAGS = ("wght", "wdth", "opsz", "slnt")
BUDGET_PER_GLYPH = 2500  # bytes of WOFF2 per glyph, the four-axis roman
SEED, SAMPLES = 2026, 64
SAMPLE_DIGITS = 2  # Sobol coordinates rounded to this many decimals

MASTERS = ROOT / "sources" / "designspace" / "masters.json"
DATA_NOTE = ROOT / "notes" / "phase2-data.md"
EVIDENCE = ROOT / "notes" / "evidence" / "phase2" / "placement.md"
BUILD = ROOT / "build" / "place"
PLAN_CACHE = CACHE / "plans"
OUTLINE_CACHE = CACHE / "outlines"
QUANTIZE_CACHE = CACHE / "quantize"  # tools.build.convert's, by glyph_key
COMMAND = "python -m tools.space.place"
MAX_MASTERS = 120  # a search that needs more is stopped

Point = tuple[Location, "str | None"]


class PlacementError(RuntimeError):
    """A failure more masters can't fix."""


# --- test points -----------------------------------------------------------


def corners() -> list[Location]:
    """The 16 corners of AXES, wght slowest."""
    return [Location(*c) for c in itertools.product(*(AXES[t] for t in TAGS))]


def grid() -> list[Location]:
    """Every combination of each axis's minimum, default and maximum (slnt's
    default is its maximum, so it has two): the masters an OpenType variation
    model needs to span the space from the default. DEFAULT and the corners
    alone don't: a point at wdth max, slnt min and mid wght gets the wdth
    and slnt deltas only through the corners' tents (scalar 0.375 at wght
    550), so it is pulled back towards the default."""
    levels = [sorted({AXES[t][0], getattr(DEFAULT, t), AXES[t][1]}) for t in TAGS]
    return [Location(*c) for c in itertools.product(*levels)]


def fixed_start() -> list[tuple[Location, str]]:
    """DEFAULT, the rest of grid(), then every anchor not on it."""
    out = [(DEFAULT, "default (cmr10)")]
    seen = {DEFAULT}
    for g in grid():
        if g not in seen:
            out.append((g, "grid"))
            seen.add(g)
    for name, loc in ANCHORS.items():
        if loc not in seen:
            out.append((loc, f"anchor {name}"))
            seen.add(loc)
    return out


def edge_midpoints() -> list[Location]:
    """The 32 edge midpoints of AXES: one axis at its middle, the others at
    their ends; by the middle axis in TAGS order, then as corners()."""
    out = []
    for i, tag in enumerate(TAGS):
        lo, hi = AXES[tag]
        others = [AXES[t] for t in TAGS if t != tag]
        for ends in itertools.product(*others):
            values = list(ends)
            values.insert(i, (lo + hi) / 2)
            out.append(Location(*values))
    return out


def sobol_points(seed: int = SEED, n: int = SAMPLES) -> list[Location]:
    """`n` points of a scrambled Sobol sequence (d=4, `seed`) scaled into
    AXES, each coordinate rounded to SAMPLE_DIGITS decimals."""
    with warnings.catch_warnings():
        # `seed=` fixes the points and is deprecated (scipy 1.18). It can't
        # become `rng=`: seed=2026 scrambles with RandomState(2026) (MT19937),
        # while rng= goes through np.random.default_rng (PCG64, other points;
        # a RandomState is refused there). scipy is pinned (variable.PINNED),
        # so the warning is silenced, not fixed
        warnings.simplefilter("ignore", DeprecationWarning)
        sample = qmc.Sobol(d=4, seed=seed).random(n)
    lo = [AXES[t][0] for t in TAGS]
    hi = [AXES[t][1] for t in TAGS]
    scaled = qmc.scale(sample, lo, hi)
    return [Location(*(round(float(v), SAMPLE_DIGITS) + 0.0 for v in row)) for row in scaled]


def test_points(seed: int = SEED, n: int = SAMPLES) -> list[Point]:
    """The anchors (with their names), the corners, the edge midpoints and
    the Sobol sample, in that order."""
    return [
        *((loc, name) for name, loc in ANCHORS.items()),
        *((loc, None) for loc in corners()),
        *((loc, None) for loc in edge_midpoints()),
        *((loc, None) for loc in sobol_points(seed, n)),
    ]


test_points.__test__ = False  # not a pytest test


def spread(points: list[Point], n: int) -> list[Point]:
    """`n` of `points`, evenly spaced through the list (first and last kept)."""
    if n >= len(points):
        return list(points)
    if n == 1:
        return points[:1]
    return [points[round(i * (len(points) - 1) / (n - 1))] for i in range(n)]


# --- plans: cached, and their drift ---------------------------------------

PLAN_CODE_VERSION = 1


def _plan_key(name: str, chars: list) -> str:
    text = "\0".join([name, engine_digest(), str(PLAN_CODE_VERSION), *map(char_digest, chars)])
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def cached_font_plan(
    masters: list[Master], workers: int | None = None, cache: Path = PLAN_CACHE
) -> dict[str, GlyphPlan]:
    """masters.font_plan, each glyph's plan kept in `cache` by the digests of
    its Chars in every master, in order, and the engine's code: a glyph is
    planned once per master set."""
    if not masters:
        raise ValueError("no masters")
    if masters[0].loc != DEFAULT:
        raise ValueError(f"masters[0] is at {masters[0].loc}, not at DEFAULT")
    by_name = glyph_chars(masters)
    paths = {n: cache / f"{_plan_key(n, chars)}.pkl" for n, chars in by_name.items()}
    plans: dict[str, GlyphPlan | str] = {}
    for n, path in paths.items():
        try:
            plans[n] = pickle.loads(path.read_bytes())
        except (OSError, EOFError, pickle.UnpicklingError):
            pass
    todo = {n: by_name[n] for n in by_name if n not in plans}
    for n, p in plan_chars(todo, workers).items():
        plans[n] = p
        if not isinstance(p, str):
            write_atomic(paths[n], pickle.dumps(p, protocol=4))
    failed = {n: p for n, p in plans.items() if isinstance(p, str)}
    if failed:
        raise PlanError("; ".join(f"{n}: {e}" for n, e in failed.items()))
    return {n: plans[n] for n in by_name}  # type: ignore[misc]


DRIFT_ITEMS = 6  # changed keys shown per field


def _short(v: object) -> str:
    text = repr(v)
    return text if len(text) <= 40 else text[:37] + "..."


def _field_drift(old: object, new: object) -> str:
    """How one plan field changed, briefly."""
    if isinstance(old, dict) and isinstance(new, dict):
        parts = []
        for k in sorted(set(old) | set(new), key=repr):
            if k not in new:
                parts.append(f"-{_short(k)}")
            elif k not in old:
                parts.append(f"+{_short(k)}: {_short(new[k])}")
            elif canonical(old[k]) != canonical(new[k]):
                parts.append(f"{_short(k)}: {_short(old[k])} -> {_short(new[k])}")
    elif isinstance(old, (set, frozenset)) and isinstance(new, (set, frozenset)):
        parts = [f"-{_short(k)}" for k in sorted(old - new, key=repr)]
        parts += [f"+{_short(k)}" for k in sorted(new - old, key=repr)]
    else:
        return "changed"
    more = f", and {len(parts) - DRIFT_ITEMS} more" if len(parts) > DRIFT_ITEMS else ""
    return ", ".join(parts[:DRIFT_ITEMS]) + more


DRIFT_GLYPHS = 20  # glyphs whose drift is listed in full per step


def drift_summary(drift: list[str], glyphs: int = DRIFT_GLYPHS) -> list[str]:
    """Markdown lines for one step's plan drift: a count of fields and
    glyphs, which fields, then the full lines of the first `glyphs` glyphs
    and a count of the rest."""
    if not drift:
        return ["  - plan drift: none"]
    names = list(dict.fromkeys(line.split(":")[0] for line in drift))
    fields: dict[str, int] = {}
    for line in drift:
        field_name = line.split(":", 1)[1].split()[0]
        fields[field_name] = fields.get(field_name, 0) + 1
    which = ", ".join(f"{f} {n}" for f, n in sorted(fields.items()))
    out = [f"  - plan drift: {len(drift)} field(s) in {len(names)} glyph(s) ({which})"]
    shown = set(names[:glyphs])
    out += [f"    - {line}" for line in drift if line.split(":")[0] in shown]
    if len(names) > glyphs:
        out.append(f"    - and {len(names) - glyphs} more glyph(s)")
    return out


def plan_drift(old: dict, new: dict) -> list[str]:
    """One line per glyph and plan field that differ: "x: k (1.0, 0): 2 -> 3"."""
    lines = []
    for name in sorted(set(old) | set(new)):
        if name not in new:
            lines.append(f"{name}: not planned")
            continue
        if name not in old:
            lines.append(f"{name}: newly planned")
            continue
        a, b = old[name], new[name]
        if canonical(a) == canonical(b):
            continue
        if dataclasses.is_dataclass(a) and type(a) is type(b):
            for f in dataclasses.fields(a):
                x, y = getattr(a, f.name), getattr(b, f.name)
                if canonical(x) != canonical(y):
                    lines.append(f"{name}: {f.name} {_field_drift(x, y)}")
        else:
            lines.append(f"{name}: changed")
    return lines


# --- the search ------------------------------------------------------------


@dataclass
class Round:
    """One master set, built and measured."""

    locs: list[Location]
    plans: dict
    report: BuildReport
    results: list[PointResult]
    seconds: dict[str, float]
    point_seconds: list[float]

    @property
    def per_glyph(self) -> float:
        return self.report.woff2_bytes / self.report.glyphs

    @property
    def passing(self) -> set[int]:
        return {i for i, r in enumerate(self.results) if not r.failures}

    @property
    def failing(self) -> list[int]:
        return [i for i, r in enumerate(self.results) if r.failures]


@dataclass
class Placement:
    masters: list[tuple[Location, str]]  # location, and why it was added
    results: list[PointResult]
    report: BuildReport
    over_budget: bool
    budget_per_glyph: float = BUDGET_PER_GLYPH
    points: list[Point] = field(default_factory=list)
    log: list[str] = field(default_factory=list)  # markdown lines, the search in order
    rounds: list[dict] = field(default_factory=list)  # each evaluation's timing and outcome
    seconds: float = 0.0

    @property
    def per_glyph(self) -> float:
        return self.report.woff2_bytes / self.report.glyphs


def _timed(measure: Callable, ttf: Path, loc: Location, anchor: str | None) -> tuple[PointResult, float]:
    start = time.perf_counter()
    r = measure(ttf, loc, anchor, workers=1)
    return r, time.perf_counter() - start


def measure_all(
    measure: Callable, ttf: Path, points: list[Point], workers: int | None = None
) -> tuple[list[PointResult], list[float]]:
    """measure(ttf, loc, anchor, workers=1) at every point, one point per job
    in the pool (workers=1: in this process); results and seconds per point."""
    jobs = [(_timed, (measure, ttf, loc, a), {}) for loc, a in points]
    if workers == 1:
        values = [fn(*args) for fn, args, _ in jobs]
    else:
        results = run_parallel(jobs, workers, quiet=True)
        bad = [f"{location_text(points[i][0])}: {r.error}" for i, r in enumerate(results) if not r.ok]
        if bad:
            raise RuntimeError("measurement failed: " + "; ".join(bad))
        values = [r.value for r in results]
    return [v[0] for v in values], [v[1] for v in values]


AXIS_ENDS = "no master at "  # build_variable's warning: the axis ends a master set leaves out


@contextmanager
def axis_ends_quiet():
    """Around a build: build_variable's AXIS_ENDS warning is dropped (the
    axis ends are measured, not warned of), and every other warning, such
    as quantize's "rounding left defects", is printed to stderr, even if
    it repeats."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", UserWarning)
        try:
            yield
        finally:
            for w in caught:
                if issubclass(w.category, UserWarning) and str(w.message).startswith(AXIS_ENDS):
                    continue
                print(f"warning: {w.category.__name__}: {w.message}", file=sys.stderr, flush=True)


def _where(loc: Location, anchor: str | None) -> str:
    return location_text(loc) + (f" ({anchor})" if anchor else "")


def _generate(generate: Callable, locs: list[Location], workers: int | None) -> list:
    """generate(locs), with `workers` if it is masters_at (as _build_kwargs)."""
    if generate is masters_at and workers is not None:
        return generate(locs, workers=workers)
    return generate(locs)


def _build_kwargs(build: Callable, workers: int | None) -> dict:
    """What build_variable takes besides the masters and plans: the outline
    and quantize caches, and `workers` (its own default, all cores but two,
    is 2 on a 4-core CI runner). Nothing for a test's stand-in."""
    if build is not build_variable:
        return {}
    caches = {"outline_cache": OUTLINE_CACHE, "quantize_cache": QUANTIZE_CACHE}
    return {**caches, **({} if workers is None else {"workers": workers})}


class _Search:
    def __init__(self, points, measure, build, generate, plan, workers, out_dir, screen, say):
        self.points = points
        self.measure, self.build, self.generate, self.plan = measure, build, generate, plan
        self.workers, self.screen = workers, screen
        self.out_dir = Path(out_dir)
        self.say = say
        self.log: list[str] = []
        self.rounds: list[dict] = []
        self._masters: dict[Location, object] = {}
        self.build_kwargs = _build_kwargs(build, workers)

    def note(self, line: str) -> None:
        self.log.append(line)
        self.say(line)

    def masters(self, locs: list[Location]) -> list:
        missing = [loc for loc in locs if loc not in self._masters]
        if missing:
            for loc, m in zip(missing, _generate(self.generate, missing, self.workers)):
                self._masters[loc] = m
        return [self._masters[loc] for loc in locs]

    def evaluate(self, locs: list[Location], what: str, plans: dict | None = None) -> Round:
        """Plan (unless `plans`), build into out_dir/trial and measure."""
        seconds = {}
        t = time.perf_counter()
        ms = self.masters(locs)
        seconds["generate"] = time.perf_counter() - t
        t = time.perf_counter()
        if plans is None:
            plans = self.plan(ms) if self.workers is None else self.plan(ms, workers=self.workers)
            seconds["plan"] = time.perf_counter() - t
        trial = self.out_dir / "trial"
        if trial.exists():
            shutil.rmtree(trial)
        t = time.perf_counter()
        with axis_ends_quiet():  # axis ends: measured, not warned
            report = self.build(ms, trial, plans=plans, **self.build_kwargs)
        seconds["build"] = time.perf_counter() - t
        t = time.perf_counter()
        results, point_seconds = measure_all(self.measure, report.ttf, self.points, self.workers)
        seconds["measure"] = time.perf_counter() - t
        r = Round(list(locs), plans, report, results, seconds, point_seconds)
        failing = r.failing
        worst = max(results, key=lambda x: x.worst)
        self.rounds.append({
            "what": what,
            "masters": len(locs),
            "per_glyph": r.per_glyph,
            "failing": len(failing),
            "worst": worst.worst,
            "worst_at": _where(worst.loc, worst.anchor),
            "worst_glyph": worst.worst_glyph,
            "seconds": dict(seconds),
            "point_seconds": list(point_seconds),
        })
        times = ", ".join(f"{k} {v:.0f} s" for k, v in seconds.items())
        self.say(
            f"  [{what}] {len(locs)} masters, {r.per_glyph:.0f} B/glyph, "
            f"{len(failing)} points fail, worst {worst.worst:.2f} at {_where(worst.loc, worst.anchor)}; {times}"
        )
        return r

    def accept(self, new: Round, old: Round | None, what: str) -> Round:
        """`new` becomes the current set: its font moves to out_dir/current
        and the plan drift from `old` is logged."""
        current = self.out_dir / "current"
        if current.exists():
            shutil.rmtree(current)
        (self.out_dir / "trial").rename(current)
        rep = new.report
        new.report = dataclasses.replace(
            rep, ttf=current / rep.ttf.name, woff2=current / rep.woff2.name
        )
        self.note(
            f"- {what}: {len(new.locs)} masters, {new.per_glyph:.0f} B/glyph, "
            f"{len(new.failing)} of {len(self.points)} points fail"
        )
        if old is not None and old.plans is not new.plans:
            for line in drift_summary(plan_drift(old.plans, new.plans)):
                self.note(line)
        return new

    def stuck(self, cur: Round) -> None:
        """PlacementError if a failing point is at a master."""
        at = set(cur.locs)
        bad = [i for i in cur.failing if self.points[i][0] in at]
        if bad:
            lines = [
                f"{_where(*self.points[i])}: " + "; ".join(cur.results[i].failures[:8])
                for i in bad
            ]
            raise PlacementError("failing at a master (masters can't fix it):\n" + "\n".join(lines))

    def prune(self, cur: Round, masters: list[tuple[Location, str]]) -> tuple[Round, list]:
        """Try removing each master but the first, the last added first;
        keep a removal if every point that passes still passes.

        With `screen`, every trial is built with `cur`'s plans (valid for
        any subset, so nothing is replanned or rebuilt) and removals
        accumulate; the pruned set is then planned afresh and measured once.
        If that loses a point, the pass is made again without the screen,
        one fresh plan per trial."""
        if not self.screen:
            return self._prune_exact(cur, masters)
        kept = list(masters)
        removed = []
        for loc, reason in reversed(list(masters[1:])):
            locs = [m for m, _ in kept if m != loc]
            try:
                t = self.evaluate(locs, f"screen without {location_text(loc)} ({reason})", plans=cur.plans)
            except Exception as e:  # the current plans can't build a subset: they should
                raise PlacementError(
                    f"screening the removal of {location_text(loc)}: {type(e).__name__}: {e}"
                ) from e
            if cur.passing <= t.passing:
                kept = [(m, r) for m, r in kept if m != loc]
                removed.append((loc, reason))
            else:
                self.note(f"- kept {location_text(loc)} ({reason}): {len(cur.passing - t.passing)} points would fail")
        if not removed:
            return cur, masters
        try:
            full = self.evaluate([m for m, _ in kept], f"pruned {len(removed)}, fresh plans")
        except PlanError as e:
            self.note(f"- the pruned set can't be planned ({e}); pruning one by one")
            return self._prune_exact(cur, masters)
        if not cur.passing <= full.passing:
            self.note(
                f"- with fresh plans the pruned set loses {len(cur.passing - full.passing)} points; "
                "pruning one by one"
            )
            return self._prune_exact(cur, masters)
        gone = ", ".join(f"{location_text(m)} ({r})" for m, r in removed)
        return self.accept(full, cur, f"pruned {len(removed)}: {gone}"), kept

    def _prune_exact(self, cur: Round, masters: list[tuple[Location, str]]) -> tuple[Round, list]:
        for loc, reason in reversed(list(masters[1:])):
            locs = [m for m, _ in masters if m != loc]
            what = f"without {location_text(loc)} ({reason})"
            try:
                t = self.evaluate(locs, what)
            except PlanError as e:
                self.note(f"- kept {location_text(loc)}: the rest can't be planned ({e})")
                continue
            if cur.passing <= t.passing:
                cur = self.accept(t, cur, f"pruned {location_text(loc)} ({reason})")
                masters = [(m, r) for m, r in masters if m != loc]
            else:
                self.note(f"- kept {location_text(loc)} ({reason}): {len(cur.passing - t.passing)} points would fail")
        return cur, masters


def _interior_last(masters: list[tuple[Location, str]]) -> str | None:
    """The last master, as text, if it was added for an interior point."""
    loc, reason = masters[-1]
    return f"{location_text(loc)} ({reason})" if reason.startswith("worst point") else None


def _reason(point: Point, r: PointResult) -> str:
    loc, anchor = point
    if anchor:
        return f"anchor {anchor}: {len(r.failures)} failures, worst {r.worst:.2f} units ({r.worst_glyph})"
    return f"worst point: {r.worst:.2f} units ({r.worst_glyph})"


def place(
    measure: Callable = measure_point,
    build: Callable = build_variable,
    budget_per_glyph: float = BUDGET_PER_GLYPH,
    *,
    points: list[Point] | None = None,
    start: list[tuple[Location, str]] | None = None,
    search: bool = True,
    generate: Callable = masters_at,
    plan: Callable = cached_font_plan,
    workers: int | None = None,
    out_dir: Path = BUILD,
    screen: bool = True,
    max_masters: int = MAX_MASTERS,
    say: Callable[[str], None] = lambda s: None,
) -> Placement:
    """Masters by measurement (see the module). `start`: the first set, with
    reasons (default DEFAULT and the corners); with search=False only that
    set is built and measured. `generate`, `plan` and `build` make masters
    at locations, their plans and the font (build(masters, out_dir,
    plans=...)); `measure(ttf, loc, anchor, workers=1)` is run once per point.
    workers=1 runs everything in this process. The font ends in
    out_dir/current."""
    began = time.perf_counter()
    points = list(points if points is not None else test_points())
    if start is None:
        start = [(DEFAULT, "default (cmr10)"), *((c, "corner") for c in corners())]
    masters = [(plain(loc), why) for loc, why in start]
    if not masters or masters[0][0] != DEFAULT:
        raise ValueError("the first master must be at DEFAULT")
    s = _Search(points, measure, build, generate, plan, workers, out_dir, screen, say)
    try:
        first = s.evaluate([m for m, _ in masters], "start")
    except PlanError as e:
        raise PlacementError(f"the starting masters can't be planned: {e}") from e
    cur = s.accept(first, None, "start")
    over = False
    if search:
        pruned = False
        seen = {frozenset(m for m, _ in masters)}
        while cur.failing:
            s.stuck(cur)
            anchors = [i for i in cur.failing if points[i][1]]
            if cur.per_glyph > budget_per_glyph and not anchors:
                if not pruned:
                    s.note(f"- {cur.per_glyph:.0f} B/glyph is over {budget_per_glyph:g} with every anchor passing: pruning")
                    cur, masters = s.prune(cur, masters)
                    pruned = True
                    continue
                s.note(f"- stopped: {cur.per_glyph:.0f} B/glyph is over {budget_per_glyph:g} with every anchor passing")
                if _interior_last(masters):
                    s.note(f"- kept over budget: the last master added, {_interior_last(masters)}")
                over = True
                break
            if len(masters) >= max_masters:
                raise PlacementError(f"{len(masters)} masters and {len(cur.failing)} points still fail")
            # anchors first, whatever the size (they win over the budget)
            i = max(anchors or cur.failing, key=lambda j: cur.results[j].worst)
            loc = plain(points[i][0])
            reason = _reason(points[i], cur.results[i])
            masters.append((loc, reason))
            key = frozenset(m for m, _ in masters)
            if key in seen:
                raise PlacementError(f"adding {_where(*points[i])} repeats an earlier master set")
            seen.add(key)
            try:
                t = s.evaluate([m for m, _ in masters], f"add {_where(*points[i])}")
            except PlanError as e:
                raise PlacementError(f"with a master at {_where(*points[i])} the glyphs can't be planned: {e}") from e
            cur = s.accept(t, cur, f"added {_where(*points[i])}: {reason}")
            pruned = False
        if not pruned and not over:
            cur, masters = s.prune(cur, masters)
        over = over or cur.per_glyph > budget_per_glyph
    else:
        over = cur.per_glyph > budget_per_glyph
    return Placement(
        masters=masters,
        results=cur.results,
        report=cur.report,
        over_budget=over,
        budget_per_glyph=budget_per_glyph,
        points=points,
        log=s.log,
        rounds=s.rounds,
        seconds=time.perf_counter() - began,
    )


# --- masters.json ----------------------------------------------------------


def _num(v: float) -> float | int:
    return int(v) if float(v).is_integer() else float(v)


def plain(loc: Location) -> Location:
    """`loc` with whole coordinates as ints, as masters.json writes them, so
    a master read back is the master searched (equal, and built alike)."""
    return Location(*(_num(getattr(loc, t)) for t in TAGS))


def file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def tool_version(cmd: str) -> str | None:
    """The first line of `cmd --version`, or None if `cmd` is not on PATH."""
    if shutil.which(cmd) is None:
        return None
    out = subprocess.run([cmd, "--version"], capture_output=True, text=True, check=False).stdout
    return out.splitlines()[0].strip() if out.strip() else None


def toolchain() -> dict[str, str | None]:
    """What the font's bytes depend on besides the sources: TeX's mf and
    mpost, Python, and the pinned packages (variable.PINNED). Recorded in
    MASTERS next to the hashes; nothing checks it, it says what built them."""
    return {"python": platform.python_version(), "mf": tool_version("mf"),
            "mpost": tool_version("mpost"), **installed_versions()}


def font_record(ttf: Path, woff2: Path) -> dict:
    """MASTERS' "font": the TTF's and WOFF2's sha256, and the toolchain."""
    return {"ttf_sha256": file_sha256(ttf), "woff2_sha256": file_sha256(woff2), "toolchain": toolchain()}


def masters_data(pl: Placement, how: str = "") -> dict:
    """MASTERS' contents for `pl`, made by `COMMAND + how` (" --fixed" for
    the grid and anchors, "" for the search)."""
    return {
        "generated_by": COMMAND + how,
        "axes": {t: [_num(a) for a in AXES[t]] for t in TAGS},
        "test_points": {"seed": SEED, "samples": SAMPLES, "count": len(pl.points)},
        "masters": [
            {"location": {t: _num(getattr(loc, t)) for t in TAGS}, "reason": reason}
            for loc, reason in pl.masters
        ],
        "font": font_record(pl.report.ttf, pl.report.woff2),
        "size": {
            "woff2_bytes": pl.report.woff2_bytes,
            "glyphs": pl.report.glyphs,
            "per_glyph": round(pl.per_glyph, 1),
            "budget_per_glyph": _num(pl.budget_per_glyph),
            "over_budget": pl.over_budget,
        },
    }


def write_masters(pl: Placement, path: Path = MASTERS, how: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(masters_data(pl, how), indent=2) + "\n")


def record_font(rep: BuildReport, path: Path = MASTERS) -> None:
    """`--build-only --record`: MASTERS' "font" (the two sha256 and the
    toolchain) set to `rep`'s; every other field, the masters and the
    measurements, kept as they are, in their order."""
    path = Path(path)
    data = json.loads(path.read_text())
    data["font"] = {**data.get("font", {}), **font_record(rep.ttf, rep.woff2)}
    path.write_text(json.dumps(data, indent=2) + "\n")


def build_only_lines(ttf, woff2, got: dict[str, str | None], recorded: dict, tools: dict) -> list[str]:
    """What --build-only prints: the two files, their sha256 as
    check_builds.read_hashes reads them (`got`: by "ttf" and "woff2"), then
    how they compare with `recorded` (MASTERS) and, if they differ, which
    of the toolchain `tools` differs from the recorded one. No other line
    starts "ttf sha256" or "woff2 sha256"."""
    lines = [str(ttf), str(woff2), f"ttf sha256 {got['ttf']}", f"woff2 sha256 {got['woff2']}"]
    font = recorded.get("font", {})
    bad = []
    for kind in ("ttf", "woff2"):
        want = font.get(f"{kind}_sha256")
        if want is None:
            bad.append(f"note: masters.json records no {kind} sha256")
        elif got[kind] != want:
            bad.append(f"MISMATCH: the {kind} differs from masters.json: built {got[kind]}, recorded {want}")
    if not bad:
        return [*lines, "ok: the TTF and WOFF2 are the ones recorded in masters.json"]
    was = font.get("toolchain")
    if was is None:
        bad.append("note: masters.json records no toolchain")
    else:
        moved = [f"{k} {tools.get(k)} (recorded {was.get(k)})" for k in sorted(set(was) | set(tools))
                 if was.get(k) != tools.get(k)]
        bad.append("toolchain differs: " + ", ".join(moved) if moved else "toolchain as recorded")
    bad.append(f"if these bytes are right, record them: {COMMAND} --build-only --record")
    return [*lines, *bad]


def read_masters(path: Path = MASTERS) -> list[tuple[Location, str]]:
    data = json.loads(Path(path).read_text())
    return [(plain(Location(*(m["location"][t] for t in TAGS))), m["reason"]) for m in data["masters"]]


# --- the placement, saved ----------------------------------------------------

PLACEMENT = BUILD / "placement.pkl"  # the last full run's (search or --from-committed)


def save_placement(pl: Placement, path: Path = PLACEMENT) -> None:
    """`pl` pickled (classes by their module names, never __main__)."""
    if type(pl).__module__ != __name__ or __name__ == "__main__":
        raise TypeError("pickle a tools.space.place.Placement, not one made in __main__")
    write_atomic(Path(path), pickle.dumps(pl, protocol=4))


def load_placement(path: Path = PLACEMENT) -> Placement:
    return pickle.loads(Path(path).read_bytes())


def committed_placement() -> Placement:
    """The Placement of the committed masters (MASTERS), at every test point:
    PLACEMENT if the last full run saved it for these masters, else the
    committed set built and measured now (place(search=False), saved)."""
    masters = read_masters(MASTERS)
    try:
        pl = load_placement(PLACEMENT)
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError):
        pl = None
    if pl is not None and pl.masters == masters and pl.points == test_points():
        return pl
    pl = place(start=masters, search=False)
    save_placement(pl, PLACEMENT)
    return pl


# --- reports ---------------------------------------------------------------


def _kind(r: PointResult) -> str:
    if r.anchor:
        return "anchor"
    return "corner" if r.loc in corners() else "edge" if r.loc in edge_midpoints() else "sample"


def _summary_rows(pl: Placement) -> list[str]:
    rows = []
    for kind in ("anchor", "corner", "edge", "sample"):
        rs = [r for r in pl.results if _kind(r) == kind]
        if not rs:
            continue
        worst = max(rs, key=lambda r: r.worst)
        fail = sum(bool(r.failures) for r in rs)
        rows.append(
            f"| {kind} | {len(rs)} | {fail} | {worst.worst:.2f} | {worst.worst_glyph} | "
            f"{_where(worst.loc, worst.anchor)} |"
        )
    return rows


def _masters_rows(pl: Placement) -> list[str]:
    return [
        f"| {i} | {location_text(loc)} | {reason} |" for i, (loc, reason) in enumerate(pl.masters)
    ]


def _size_line(pl: Placement) -> str:
    rep = pl.report
    state = "**over budget**" if pl.over_budget else "within budget"
    return (
        f"WOFF2 {rep.woff2_bytes} bytes for {rep.glyphs} glyphs: {pl.per_glyph:.0f} bytes per glyph "
        f"against a budget of {pl.budget_per_glyph:g} ({state}); glyf {rep.glyf} B, gvar {rep.gvar} B, "
        f"{rep.masters} masters."
    )


def _searched(pl: Placement) -> bool:
    """Whether a search ran (more than the starting set was evaluated)."""
    return any(r["what"] != "start" for r in pl.rounds)


def _over_budget_lines(pl: Placement) -> list[str]:
    if not pl.over_budget:
        return []
    searched = _searched(pl)
    failing = sum(bool(r.failures) for r in pl.results if not r.anchor)
    if searched:
        why = "The search stopped over the budget with every anchor passing (anchors win)"
    else:
        why = "No search ran: these masters were built and measured as they are, over the budget"
    accepted = sum(bool(getattr(r, "accepted", [])) for r in pl.results)
    if failing:
        tail = f"; {failing} failing interior point(s) are reported, not fixed."
    elif accepted:
        tail = (f"; every test point passes, {accepted} of them past {INTERP_UNITS:g} units as Jon "
                "accepted (measure.ACCEPTED_INTERIOR).")
    else:
        tail = "; every test point passes."
    lines = ["", why + tail]
    last = _interior_last(pl.masters)
    if last:
        lines.append(f"The kept font's last master was added for an interior point: {last}.")
    return lines


def _generated(how: str, measured: str | None) -> str:
    """"Generated by ..." for a note: `COMMAND + how`, and with `measured`
    the run (`COMMAND + measured`) whose saved placement it was written from."""
    text = f"Generated by `{COMMAND}{how}`"
    if measured is not None:
        text += f" from the placement `{COMMAND}{measured}` built, measured and saved (`build/place/placement.pkl`)"
    return text


def data_note(pl: Placement, how: str, measured: str | None = None) -> str:
    """notes/phase2-data.md: the placement's outcome."""
    passing = sum(not r.failures for r in pl.results)
    lines = [
        "# Phase 2 data: the four-axis variable roman",
        "",
        f"{_generated(how, measured)}; the details are in "
        "`notes/evidence/phase2/placement.md`.",
        "",
        "## Masters",
        "",
        "| # | location | reason |",
        "|---:|---|---|",
        *_masters_rows(pl),
        "",
        "## Size",
        "",
        _size_line(pl),
        *_over_budget_lines(pl),
        "",
        "## Test points",
        "",
        f"{passing} of {len(pl.results)} points pass. An anchor passes when every check is exact; "
        f"any other point when every glyph is within {INTERP_UNITS:g} units of direct generation.",
        "",
        "| kind | points | failing | worst (units) | glyph | at |",
        "|---|---:|---:|---:|---|---|",
        *_summary_rows(pl),
    ]
    return "\n".join(lines) + "\n"


def evidence(pl: Placement, how: str, measured: str | None = None) -> str:
    """notes/evidence/phase2/placement.md: the search, the drift, every point."""
    lines = [
        "# Master placement",
        "",
        f"{_generated(how, measured)}. Test points: the {len(ANCHORS)} anchors, the 16 corners "
        f"and 32 edge midpoints of the axis box, and {SAMPLES} Sobol points (seed {SEED}).",
        "",
        "## Masters",
        "",
        "| # | location | reason |",
        "|---:|---|---|",
        *_masters_rows(pl),
        "",
        _size_line(pl),
        "",
        *(["## The search", "", "Each step, then the plan fields that changed with it, per glyph (spec §1c)."]
          if _searched(pl) else
          ["## The run", "", "No search: the masters were built and measured once, as they are."]),
        "",
        *pl.log,
        "",
        "## Evaluations",
        "",
        "Every master set built and measured (timings: `build/place/timings.md`).",
        "",
        "| step | masters | B/glyph | failing | worst | at |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for r in pl.rounds:
        lines.append(
            f"| {r['what']} | {r['masters']} | {r['per_glyph']:.0f} | {r['failing']} | {r['worst']:.2f} | "
            f"{r['worst_at']} |"
        )
    lines += [
        "",
        "## Every test point",
        "",
        "| # | kind | location | worst (units) | glyph | failures |",
        "|---:|---|---|---:|---|---|",
    ]
    for i, r in enumerate(pl.results):
        fails = "; ".join(r.failures[:3]) + (f" (+{len(r.failures) - 3})" if len(r.failures) > 3 else "")
        acc = getattr(r, "accepted", [])  # results pickled before ACCEPTED_INTERIOR have none
        if acc:
            fails = "; ".join([fails, *(f"accepted by Jon: {a}" for a in acc)]).lstrip("; ")
        lines.append(
            f"| {i} | {_kind(r)} | {_where(r.loc, r.anchor)} | {r.worst:.2f} | {r.worst_glyph} | {fails} |"
        )
    return "\n".join(lines) + "\n"


def timings(pl: Placement) -> str:
    """Wall-clock times of every evaluation (not for committed notes)."""
    lines = [
        "# Placement timings",
        "",
        "| step | masters | generate s | plan s | build s | measure s | slowest point s |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in pl.rounds:
        sec = r["seconds"]
        slowest = max(r["point_seconds"], default=0.0)
        lines.append(
            f"| {r['what']} | {r['masters']} | {sec.get('generate', 0):.0f} | {sec.get('plan', 0):.0f} | "
            f"{sec.get('build', 0):.0f} | {sec.get('measure', 0):.0f} | {slowest:.0f} |"
        )
    lines += ["", f"Total: {pl.seconds / 60:.1f} min."]
    return "\n".join(lines) + "\n"


# --- the committed masters: rebuilt, judged ---------------------------------


def build_committed(
    out_dir: Path,
    path: Path | None = None,
    generate: Callable = masters_at,
    plan: Callable = cached_font_plan,
    build: Callable = build_variable,
    workers: int | None = None,
) -> BuildReport:
    """The font from the masters in `path` (default MASTERS), planned afresh,
    into `out_dir`; nothing is measured."""
    locs = [loc for loc, _ in read_masters(path or MASTERS)]
    ms = _generate(generate, locs, workers)
    kwargs = _build_kwargs(build, workers)
    with axis_ends_quiet():
        plans = plan(ms) if workers is None else plan(ms, workers=workers)
        return build(ms, Path(out_dir), plans=plans, **kwargs)


def committed_verdict(pl: Placement, recorded: dict, strict: bool = False) -> tuple[int, list[str]]:
    """(exit code, lines) for the committed masters rebuilt and measured:
    non-zero if an anchor fails, or the TTF differs from the one recorded in
    MASTERS, or another point fails although the placement was within budget
    (over budget, the search stopped with points failing by design).
    `strict` (CI): any failing point is non-zero, whatever the size. A point
    Jon accepted (measure.ACCEPTED_INTERIOR) is not a failing one."""
    lines, code = [], 0
    anchors = [r for r in pl.results if r.anchor and r.failures]
    others = [r for r in pl.results if not r.anchor and r.failures]
    if anchors:
        code = 1
        lines.append(f"FAIL: {len(anchors)} anchor(s) fail: " + ", ".join(r.anchor for r in anchors))
    want = recorded.get("font", {}).get("ttf_sha256")
    got = file_sha256(pl.report.ttf)
    if want and got != want:
        code = 1
        lines.append(f"FAIL: the TTF differs from the committed build ({got} != {want})")
    over = bool(recorded.get("size", {}).get("over_budget")) or pl.over_budget
    if others:
        if over and not strict:
            lines.append(
                f"note: {len(others)} interior point(s) fail; expected, the committed placement is "
                "over budget by design (the search stopped once every anchor passed)"
            )
        else:
            code = 1
            lines.append(f"FAIL: {len(others)} interior point(s) fail" + ("" if over else " within budget"))
    if code == 0:
        lines.append("ok: every anchor exact" + ("" if want is None else ", the TTF as committed"))
    return code, lines


def write_notes(say: Callable[[str], None] = print, measured: str = " --from-committed") -> int:
    """--notes: DATA_NOTE and EVIDENCE from PLACEMENT, which a --from-committed
    run saves; 1 (nothing written) unless it is of MASTERS' masters at
    every test point and, where its TTF is still there, of the recorded TTF."""
    try:
        pl = load_placement(PLACEMENT)
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError) as e:
        say(f"no saved placement ({e}): run {COMMAND} --from-committed first")
        return 1
    if pl.masters != read_masters(MASTERS) or pl.points != test_points():
        say(f"{PLACEMENT} is not of the committed masters at every test point: run {COMMAND} --from-committed")
        return 1
    want = json.loads(MASTERS.read_text()).get("font", {}).get("ttf_sha256")
    got = file_sha256(pl.report.ttf)
    if got is not None and want is not None and got != want:
        say(f"{PLACEMENT}'s TTF is not the recorded one ({got} != {want})")
        return 1
    DATA_NOTE.write_text(data_note(pl, " --notes", measured))
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(evidence(pl, " --notes", measured))
    say(f"wrote {DATA_NOTE} and {EVIDENCE}")
    return 0


# --- the dry run -------------------------------------------------------------


def dry_run(
    start: list[tuple[Location, str]], points: list[Point], workers: int | None, out_dir: Path, say
) -> str:
    """The starting set planned, built and measured at `points` three times:
    cold, with the comparisons dropped (the logged paint cached), and with
    everything cached. The timings as markdown."""
    s = _Search(points, measure_point, build_variable, masters_at, cached_font_plan, workers, out_dir, False, say)
    locs = [m for m, _ in start]
    cold = s.evaluate(locs, "cold")
    for loc, anchor in points:
        (MEASURE_CACHE / point_key(loc, anchor) / "results.pkl").unlink(missing_ok=True)
    t = time.perf_counter()
    painted, painted_s = measure_all(measure_point, cold.report.ttf, points, workers)
    painted_wall = time.perf_counter() - t
    t = time.perf_counter()
    cached, cached_s = measure_all(measure_point, cold.report.ttf, points, workers)
    cached_wall = time.perf_counter() - t
    for a, b, c in zip(cold.results, painted, cached):
        if not (a.worst == b.worst == c.worst and a.failures == b.failures == c.failures):
            raise RuntimeError(f"{_where(a.loc, a.anchor)}: the cached measurement differs")
    sec = cold.seconds
    lines = [
        "# Placement dry run",
        "",
        f"Masters: {len(locs)} ({', '.join(r for _, r in start[:3])}{', ...' if len(start) > 3 else ''}). "
        f"Points: {len(points)} of {len(test_points())}. Workers: {workers or 'default'}.",
        "",
        f"- generate (masters_at, {2 * len(locs)} TeX runs, cold): {sec['generate']:.1f} s",
        f"- plan (cached_font_plan, cold): {sec.get('plan', 0):.1f} s",
        f"- build (build_variable, cold outline cache): {sec['build']:.1f} s; compile {cold.report.compile_seconds:.1f} s",
        f"- size: {cold.report.woff2_bytes} B WOFF2, {cold.per_glyph:.0f} B/glyph, glyf {cold.report.glyf}, gvar {cold.report.gvar}",
        f"- measure, cold: wall {sec['measure']:.1f} s",
        f"- measure, logged paint cached: wall {painted_wall:.1f} s",
        f"- measure, all cached: wall {cached_wall:.1f} s",
        "",
        "| point | cold s | paint cached s | all cached s | worst | glyph | failures |",
        "|---|---:|---:|---:|---:|---|---:|",
    ]
    for (loc, anchor), r, a, b, c in zip(points, cold.results, cold.point_seconds, painted_s, cached_s):
        lines.append(f"| {_where(loc, anchor)} | {a:.1f} | {b:.1f} | {c:.1f} | {r.worst:.2f} | {r.worst_glyph} | {len(r.failures)} |")
    # a rebuild with every cache warm: plans and outlines read back
    t = time.perf_counter()
    again = s.evaluate(locs, "warm")
    lines += [
        "",
        f"Again with every cache warm: plan {again.seconds.get('plan', 0):.1f} s, build {again.seconds['build']:.1f} s, "
        f"measure {again.seconds['measure']:.1f} s (total {time.perf_counter() - t:.1f} s).",
    ]
    return "\n".join(lines) + "\n"


# --- CLI -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-committed", action="store_true",
                      help="build and measure MASTERS, no search; reports under --out/committed")
    mode.add_argument("--build-only", action="store_true",
                      help="build the font from MASTERS into --out/committed-font; nothing measured. "
                      "Prints the sha256 and whether they are the recorded ones; exits 0 either way")
    mode.add_argument("--notes", action="store_true",
                      help="write the committed notes (DATA_NOTE, EVIDENCE) from the placement a "
                      "--from-committed run saved for MASTERS; nothing built or measured")
    mode.add_argument("--dry-run", action="store_true", help="timings only; writes --out/dry-run.md")
    mode.add_argument("--fixed", action="store_true",
                      help="no search: build and measure fixed_start() (grid + anchors), and write "
                      "the committed outputs as a search would")
    ap.add_argument("--record", action="store_true",
                    help="with --build-only: write the built font's sha256 and the toolchain into MASTERS "
                    "(nothing else in it changes)")
    ap.add_argument("--strict", action="store_true",
                    help="with --from-committed: any failing point fails the run, over budget or not")
    ap.add_argument("--max-points", type=int, help="measure this many test points, spread through the list")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--budget", type=float, default=BUDGET_PER_GLYPH)
    ap.add_argument("--out", type=Path, default=BUILD, help="build directory")
    args = ap.parse_args(argv)
    if args.strict and not args.from_committed:
        ap.error("--strict only applies with --from-committed")
    if args.record and not args.build_only:
        ap.error("--record only applies with --build-only")

    def say(line: str) -> None:
        print(line, flush=True)

    if args.build_only:
        # 0 whenever the font was built, its bytes recorded or not: CI tees
        # this under pipefail and must still upload the hashes, for
        # check_builds (and --from-committed --strict) to fail on
        rep = build_committed(args.out / "committed-font", MASTERS, workers=args.workers)
        got = {"ttf": file_sha256(rep.ttf), "woff2": file_sha256(rep.woff2)}
        for line in build_only_lines(rep.ttf, rep.woff2, got, json.loads(MASTERS.read_text()), toolchain()):
            print(line, flush=True)
        if args.record:
            record_font(rep, MASTERS)
            print(f"recorded in {MASTERS}: the two sha256 and the toolchain")
        return 0
    if args.notes:
        return write_notes(say)
    points = test_points()
    if args.max_points:
        points = spread(points, args.max_points)
    start = read_masters(MASTERS) if args.from_committed else (fixed_start() if args.fixed else None)
    if args.dry_run:
        if start is None:
            start = [(DEFAULT, "default (cmr10)"), *((c, "corner") for c in corners())]
        text = dry_run(start, points, args.workers, args.out, say)
        path = args.out / "dry-run.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(text)
        return 0
    how = " --from-committed" if args.from_committed else (" --fixed" if args.fixed else "")
    try:
        pl = place(
            budget_per_glyph=args.budget,
            points=points,
            start=start,
            search=not (args.from_committed or args.fixed),
            workers=args.workers,
            out_dir=args.out,
            say=say,
        )
    except PlacementError as e:
        print(f"stopped: {e}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "timings.md").write_text(timings(pl))
    print(_size_line(pl))
    failing = [r for r in pl.results if r.failures]
    print(f"{len(pl.results) - len(failing)} of {len(pl.results)} points pass; font in {args.out / 'current'}")
    if args.max_points:
        # a partial run never writes the committed outputs
        (args.out / "placement.md").write_text(evidence(pl, how))
        save_placement(pl, args.out / "placement-partial.pkl")
        print(f"partial run: report in {args.out / 'placement.md'}")
        return 1 if failing else 0
    if args.from_committed:
        # the committed notes are the search's; this run's go under build/
        out = args.out / "committed"
        out.mkdir(parents=True, exist_ok=True)
        (out / "placement.md").write_text(evidence(pl, how))
        (out / "phase2-data.md").write_text(data_note(pl, how))
        save_placement(pl, PLACEMENT)
        code, lines = committed_verdict(pl, json.loads(MASTERS.read_text()), args.strict)
        for line in lines:
            print(line)
        print(f"reports in {out}")
        return code
    write_masters(pl, MASTERS, how)
    save_placement(pl, PLACEMENT)
    DATA_NOTE.write_text(data_note(pl, how))
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(evidence(pl, how))
    if pl.over_budget:
        print("over budget" + (": the search stopped once every anchor passed" if _searched(pl) else "")
              + "; see the notes")
        return 1 if any(r.failures for r in pl.results if r.anchor) else 0
    return 1 if failing else 0


if __name__ == "__main__":
    # run as the module, so that a pickled Placement is tools.space.place.Placement
    from tools.space.place import main as _main

    sys.exit(_main())
