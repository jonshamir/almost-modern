"""The cu2qu tolerance per glyph: step 2 of the point reduction.

    python -m tools.space.tolerance --src build/place/current [--workers N]
    python -m tools.space.tolerance --tighten build/place/placement.pkl

Each glyph's cubics go to quadratics within its own tolerance
(tools.build.variable.TOLERANCE_CHOICES, 1, 0.5 or 0.25 font units at UPM
2000): the loosest at which the glyph passes every check, never above 1
(spec: at 2 units the rounding repair strains). The search runs in the real
build: `src` is a placement's build directory (the designspace and its cubic
UFOs, as tools.space.place leaves them), and each try is the build's own
quantize job (tools.build.convert.cached_convert: the refit at REFIT_UNITS,
cu2qu at the tolerance, rounding and its repair against the logged paint),
kept in the build's quantize cache (place.QUANTIZE_CACHE) under the key the
build reads, so the whole-font run that follows quantizes nothing.

A try is judged (judge) on the quantized masters:

- the rounding's defects left, at every master ("defects left: N px at
  master i");
- at each master that is an anchor where the font draws the glyph
  (anchor_checks: `a.alt` where the a's rule takes the other side), every
  check measure.anchor_check makes there, against Knuth's character and
  METAFONT's bitmap, with the references from measure's own cache
  (PointCache, under measure's glyph names) where it has them.

The rounds (search): every glyph with contours at 1 in one pool, the
failures at 0.5 in a second, and the rest stay at FLOOR (0.25, the build's
CUBIC_ERROR_UNITS, today's build, kept without a judgement: step 1's build
has it). Each glyph's Choice is made by `choose` from the tries, the one rule
of "the loosest passing".

Interior points are measured by the whole-font run
(`place --from-committed --strict`), not here. `--tighten` reads that run's
placement: each glyph failing at a point (anchor or interior, the glyph the
font draws there) is capped one candidate tighter than its tolerance, with
the point and the failure as the reason (tighten), only the capped glyphs are
searched again (the others come from the last search, STATE), and the table
and the evidence are rewritten. It exits 1, changing nothing, if a failing
glyph is at FLOOR already: that goes to Jon.

Writes TOLERANCES (sources/designspace/cu2qu.json, write_tolerances: the
build reads it, variable.committed_tolerances) and EVIDENCE
(tolerance-search.md, search_markdown).
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cache as memo
from pathlib import Path

import ufoLib2
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.pens.pointPen import PointToSegmentPen

from tools.build import variable
from tools.build.convert import GlyphPoints, GlyphResult, cached_convert, glyph_points
from tools.build.glyphs import alternate_name, glyph_identity
from tools.build.quantize import Model, PaintInk, master_model
from tools.build.variable import (
    FILE_STEM,
    ROOT,
    TOLERANCE_CHOICES,
    TOLERANCES,
    committed_tolerances,
    location_text,
)
from tools.check.raster import UPM
from tools.space.axes import ANCHORS, Location
from tools.space.branches import BRANCHES, DEFAULT_SIDE, rule_side
from tools.space.generate import chars_at, reference_at
from tools.space.masters import master_glyphs, masters_at, write_atomic
from tools.space.measure import (
    AnchorRef,
    InstanceOutline,
    PointCache,
    PointResult,
    _check_failures,
    _Contours,
    anchor_check,
    anchor_ref,
    point_key,
)
from tools.space.place import BUILD, MASTERS, QUANTIZE_CACHE, TAGS, load_placement, read_masters
from tools.space.pool import run_parallel

CANDIDATES = TOLERANCE_CHOICES[:-1]  # tried in order, the loosest first
FLOOR = TOLERANCE_CHOICES[-1]  # variable.CUBIC_ERROR_UNITS: kept unjudged
COMMAND = "python -m tools.space.tolerance"
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "point-reduction" / "tolerance-search.md"
STATE = BUILD / "tolerance-search.pkl"  # the last search's Choices, for --tighten
SRC = BUILD / "current"
PASS = "passes"


# --- choosing ----------------------------------------------------------------


@dataclass
class Choice:
    tolerance: float
    tried: dict[float, list[str]]  # each tolerance tried: its failures ([] passed)
    seconds: float  # the tries' own seconds
    cap: tuple[float, str] | None = None  # (the tightest tolerance allowed, why), from --tighten


def choose(
    name: str, tries: Callable[[float], list[str]], cap: float | None = None, reason: str = ""
) -> Choice:
    """The loosest of CANDIDATES not above `cap` at which tries(tolerance)
    finds no failure, trying them in order; FLOOR if none passes, kept
    without a judgement (it is today's build). `reason`: the cap's.
    ValueError for a cap not in TOLERANCE_CHOICES."""
    if cap is not None and cap not in TOLERANCE_CHOICES:
        raise ValueError(f"{name}: cap {cap} is not one of {', '.join(f'{t:g}' for t in TOLERANCE_CHOICES)}")
    start = time.perf_counter()
    tried: dict[float, list[str]] = {}
    chosen = FLOOR
    for tol in CANDIDATES:
        if cap is not None and tol > cap:
            continue
        tried[tol] = list(tries(tol))
        if not tried[tol]:
            chosen = tol
            break
    return Choice(chosen, tried, time.perf_counter() - start, None if cap is None else (cap, reason))


# --- judging -----------------------------------------------------------------


def measure_name(name: str) -> str:
    """The glyph's name in measure's results: `a` for `a.alt` (the font
    draws it as `a` where the rule says so)."""
    return next((g for g in BRANCHES if alternate_name(g) == name), name)


def drawn_glyph(name: str, loc: Location) -> str:
    """The glyph the font draws at `loc` for measure's `name`: `a.alt`
    where the a's rule takes the side other than DEFAULT_SIDE."""
    if name in BRANCHES and rule_side(name, loc) != DEFAULT_SIDE[name]:
        return alternate_name(name)
    return name


def _anchor_at(loc: Location) -> str | None:
    return next((a for a, at in ANCHORS.items() if at == loc), None)


@memo
def _anchor_chars(loc: Location) -> tuple[dict[str, object], dict[str, object]]:
    """Knuth's characters at the anchor `loc` (chars_at, his own branch, as
    measure compares with) and METAFONT's GF characters, both by glyph name."""
    chars = chars_at(loc)
    gf, _ = reference_at(loc)
    by_name = {glyph_identity(ch.name)[0]: ch for ch in chars.values()}
    gfs = {glyph_identity(ch.name)[0]: gf.chars.get(code) for code, ch in chars.items()}
    return by_name, gfs


def anchor_checks(name: str, locs: list[Location]) -> dict[int, tuple]:
    """By master index, for the masters at `locs` that are anchors where the
    font draws `name`: Knuth's Char of what is drawn there and its GF
    character (or None)."""
    base = measure_name(name)
    out = {}
    for i, loc in enumerate(locs):
        if _anchor_at(loc) is None or drawn_glyph(base, loc) != name:
            continue
        chars, gfs = _anchor_chars(loc)
        if base in chars:
            out[i] = (chars[base], gfs.get(base))
    return out


@memo
def _point_refs(loc: Location) -> dict:
    return PointCache(point_key(loc, _anchor_at(loc))).refs()


def anchor_refs(name: str, checks: Mapping[int, tuple], locs: list[Location]) -> dict[int, AnchorRef]:
    """The AnchorRefs measure's cache keeps for `name` (under measure's name)
    at the masters of `checks`, where it has them."""
    base = measure_name(name)
    return {i: _point_refs(locs[i])[base] for i in checks if base in _point_refs(locs[i])}


def outline(points: GlyphPoints, on: list[list[bool]]) -> InstanceOutline:
    """A master's quantized contours as measure reads the font's glyph
    there: line and quadratic segments (its _Contours pen, from the TrueType
    points by their on-curve flags)."""
    pen = _Contours(None)
    pp = PointToSegmentPen(pen)
    for pts, flags in zip(points, on):
        pp.beginPath()
        for k, (p, f) in enumerate(zip(pts, flags)):
            pp.addPoint((p[0], p[1]), None if not f else ("line" if flags[k - 1] else "qcurve"))
        pp.endPath()
    return InstanceOutline("", -1, 0, pen.contours)


def _glyph_name(cmchar: str) -> str:
    try:
        return glyph_identity(cmchar)[0]
    except KeyError:
        return cmchar


def judge(
    result: GlyphResult, on: list[list[bool]], checks: Mapping[int, tuple], refs: Mapping[int, AnchorRef]
) -> list[str]:
    """The failures of one try: the defects rounding left at each master,
    and at each master of `checks` (anchor_checks) every check of
    anchor_check on that master's quantized outline, with `refs`' AnchorRef."""
    failures = [f"defects left: {n} px at master {i}" for i, n in enumerate(result.left) if n > 0]
    for i, (ch, _) in sorted(checks.items()):
        c = anchor_check(ch, outline(result.masters[i], on), refs[i])
        failures += _check_failures(_glyph_name(c.name), c)
    return failures


def try_tolerance(
    name: str,
    cubic: list[GlyphPoints],
    model: Model,
    upm: int,
    paints: list | None,
    err: float,
    checks: Mapping[int, tuple],
    cache: Path | None,
    refs: Mapping[int, AnchorRef] | None = None,
) -> tuple[GlyphResult, list[str]]:
    """The build's quantize job for one glyph at `err` (cached_convert, the
    refit at variable.REFIT_UNITS) and its failures (judge). `refs`: the
    AnchorRefs at hand (anchor_refs); the others are made here (anchor_ref)."""
    result, _ = cached_convert(name, cubic, model, upm, paints, err, variable.REFIT_UNITS, cache)
    refs = dict(refs or {})
    for i, (ch, gf) in checks.items():
        if i not in refs:
            refs[i] = anchor_ref(ch, gf)
    on = [[p[2] is not None for p in c] for c in result.masters[0]] if result.masters else []
    return result, judge(result, on, checks, refs)


def _try_job(*args) -> tuple[list[str], float]:
    """try_tolerance in a worker: (failures, seconds)."""
    start = time.perf_counter()
    _, failures = try_tolerance(*args)
    return failures, time.perf_counter() - start


# --- the search --------------------------------------------------------------


@dataclass
class Source:
    """A build directory as compile_designspace reads it."""

    path: Path  # the designspace
    names: list[str]  # glyphs with contours, in the default master's order
    locs: list[Location]  # the sources', in order
    model: Model
    upm: int
    cubic: dict[str, list[GlyphPoints]]  # by glyph, every master's contours


LOCATION_SLACK = 1e-4  # the designspace writes a location rounded (cmsl's slant to 6 decimals)


def _master_at(loc: Location, masters: list[Location]) -> Location:
    """The one of `masters` at `loc` within LOCATION_SLACK on every axis."""
    near = [m for m in masters if all(abs(getattr(m, t) - getattr(loc, t)) <= LOCATION_SLACK for t in TAGS)]
    if len(near) != 1:
        raise ValueError(f"{'no master' if not near else 'two masters'} at {location_text(loc)}")
    return near[0]


def read_src(src: Path, masters: list[Location] | None = None) -> Source:
    """The designspace at `src` (a file, or FILE_STEM.designspace in a
    directory) and its UFOs: the cubic contours, the model and units per em
    as the build quantizes them. Each source's location is the one of
    `masters` (default the committed set, place.read_masters) it was
    written from: the designspace rounds them, and generate's cache and
    ANCHORS key them exactly. ValueError if a source has none."""
    path = Path(src)
    if path.is_dir():
        path = path / f"{FILE_STEM}.designspace"
    if masters is None:
        masters = [loc for loc, _ in read_masters(MASTERS)]
    doc = DesignSpaceDocument.fromfile(path)
    fonts = [ufoLib2.Font.open(s.path) for s in doc.sources]
    tags = {a.name: a.tag for a in doc.axes}
    locs = [_master_at(Location(**{tags[k]: v for k, v in s.location.items()}), masters) for s in doc.sources]
    names = [g.name for g in fonts[0] if g.contours]
    return Source(
        path, names, locs, master_model(doc), variable._upm(fonts, UPM),
        {name: [glyph_points(f[name]) for f in fonts] for name in names},
    )  # fmt: skip


def search(
    src: Path,
    workers: int | None = None,
    caps: Mapping[str, tuple[float, str]] | None = None,
    names: Iterable[str] | None = None,
    cache: Path | None = QUANTIZE_CACHE,
    log: list[str] | None = None,
    say: Callable[[str], None] = lambda line: print(line, flush=True),
) -> dict[str, Choice]:
    """Each glyph's Choice (of `names`, default every glyph with contours),
    in rounds: every glyph at CANDIDATES[0] in one pool, those that failed
    at the next, and so on; a glyph is tried only at tolerances not above
    its cap (`caps`). The masters' paint comes from masters_at (generate's
    cache), as the build's. A line per round goes to `log` and `say`."""
    source = read_src(src)
    caps = dict(caps or {})
    wanted = None if names is None else set(names)
    todo = [n for n in source.names if wanted is None or n in wanted]
    masters = masters_at(source.locs, workers)
    chars = [master_glyphs(m) for m in masters]
    checks = {n: anchor_checks(n, source.locs) for n in todo}
    refs = {n: anchor_refs(n, checks[n], source.locs) for n in todo}
    tried: dict[str, dict[float, list[str]]] = {n: {} for n in todo}
    seconds = {n: 0.0 for n in todo}
    open_ = set(todo)
    for tol in CANDIDATES:
        batch = [n for n in todo if n in open_ and caps.get(n, (tol, ""))[0] >= tol]
        batch.sort(key=lambda n: -sum(len(c) for c in source.cubic[n][0]))  # the largest first
        start = time.perf_counter()
        jobs = [
            (_try_job, (n, source.cubic[n], source.model, source.upm,
                        [PaintInk(c[n]) if n in c else None for c in chars], tol, checks[n], cache, refs[n]), {})
            for n in batch
        ]  # fmt: skip
        results = run_parallel(jobs, workers) if jobs else []
        bad = [f"{n}: {r.error}" for n, r in zip(batch, results) if not r.ok]
        if bad:
            raise RuntimeError(f"trying {tol:g}: " + "; ".join(bad))
        for n, r in zip(batch, results):
            tried[n][tol], s = r.value
            seconds[n] += s
            if not tried[n][tol]:
                open_.discard(n)
        passed = sum(1 for n in batch if not tried[n][tol])
        wall = time.perf_counter() - start
        cpu = sum(r.value[1] for r in results)
        line = (f"at {tol:g} units: {passed} of {len(batch)} glyphs pass, "
                f"{wall / 60:.1f} min wall, {cpu / 60:.1f} min in the jobs")  # fmt: skip
        say(line)
        if log is not None:
            log.append(line)
    out = {}
    for n in todo:
        cap, reason = caps.get(n, (None, ""))
        c = choose(n, lambda e, n=n: tried[n][e], cap, reason)
        out[n] = replace(c, seconds=seconds[n])
    return out


def tighten(
    table: Mapping[str, float], results: list[PointResult]
) -> tuple[dict[str, tuple[float, str]], list[str]]:
    """For each glyph failing at a point of `results` (the glyph the font
    draws there, drawn_glyph), a cap one candidate tighter than its
    tolerance in `table` (a glyph it does not name is at FLOOR), with the
    point and the failure as the reason (the first such point, the tightest
    cap); and the failing glyphs at FLOOR already, which cannot be tightened."""
    caps: dict[str, tuple[float, str]] = {}
    stuck: set[str] = set()
    for r in results:
        for failure in r.failures:
            name = drawn_glyph(failure.split(":", 1)[0], r.loc)
            tol = table.get(name, FLOOR)
            if tol == FLOOR:
                stuck.add(name)
                continue
            tighter = TOLERANCE_CHOICES[TOLERANCE_CHOICES.index(tol) + 1]
            where = location_text(r.loc) + (f" ({r.anchor})" if r.anchor else "")
            if name not in caps or tighter < caps[name][0]:
                caps[name] = (tighter, f"{where}: {failure}")
    return caps, sorted(stuck)


# --- the table and the evidence ------------------------------------------------


def write_tolerances(choices: Mapping[str, Choice], path: Path = TOLERANCES) -> None:
    """The table the build reads (committed_tolerances), keys sorted."""
    data = {
        "generated_by": COMMAND,
        "floor": FLOOR,
        "candidates": list(CANDIDATES),
        "refit_units": variable.REFIT_UNITS,
        "glyphs": {n: c.tolerance for n, c in choices.items()},
        "caps": {n: {"tolerance": c.cap[0], "reason": c.cap[1]} for n, c in choices.items() if c.cap},
    }
    write_atomic(Path(path), (json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def committed_caps(path: Path = TOLERANCES) -> dict[str, tuple[float, str]]:
    """The table's caps by glyph, (tolerance, reason), or {} without a table."""
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}
    return {n: (float(c["tolerance"]), c["reason"]) for n, c in data.get("caps", {}).items()}


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def histogram(choices: Mapping[str, Choice]) -> dict[float, int]:
    return {t: sum(1 for c in choices.values() if c.tolerance == t) for t in TOLERANCE_CHOICES}


def search_markdown(choices: Mapping[str, Choice], log: Iterable[str] = ()) -> str:
    """The evidence: the histogram, the rounds (`log`), the caps, and per
    glyph its tolerance, the first failure at each looser one, and seconds."""
    hist = histogram(choices)
    out = [
        "# The cu2qu tolerance per glyph (point reduction, step 2)",
        "",
        f"Generated by `{COMMAND} --src build/place/current` (and `--tighten "
        "build/place/placement.pkl` for the caps, if any); the table it writes is "
        "[sources/designspace/cu2qu.json](../../../../sources/designspace/cu2qu.json).",
        "",
        f"Each glyph is quantized as the build does it (refit at {variable.REFIT_UNITS:g} units, "
        "cu2qu, rounding with its repair) at "
        + ", then ".join(f"{t:g}" for t in CANDIDATES)
        + " units, and the first tolerance at which it passes is kept, else "
        f"{FLOOR:g} (today's build, not judged). A try fails on defects that rounding left at "
        "any master, or on any check of `measure.anchor_check` at a master that is an anchor "
        "where the font draws the glyph. Interior points are judged by the whole-font run "
        "(`place --from-committed --strict`), whose failures `--tighten` turns into caps.",
        "",
        "| tolerance (units) | glyphs |",
        "|---|---|",
        *(f"| {t:g} | {n} |" for t, n in hist.items()),
        "",
    ]
    log = list(log)
    if log:
        out += ["## Rounds", "", *(f"- {line}" for line in log), ""]
    capped = {n: c for n, c in choices.items() if c.cap}
    if capped:
        out += ["## Caps", "", "| glyph | cap (units) | why |", "|---|---|---|"]
        out += [f"| {n} | {c.cap[0]:g} | {_cell(c.cap[1])} |" for n, c in sorted(capped.items())]
        out += [""]
    head = " | ".join(f"at {t:g}" for t in CANDIDATES)
    out += [
        "## By glyph",
        "",
        "The first failure at each tolerance tried (— not tried); seconds are this search's "
        "own, a try read from the quantize cache costing only its judgement.",
        "",
        f"| glyph | tolerance | {head} | seconds |",
        "|---|---|" + "---|" * len(CANDIDATES) + "---|",
    ]
    for n in sorted(choices):
        c = choices[n]
        cells = []
        for t in CANDIDATES:
            if t not in c.tried:
                cells.append("—")
            else:
                cells.append(PASS if not c.tried[t] else _cell(c.tried[t][0]))
        out.append(f"| {n} | {c.tolerance:g} | " + " | ".join(cells) + f" | {c.seconds:.0f} |")
    return "\n".join(out) + "\n"


@dataclass
class _State:
    choices: dict[str, Choice]
    log: list[str] = field(default_factory=list)


def _save_state(state: _State, path: Path = STATE) -> None:
    write_atomic(Path(path), pickle.dumps(state, protocol=4))


def _load_state(path: Path = STATE) -> _State | None:
    try:
        state = pickle.loads(Path(path).read_bytes())
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError):
        return None
    return state if isinstance(state, _State) else None


def _hist_line(choices: Mapping[str, Choice]) -> str:
    return ", ".join(f"{n} at {t:g}" for t, n in histogram(choices).items())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", type=Path, default=SRC, help="a placement's build directory (designspace, cubic UFOs)")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--tighten", type=Path, metavar="PLACEMENT",
                    help="cap the glyphs failing in a whole-font run's placement, search them again")
    args = ap.parse_args(argv)
    caps = committed_caps()
    log: list[str] = []
    start = time.perf_counter()
    if args.tighten:
        pl = load_placement(args.tighten)
        new, stuck = tighten(committed_tolerances(), pl.results)
        if stuck:
            print(f"cannot tighten: {', '.join(stuck)} at {FLOOR:g} units already; failing:", file=sys.stderr)
            for r in pl.results:
                for f in r.failures:
                    if drawn_glyph(f.split(":", 1)[0], r.loc) in stuck:
                        where = location_text(r.loc) + (f" ({r.anchor})" if r.anchor else "")
                        print(f"  {where}: {f}", file=sys.stderr)
            return 1
        if not new:
            print("no failing glyph: nothing to tighten")
            return 0
        for n, cap in new.items():
            if n not in caps or cap[0] < caps[n][0]:
                caps[n] = cap
        state = _load_state()
        log = [*(state.log if state else []), f"--tighten: capped {', '.join(f'{n} at {c[0]:g}' for n, c in sorted(new.items()))}"]
        found = search(args.src, args.workers, caps, names=new if state else None, log=log)
        choices = {**(state.choices if state else {}), **found}
    else:
        choices = search(args.src, args.workers, caps, log=log)
    log.append(f"in all {(time.perf_counter() - start) / 60:.1f} min wall")
    write_tolerances(choices)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(search_markdown(choices, log))
    _save_state(_State(choices, log))
    print(f"tolerances: {_hist_line(choices)}; {TOLERANCES} and {EVIDENCE} written")
    return 0


if __name__ == "__main__":
    # run as the module, so that the pickled state is tools.space.tolerance's
    from tools.space.tolerance import main as _main

    sys.exit(_main())
