"""The register of deliberate departures from Knuth's shapes, and what each does.

Every place where the shipped design is not what Knuth's programs draw is one
`Deviation` below. The anchors' check (spec §2/§4) compares our outlines with
METAFONT running the *shipped* design, Knuth's sources plus these deviations,
so this register and its measurements are where the distance from Knuth's
original is recorded:

    python -m tools.space.deviations   ->  notes/deviations.md
                                           notes/evidence/phase2/deviations/

Each measured deviation is applied alone to Knuth's design (the pixel
constants at zero, every other deviation left out) and compared with Knuth's
design, at the 21 anchors, at the corners of the box (wght 300/800 x wdth
90/125 x opsz 5/24, slnt 0), at slnt -12 at the default, and at one witness
location where the y's bulb loses its cut. The whole shipped design is
compared with Knuth's the same way. Outlines are built by the engine and
rasterised on a window around what changed (`compare`).

Not deviations: the a and 7 switch rules (sources/designspace/rules.json) and
the overlay's `alm_*` branch hooks only select one of Knuth's own branches.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.check.compare import boundary_distance
from tools.check.make_reference import ROOT
from tools.check.raster import units_per_px, winding
from tools.geom.engine import build_outline
from tools.geom.outline import Outline
from tools.mfrun.spy import Char, Item
from tools.space.axes import (
    ANCHORS,
    DEFAULT,
    FLOOR_UNITS,
    HAIRLINE_FLOOR,
    Location,
    params_at,
)
from tools.space.generate import DEVIATIONS, GenerationError, cache_key, chars_at
from tools.space.overlay import BULB_CUT, BULB_NICK

COMMAND = "python -m tools.space.deviations"
NOTE = ROOT / "notes" / "deviations.md"
FIGURES = ROOT / "notes" / "evidence" / "phase2" / "deviations"
DECISIONS = "notes/evidence/phase2/decisions"
PIXEL_ZERO = "pixel-constants-zero"


@dataclass(frozen=True)
class Deviation:
    id: str
    title: str
    change: str  # what changes
    reason: str  # why
    decided: str  # who, when
    evidence: tuple[str, ...]  # paths from the repository root
    code: tuple[str, ...]  # where it lives
    measured: bool  # whether `measure` compares it (an `omit` id of generate)


REGISTER: list[Deviation] = [
    Deviation(
        PIXEL_ZERO,
        "MetaPost-pixel constants at zero",
        "Every constant in Knuth's programs counted in device pixels is removed "
        "('scale' rows of the audit go to 0, its 'drop' floors and ceilings go, "
        "`change_width` is a no-op); 'keep' rows stay. Applied to renamed copies "
        "of Knuth's files in sources/overlay/.",
        "Pixel constants make sense for one raster; in outlines they are "
        "resolution artefacts (Ruling 26).",
        "Phase 1 decision, 2026-12-25",
        ("PLAN.md", "notes/phase1-floor-ceiling.md", "notes/phase2-pixel-constants.md"),
        ("tools/check/pixel_variants.py (PATCHES)", "tools/space/overlay.py"),
        False,
    ),
    Deviation(
        HAIRLINE_FLOOR,
        "Hairline floor: hair# and cap_hair# stay wider than the tiny pen",
        f"`hair#` and `cap_hair#` are held at max(value, tiny# + {FLOOR_UNITS:g} "
        "units at UPM 2000) at every location. `vair#` and `thin_join#` are "
        "left alone.",
        "Past Knuth's range the extrapolated `hair#` and `cap_hair#` reach the "
        "`tiny` pen's breadth and Knuth's own check (`pos`, cmbase.mf:676, "
        "\"bad pos\") stops 5, J and U at wght 300 opsz 5.5-8 and wght 325 opsz "
        "6 (35 grid points in Task 6's scan). These two are the ones that trip "
        "it: `vair#` and `thin_join#` sit at or below `tiny#` at most anchors "
        "and Knuth's programs run. Knuth's own gap for hair# and cap_hair# is "
        "at least 5.5 units at every anchor, so the anchors are untouched and "
        "the floor is continuous.",
        "Jon, 2026-12-26 (keep wght 300, clamp the hairlines that fail; the "
        "parameter list narrowed to the two that fail by the controller's "
        "ruling, 2026-12-26)",
        (f"{DECISIONS}/light-end.png", f"{DECISIONS}/light-clamp.png",
         "notes/evidence/phase2/branches.md"),
        ("tools/space/axes.py (params_at, FLOORED)",),
        True,
    ),  # fmt: skip
    Deviation(
        BULB_CUT,
        "Bulb cut: the ball is always cut where the link's edge meets it",
        "Knuth's `bulb` (cmbase.mf:123-130) cuts the near-circle `path_.r` where "
        "the link's inner edge `path_.l` crosses it. When the edge misses, the "
        "cut now falls where that edge, extended backwards from z$l along the "
        "direction it starts in, meets the circle.",
        "Without a crossing, intersectiontimes gives -1 and the ball degenerates "
        "to a 2-knot half disc with a hole, so the glyph's knot count changes "
        "inside the design space and its masters cannot blend (the y at wght "
        "700, wdth 100, opsz <= 6.9; also the y at wght 800 wdth 90 opsz 5 and "
        "the g at wght 800 wdth 90 opsz 24). With the fix the cut is continuous "
        "and the ball always has 3 knots.",
        "Jon, 2026-12-26",
        (f"{DECISIONS}/y-bulb.png", f"{DECISIONS}/y-cut.png", f"{DECISIONS}/y-patch.png"),
        ("tools/space/overlay.py (bulb_lines, knuth_prelude)",),
        True,
    ),
    Deviation(
        BULB_NICK,
        "Bulb nick: the lens between the ball and the link is filled",
        "One more `filldraw` in `bulb`: the rest of the near-circle from the cut "
        "plus its centre (`subpath(alm_t_,1) of path_.r--z$$$--cycle`), "
        "overlapping the ball and the link rather than abutting them.",
        "Knuth closes the ball with a straight chord from the cut to z$$r; "
        "between that chord and the curved link a thin lens stays unpainted, a "
        "visible nick in the bold fonts (in METAFONT's own bitmaps too). A fill "
        "of exactly the lens would share edges with both neighbours and leave "
        "antialiasing seams in a font that keeps overlaps.",
        "Jon, 2026-12-26",
        (f"{DECISIONS}/y-notch.png", f"{DECISIONS}/y-fixes.png"),
        ("tools/space/overlay.py (bulb_lines, knuth_prelude)",),
        True,
    ),
]

NOT_DEVIATIONS = (
    "The a and 7 switch rules (`sources/designspace/rules.json`, "
    "tools/space/branches.py) and the overlay's `alm_*` branch hooks "
    "(`alm_a_foot`, `alm_arm_flip`) are **not** deviations: they select one of "
    "Knuth's own constructions, each drawn by his code. Where the rule's side "
    "differs from Knuth's test between anchors, that is recorded in "
    "notes/evidence/phase2/branches.md."
)

# `bulb` callers, for the record (Knuth's file:line)
BULB_CALLERS = (
    "cmbase.mf:251 (f_stroke: f and the f ligatures)",
    "romanl.mf:21, 95, 218, 264, 333, 520, 784",
    "romand.mf:57, 97, 100, 164, 208, 317",
    "romanp.mf:26, 27, 97, 118",
    "romanu.mf:262",
    "romspl.mf:36, 71, 114",
)

ALL = "shipped"  # the whole shipped design, against Knuth's
MEASURED = [d.id for d in REGISTER if d.measured]
WITNESS = Location(700, 100, 6, 0)  # the y loses its cut here (y-bulb.png)


def locations() -> list[tuple[str, Location]]:
    """The 21 anchors, the 8 corners, slnt -12 at the default, the witness."""
    locs = list(ANCHORS.items())
    for w in (300, 800):
        for d in (90, 125):
            for s in (5, 24):
                locs.append((f"wght {w} wdth {d} opsz {s}", Location(w, d, s, 0)))
    locs.append(("default, slnt -12", Location(DEFAULT.wght, DEFAULT.wdth, DEFAULT.opsz, -12)))
    locs.append(("y witness: wght 700 wdth 100 opsz 6", WITNESS))
    return locs


def omit_for(dev: str) -> frozenset[str]:
    """The `omit` that applies `dev` alone (ALL: the shipped design)."""
    return frozenset() if dev == ALL else DEVIATIONS - {dev}


KNUTH = DEVIATIONS  # omit them all: Knuth's design, pixel constants at zero


@dataclass(frozen=True)
class Effect:
    deviation: str
    location: str
    code: int
    name: str
    added: float  # units²
    removed: float  # units²
    distance: float  # units: Hausdorff distance between the two boundaries
    knots_before: tuple[int, ...]  # per item, Knuth's
    knots_after: tuple[int, ...]


def _key(it: Item) -> tuple:
    return (it.kind, it.sign, it.cyclic, tuple(it.knots), tuple(it.pen), it.op)


def changed_window(a: Char, b: Char) -> tuple[float, float, float, float] | None:
    """Box, in units, around the items only one of `a` and `b` has (the
    logged ordinals aside); None if they paint the same items."""
    ka = defaultdict(int)
    for it in a.items:
        ka[_key(it)] += 1
    kb = defaultdict(int)
    for it in b.items:
        kb[_key(it)] += 1
    boxes = []
    for ch, mine, theirs in ((a, ka, kb), (b, kb, ka)):
        k = units_per_px(ch)
        for it in ch.items:
            if mine[_key(it)] > theirs.get(_key(it), 0) and it.knots:
                x0, y0, x1, y1 = it.bbox()
                boxes.append((x0 * k, y0 * k, x1 * k, y1 * k))
    if not boxes:
        return None
    b_ = np.array(boxes)
    return b_[:, 0].min(), b_[:, 1].min(), b_[:, 2].max(), b_[:, 3].max()


MARGIN = 40.0  # units around the changed items
MAX_PIXELS = 16e6
MAX_RES = 8.0  # pixels per unit


def compare(
    before: Outline,
    after: Outline,
    window: tuple[float, float, float, float],
    max_pixels: float = MAX_PIXELS,
) -> tuple[float, float, float, np.ndarray, np.ndarray, tuple, float]:
    """(ink added, ink removed in units², boundary distance in units, the two
    rasters, their box, the resolution) on `window` grown by MARGIN."""
    x0, y0, x1, y1 = window
    x0, y0, x1, y1 = x0 - MARGIN, y0 - MARGIN, x1 + MARGIN, y1 + MARGIN
    res = min(MAX_RES, (max_pixels / ((x1 - x0) * (y1 - y0))) ** 0.5)
    box = (int(np.floor(x0 * res)), int(np.floor(y0 * res)),
           int(np.ceil(x1 * res)), int(np.ceil(y1 * res)))  # fmt: skip
    a = winding(before.polygons(), res, box) != 0
    b = winding(after.polygons(), res, box) != 0
    added = float((b & ~a).sum()) / res**2
    removed = float((a & ~b).sum()) / res**2
    dist = boundary_distance(a, b, res) if (a ^ b).any() else 0.0
    return added, removed, dist, a, b, box, res


def _knots(ch: Char) -> tuple[int, ...]:
    return tuple(len(it.knots) for it in ch.items)


# below this much ink (units²) a change is raster noise or invisible: a pair
# is listed only above it, or when Knuth's own pieces change their knots
INK_EPS = 0.5


def _restructured(a: Char, b: Char) -> bool:
    """The same number of pieces with different knot counts (a piece added
    everywhere, as bulb-nick's, is not a change of structure by itself)."""
    return len(a.items) == len(b.items) and _knots(a) != _knots(b)


def _job(args: tuple[str, dict[str, Char]]) -> list[Effect] | str:
    """Every comparison for one (location, code), in a worker: each variant
    against Knuth. Only small numbers come back; an error comes back as text."""
    try:
        return _compare_variants(*args)
    except Exception as e:  # noqa: BLE001 — recorded per job in the note
        return f"{args[0]}, code {next(iter(args[1].values())).code}: {type(e).__name__}: {e}"


def _compare_variants(loc: str, variants: dict[str, Char]) -> list[Effect]:
    knuth = variants.pop("knuth")
    built: dict[int, Outline] = {}

    def outline(ch: Char) -> Outline:
        if id(ch) not in built:
            built[id(ch)] = build_outline(ch)
        return built[id(ch)]

    out = []
    for dev, ch in variants.items():
        window = changed_window(knuth, ch)
        if window is None:
            continue
        added, removed, dist, *_ = compare(outline(knuth), outline(ch), window)
        if added + removed < INK_EPS and not _restructured(knuth, ch):
            continue
        out.append(Effect(dev, loc, ch.code, ch.name, added, removed, dist,
                          _knots(knuth), _knots(ch)))  # fmt: skip
    return out


@dataclass
class Measurement:
    effects: list[Effect]
    failed: dict[tuple[str, str], str]  # (variant, location) -> error
    # code -> distinct per-item knot counts over the locations, per variant
    structures: dict[str, dict[int, set[tuple[int, ...]]]]
    names: dict[int, str]


WORKERS = 12  # of the machine's 14 cores


def _chars(args: tuple[Location, frozenset[str]]) -> dict[int, Char] | str:
    """chars_at in a worker (cached); an error comes back as its text, so
    that one failed run does not stop the pool."""
    loc, omit = args
    try:
        return chars_at(loc, omit=omit)
    except Exception as e:  # noqa: BLE001 — recorded per run in the note
        return f"{type(e).__name__}: {e}" if not isinstance(e, GenerationError) else str(e)


def _run_key(loc: Location, omit: frozenset[str]) -> str:
    """generate.chars_at's cache key for this run."""
    floor = omit & {HAIRLINE_FLOOR}
    return cache_key(params_at(loc, floor), "overlay", {}, omit - floor)


def measure(workers: int = WORKERS) -> Measurement:
    variants = {"knuth": KNUTH, **{d: omit_for(d) for d in [*MEASURED, ALL]}}
    locs = locations()
    # one run per cache key: different (location, omit) pairs can give the
    # same run (the floor binds nowhere near the anchors, so leaving it out
    # changes nothing there). The runs go in parallel, each to its own cache
    # entry (generate._run_dir).
    pairs = {(loc, omit) for _, loc in locs for omit in variants.values()}
    key_of = {pair: _run_key(*pair) for pair in pairs}
    runs = {key: pair for pair, key in sorted(key_of.items(), key=lambda kv: kv[1])}
    with ProcessPoolExecutor(workers) as pool:
        by_key = dict(zip(runs, pool.map(_chars, runs.values())))
        got = {pair: by_key[key] for pair, key in key_of.items()}
        failed, jobs = {}, []
        structures: dict[str, dict[int, set]] = {v: defaultdict(set) for v in variants}
        names: dict[int, str] = {}
        for name, loc in locs:
            by = {v: got[(loc, omit)] for v, omit in variants.items()}
            for v, chars in by.items():
                if isinstance(chars, str):
                    failed[(v, name)] = chars
                else:
                    for code, ch in chars.items():
                        structures[v][code].add(_knots(ch))
                        names.setdefault(code, ch.name)
            if isinstance(by["knuth"], str):
                continue
            for code, ch in by["knuth"].items():
                vs = {"knuth": ch}
                for v, chars in by.items():
                    if v != "knuth" and not isinstance(chars, str) and chars[code] != ch:
                        vs[v] = chars[code]
                if len(vs) > 1:
                    jobs.append((name, vs))
        effects = []
        for (name, vs), res in zip(jobs, pool.map(_job, jobs)):
            if isinstance(res, str):
                failed[("comparison", f"{name} #{next(iter(vs.values())).code}")] = res
            else:
                effects += res
    return Measurement(effects, failed, {v: dict(s) for v, s in structures.items()}, names)


# --- the note ----------------------------------------------------------------


def _glyph(e: Effect) -> str:
    c = chr(e.code) if 32 < e.code < 127 else f"#{e.code}"
    return f"{e.name or c} (`{c}`)" if e.name else f"`{c}`"


def _anchor_names() -> set[str]:
    return set(ANCHORS)


def _panel(args: tuple[str, str, Location, int]) -> tuple | str:
    """A small picture of one glyph's change, in a worker: (RGB image,
    extent) with Knuth's ink grey, added red, removed blue."""
    dev, _, loc, code = args
    try:
        a = chars_at(loc, omit=KNUTH)[code]
        b = chars_at(loc, omit=omit_for(dev))[code]
        window = changed_window(a, b)
        _, _, _, ra, rb, box, res = compare(build_outline(a), build_outline(b), window, 4e5)
    except Exception as e:  # noqa: BLE001 — the panel says so
        return f"{type(e).__name__}: {e}"
    img = np.ones(ra.shape + (3,))
    img[ra & rb] = 0.6
    img[rb & ~ra] = (0.85, 0.1, 0.1)
    img[ra & ~rb] = (0.1, 0.3, 0.9)
    return img, (box[0] / res, box[2] / res, box[1] / res, box[3] / res)


def _figure(dev: str, effects: list[Effect], locs: dict[str, Location], pool) -> Path | None:
    """One panel per affected glyph, at the location where it changes most:
    Knuth's outline in grey, ink added in red, removed in blue."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # per glyph, where it changes most: at an anchor if it changes at one
    # (the shipped design's own fonts), else anywhere
    def rank(e: Effect) -> tuple[bool, float]:
        return (e.location in ANCHORS, e.added + e.removed)

    worst: dict[int, Effect] = {}
    for e in effects:
        if e.code not in worst or rank(e) > rank(worst[e.code]):
            worst[e.code] = e
    if not worst:
        return None
    picks = sorted(worst.values(), key=lambda e: e.code)
    if len(picks) > 48:  # the floor touches nearly everything: show the worst
        picks = sorted(picks, key=lambda e: -(e.added + e.removed))[:48]
        picks.sort(key=lambda e: e.code)
    panels = pool.map(_panel, [(dev, e.location, locs[e.location], e.code) for e in picks])
    cols = min(8, len(picks))
    rows = -(-len(picks) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(max(2.6 * cols, 9), 2.9 * rows + 0.4),
                             squeeze=False)  # fmt: skip
    for ax in axes.flat:
        ax.set_axis_off()
    for ax, e, panel in zip(axes.flat, picks, panels):
        c = chr(e.code) if 32 < e.code < 127 else f"#{e.code}"
        if isinstance(panel, str):
            ax.text(0.5, 0.5, panel[:60], ha="center", va="center", fontsize=6, wrap=True)
        else:
            ax.imshow(panel[0], extent=panel[1])
        ax.set_title(f"{c} at {e.location}\n+{e.added:.0f} −{e.removed:.0f} u², "
                     f"{e.distance:.1f} u", fontsize=7)  # fmt: skip
    fig.suptitle(f"{dev}: each glyph where it changes most (at an anchor if it changes "
                 "at one). Grey: Knuth's ink; red: added; blue: removed", fontsize=10)  # fmt: skip
    fig.tight_layout()
    FIGURES.mkdir(parents=True, exist_ok=True)
    path = FIGURES / f"{dev}.png"
    fig.savefig(path, dpi=90)
    plt.close(fig)
    return path


def _effects_table(effects: list[Effect]) -> list[str]:
    """Per glyph: where it changes, and the most it changes."""
    by: dict[int, list[Effect]] = defaultdict(list)
    for e in effects:
        by[e.code].append(e)
    anchors = _anchor_names()
    lines = [
        "| glyph | anchors changed | other locations changed | max added (u²) | "
        "max removed (u²) | max boundary distance (u) | knots per piece, where they change |",
        "|---|---|---|---|---|---|---|",
    ]
    n_other = len(locations()) - len(anchors)
    for code, es in sorted(by.items()):
        at = [e.location for e in es if e.location in anchors]
        other = [e.location for e in es if e.location not in anchors]
        at = [f"all {len(at)}"] if len(at) == len(anchors) else at
        other = [f"all {n_other}"] if len(other) == n_other else other
        knots = sorted({(e.knots_before, e.knots_after) for e in es
                        if len(e.knots_before) == len(e.knots_after)
                        and e.knots_before != e.knots_after})  # fmt: skip
        ks = "; ".join(f"{b} → {a} at " + ", ".join(
            e.location for e in es if (e.knots_before, e.knots_after) == (b, a))
            for b, a in knots) or "same"  # fmt: skip
        lines.append(
            f"| {_glyph(es[0])} | {', '.join(at) or '—'} | {'; '.join(other) or '—'} | "
            f"{max(e.added for e in es):.1f} | {max(e.removed for e in es):.1f} | "
            f"{max(e.distance for e in es):.1f} | {ks} |"
        )
    return lines


def _location_table(effects: list[Effect], locs: list[str]) -> list[str]:
    by: dict[str, list[Effect]] = defaultdict(list)
    for e in effects:
        by[e.location].append(e)
    lines = [
        "| location | glyphs changed | total added (u²) | total removed (u²) | "
        "max boundary distance (u) | glyphs |",
        "|---|---|---|---|---|---|",
    ]
    for loc in locs:
        es = by.get(loc, [])
        if not es:
            lines.append(f"| {loc} | 0 | 0 | 0 | 0 | — |")
            continue
        glyphs = " ".join(chr(e.code) if 32 < e.code < 127 else f"#{e.code}" for e in es)
        lines.append(
            f"| {loc} | {len(es)} | {sum(e.added for e in es):.1f} | "
            f"{sum(e.removed for e in es):.1f} | {max(e.distance for e in es):.1f} | "
            f"`{glyphs}` |"
        )
    return lines


def markdown(m: Measurement, figures: dict[str, Path | None]) -> str:
    locs = locations()
    loc_names = [n for n, _ in locs]
    out = [
        "# Departures from Knuth's shapes",
        "",
        f"Generated by `{COMMAND}` from the register in `tools/space/deviations.py`; "
        "do not edit. Jon reviews this page at the end of the work.",
        "",
        "The anchors are exact in this sense: our outlines reproduce METAFONT running "
        "the *shipped* design, Knuth's sources plus the deviations below "
        "(tools.space.generate.reference_at, tools.check.phase1). How far the shipped "
        "design is from Knuth's original is what this page measures.",
        "",
        NOT_DEVIATIONS,
        "",
        "## The register",
        "",
        "| id | deviation | decided | evidence | code |",
        "|---|---|---|---|---|",
    ]
    for d in REGISTER:
        ev = ", ".join(f"[{Path(p).name}]({_rel(p)})" for p in d.evidence)
        out.append(f"| `{d.id}` | {d.title} | {d.decided} | {ev} | {'; '.join(d.code)} |")
    out += [
        "",
        "## How the effects are measured",
        "",
        "Each measured deviation is applied alone to Knuth's design (pixel constants at "
        "zero, every other deviation left out: `chars_at(loc, omit=...)`) and compared "
        "with Knuth's design; the last section compares the whole shipped design. "
        "Locations: the 21 anchors, the box's corners (wght 300/800 × wdth 90/125 × "
        "opsz 5/24, slnt 0), slnt −12 at the default, and one witness, wght 700 wdth "
        "100 opsz 6, where Knuth's y loses its cut. Outlines come from the engine "
        "(build_outline) and are rasterised (up to 8 px per unit) on a window 40 units "
        "around the paint items that differ. *Added* and *removed* are ink areas in "
        "font units² (UPM 2000); the boundary distance is the Hausdorff distance "
        "between the two outlines' boundaries. A (glyph, location) pair is listed when "
        f"its ink changes by at least {INK_EPS:g} u² or Knuth's own pieces change their knot "
        "counts; bulb-nick's extra piece, painted at every location, is not counted by "
        "itself. Every comparison runs in a pool of worker processes, and outlines are built "
        "only for glyphs whose logged paint differs.",
        "",
    ]
    if m.failed:
        out += ["Runs that failed (the variant could not be generated there):", ""]
        out += [f"- {v} at {loc}: {err}" for (v, loc), err in sorted(m.failed.items())]
        out.append("")
    for d in REGISTER:
        out += [f"## `{d.id}`: {d.title}", "", f"**What changes.** {d.change}", "",
                f"**Why.** {d.reason}", "", f"**Decided.** {d.decided}", "",
                f"**Code.** {'; '.join(d.code)}", "",
                "**Evidence.** " + ", ".join(f"[{p}]({_rel(p)})" for p in d.evidence), ""]  # fmt: skip
        if d.id == BULB_CUT:
            out += ["`bulb` is a cmbase macro, so the fix (and the nick fill) reaches "
                    "every caller: " + "; ".join(BULB_CALLERS) + ".", ""]  # fmt: skip
        if not d.measured:
            out += ["Not measured here: it is the base every other comparison starts "
                    "from (see the evidence).", ""]  # fmt: skip
            continue
        out += _section(d.id, m, figures.get(d.id), loc_names)
    out += [f"## The shipped design against Knuth's", "",
            "All deviations together.", ""]  # fmt: skip
    out += _section(ALL, m, figures.get(ALL), loc_names)
    out += _structure_section(m)
    return "\n".join(out) + "\n"


def _rel(path: str) -> str:
    """A repository path as a link from notes/."""
    return path.removeprefix("notes/") if path.startswith("notes/") else f"../{path}"


def _section(dev: str, m: Measurement, fig: Path | None, loc_names: list[str]) -> list[str]:
    es = [e for e in m.effects if e.deviation == dev]
    anchors = sorted({e.location for e in es} & _anchor_names(), key=loc_names.index)
    glyphs = sorted({e.code for e in es})
    removed = max((e.removed for e in es), default=0.0)
    out = [
        f"**Measured.** {len(glyphs)} glyphs change at {len({e.location for e in es})} of "
        f"{len(loc_names)} locations; anchors changed: {', '.join(anchors) or 'none'}. "
        f"Largest ink added {max((e.added for e in es), default=0):.1f} u², largest "
        f"removed {removed:.1f} u², largest boundary distance "
        f"{max((e.distance for e in es), default=0):.1f} u.",
        "",
    ]
    if fig is not None:
        out += [f"![{dev}]({fig.relative_to(NOTE.parent)})", ""]
    if es:
        out += ["By location:", "", *_location_table(es, loc_names), "",
                "By glyph:", "", *_effects_table(es), ""]  # fmt: skip
    return out


def _structure_section(m: Measurement) -> list[str]:
    out = [
        "## Knot counts over the measured locations",
        "",
        "Glyphs whose per-item knot counts are not the same at every measured location "
        "(a glyph that cannot blend there without a switch rule). The a and the 7 run "
        "unforced here, so they show Knuth's own branch changes.",
        "",
        "| glyph | Knuth's design: distinct structures | shipped: distinct structures |",
        "|---|---|---|",
    ]
    k, s = m.structures.get("knuth", {}), m.structures.get(ALL, {})
    for code in sorted(set(k) | set(s)):
        nk, ns = len(k.get(code, ())), len(s.get(code, ()))
        if nk > 1 or ns > 1:
            c = chr(code) if 32 < code < 127 else f"#{code}"
            out.append(f"| {m.names.get(code, '')} (`{c}`) | {nk} | {ns} |")
    return out + [""]


def main() -> int:
    m = measure()
    locs = dict(locations())
    with ProcessPoolExecutor(WORKERS) as pool:
        figures = {d: _figure(d, [e for e in m.effects if e.deviation == d], locs, pool)
                   for d in [*MEASURED, ALL]}  # fmt: skip
    NOTE.write_text(markdown(m, figures))
    print(f"wrote {NOTE}")
    for p in figures.values():
        if p:
            print(f"wrote {p}")
    for d in [*MEASURED, ALL]:
        es = [e for e in m.effects if e.deviation == d]
        print(f"{d}: {len({e.code for e in es})} glyphs, {len(es)} (glyph, location) pairs, "
              f"max removed {max((e.removed for e in es), default=0):.1f} u²")  # fmt: skip
    print(f"failed runs: {len(m.failed)}")
    for (variant, where), err in sorted(m.failed.items()):
        print(f"  {variant} at {where}: {err}", file=sys.stderr)
    return 1 if m.failed else 0


if __name__ == "__main__":
    sys.exit(main())
