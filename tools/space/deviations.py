"""The register of deliberate departures from Knuth's shapes, and what each does.

Every place where the shipped design is not what Knuth's programs draw is one
`Deviation` below. The anchors' check (spec §2/§4) compares our outlines with
METAFONT running the *shipped* design, Knuth's sources plus these deviations,
so this register and its measurements are where the distance from Knuth's
original is recorded:

    python -m tools.space.deviations   ->  notes/deviations.md
                                           notes/evidence/phase2/deviations/
    python -m tools.space.deviations probe-floor
                                       ->  .../deviations/overshoot-floor-probe.md
    python -m tools.space.deviations probe-apex
                                       ->  .../deviations/apex-floor-probe.md

Each measured deviation is applied alone to Knuth's design (the pixel
constants at zero, every other deviation left out) and compared with Knuth's
design, at the 21 anchors, at the corners of the box (wght 300/800 x wdth
80/135 x opsz 5/24, slnt 0), at slnt -12 at the default, and at one witness
location where the y's bulb loses its cut. The whole shipped design is
compared with Knuth's the same way. Outlines are built by the engine and
rasterised on a window around what changed (`compare`).

Not deviations: the a and 7 switch rules (sources/designspace/rules.json) and
the overlay's `cpm_*` branch hooks only select one of Knuth's own branches.
"""

from __future__ import annotations

import math
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.check.compare import boundary_distance
from tools.check.make_reference import ROOT
from tools.check.raster import UPM, units_per_px, winding
from tools.geom.engine import build_outline
from tools.geom.outline import Outline
from tools.mfrun.spy import Char, Item
from tools.space.axes import (
    ANCHORS,
    APEX_FLOOR,
    APEX_FLOOR_UNITS,
    AXES,
    DEFAULT,
    FLOOR_UNITS,
    FLOORED,
    HAIRLINE_FLOOR,
    OVERSHOOT_FLOOR,
    OVERSHOOT_FLOOR_UNITS,
    PARAM_DEVIATIONS,
    SLNT_SL,
    Location,
    apex_zero_wght,
    params_at,
)
from tools.space.generate import DEVIATIONS, GenerationError, cache_key, chars_at
from tools.space.overlay import BULB_CUT, BULB_NICK

COMMAND = "python -m tools.space.deviations"
NOTE = ROOT / "notes" / "deviations.md"
FIGURES = ROOT / "notes" / "evidence" / "phase2" / "deviations"
DECISIONS = "notes/evidence/phase2/decisions"
PIXEL_ZERO = "pixel-constants-zero"


def _units(n: float) -> str:
    return f"{n:g} unit" + ("" if n == 1 else "s")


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
        OVERSHOOT_FLOOR,
        f"Overshoot floor: o# is at least {_units(OVERSHOOT_FLOOR_UNITS)}",
        f"`o#` is held at max(value, {_units(OVERSHOOT_FLOOR_UNITS)}) at every "
        "location. Nothing derived from it is touched otherwise (`o` and `oo` "
        "follow it, cmbase.mf:529, 535); `apex_o#`, a parameter of its own, has "
        f"its own floor (`{APEX_FLOOR}`).",
        "Task 7 found that `o#` extrapolates below 0 at the heavy, large corner "
        "(wght >= about 730 at opsz 24; -4.7 units at wght 800 opsz 24, at every "
        "wdth). Some "
        "sloped serifs drop by `min(oo, serif_drop)`: the lower right serif of d "
        "and u (romanl.mf:138, 634) and the i's serif in fi and ffi (romlig.mf:66, "
        "126). There the drop falls to <= 0 and `if drop>0` (cmbase.mf:71, 83) "
        "skips the erase of the excess, so fi, ffi, d and u lose a paint item at "
        "those corners and no structure plan keeps them compatible (`make_plan` "
        "raises PlanError). `o#` is at least 22 units at every anchor, so the "
        "anchors are untouched and the floor is continuous. The floor is not 0: "
        "at `o#` = 0 the restored erase has no height (`oo` is `eps`) and cuts "
        "nothing, and the structure plan still sees a cut there in the other "
        "masters and none here (`PlanError: cuts differently`). Every positive "
        "floor tried (0.1, 1 and 8 units: overshoot-floor-probe.md, from "
        f"`{COMMAND} probe-floor`) planned the four glyphs compatibly across "
        "Task 7's 20 masters; 1 unit is the smallest with margin. Its ink is "
        "small: round strokes and those serifs come back to about the baseline "
        "and x height (about 2.8 units at wght 800 opsz 24) instead of falling "
        "short, and the erase trims half a unit.",
        "controller, 2026-12-27; floor 1 unit (not 0), controller, 2026-12-28; "
        "confirmed by Jon, 2026-12-28",
        ("notes/evidence/phase2/deviations/overshoot-floor.png",
         "notes/evidence/phase2/deviations/overshoot-floor-probe.md"),
        ("tools/space/axes.py (params_at, OVERSHOOT_FLOOR, OVERSHOOT_FLOOR_UNITS)",),
        True,
    ),
    Deviation(
        APEX_FLOOR,
        f"Apex floor: apex_o# is at least {_units(APEX_FLOOR_UNITS)}",
        f"`apex_o#` is held at max(value, {_units(APEX_FLOOR_UNITS)}) at every "
        "location; `apex_o` and `apex_oo` follow it (cmbase.mf:529, 536). Its users "
        "are Delta and Lambda (greeku.mf:30, 75), the ring accent (accent.mf:92), 4 "
        "(romand.mf:124), A, V and W (romanu.mf:19, 575, 605) and v and w "
        "(romanl.mf:645, 675).",
        "Knuth's `apex_o#` extrapolates below 0 at the heavy, large corner (from "
        f"about wght {apex_zero_wght(24):.0f} at opsz 24 and {apex_zero_wght(20):.0f} at "
        "opsz 20; never at opsz 17.28 or below). There the A's apex falls below the cap height "
        "(-4.7 units at wght 700, -16.2 units at wght 800) and the V's point stops "
        "above the baseline (3.1 and 10.8 units). The floor puts both exactly on "
        "their lines. It changes nothing at opsz 10, and nothing at the anchors, "
        "where `apex_o#` is >= 0. All nine glyphs stay plannable across Task 7's "
        f"masters, which straddle the clamp (apex-floor-probe.md, from `{COMMAND} "
        "probe-apex`).",
        "Jon, 2026-12-28",
        (f"{DECISIONS}/review-apex-weights.png",
         "notes/evidence/phase2/deviations/apex-floor.png",
         "notes/evidence/phase2/deviations/apex-floor-probe.md"),
        ("tools/space/axes.py (params_at, APEX_FLOOR, APEX_FLOOR_UNITS)",),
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
        "plus its centre (`subpath(cpm_t_,1) of path_.r--z$$$--cycle`), "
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

@dataclass(frozen=True)
class Addition:
    """Something the font has and Knuth's fonts do not: no shape of his
    changes, so there is nothing to measure against."""

    id: str
    title: str
    change: str  # what is added
    reason: str  # why
    decided: str  # who, when
    code: tuple[str, ...]  # where it lives


ADDITIONS: list[Addition] = [
    Addition(
        "space",
        "Space and no-break space",
        "`space` (U+0020) and `uni00A0` (U+00A0): no contours, an advance of 500 "
        "units at UPM 2000 (1/4 em) at every location.",
        "Knuth's fonts have no space glyph (TeX sets the space between words as "
        "glue). His `space#` (font_normal_space, `6u#+2letter_fit#`, roman.mf:33) "
        "would be about 667 units at 10 pt; the tighter 1/4 em was chosen.",
        "Jon, 2026-12-28",
        ("tools/build/glyphs.py (SPACES)", "tools/build/ufo.py (SPACE_ADVANCE, write_ufo)"),
    ),
    Addition(
        "straight-quotes",
        "Straight single and double quotes",
        "`quotesingle` (U+0027) and `quotedbl` (U+0022): Knuth's own programs "
        "\"Straight single quote\" (romsub.mf:18-27) and \"Straight double "
        "quotes\" (sym.mf:406-422), with the roman parameters, copied into "
        "sources/overlay/cpmquote.mf at codes 128 and 129 and input by "
        "cpmroman.mf:25 when ligs>1. The double quote's `x3-x1=spread+2` is a "
        "pixel constant and is zeroed to `spread+0`, as every one is under "
        f"`{PIXEL_ZERO}`. Their METAFONT reference is Knuth's romsub.mf at "
        "ligs=0 with the same parameters, and they are held to the same "
        "tolerances as every other glyph.",
        "Knuth draws the straight quotes only in his fonts without "
        "f-ligatures (ligs<=1 at code 0o15; ligs=0 at 0o42), in the slots the "
        "ligatures take otherwise; the text fonts have none, and TeX never "
        "needed them. A font for browser text needs U+0027 and U+0022, drawn "
        "by Knuth rather than mapped to the curly quotes.",
        "Jon, 2026-12-30 (draw real straight quotes)",
        ("tools/space/overlay.py (quote_text)", "tools/build/glyphs.py"),
    ),
]


def additions_section() -> list[str]:
    out = [
        "## Additions",
        "",
        "What the font has and Knuth's fonts do not. No shape of his changes.",
        "",
    ]
    for a in ADDITIONS:
        out += [f"### `{a.id}`: {a.title}", "", f"**What is added.** {a.change}", "",
                f"**Why.** {a.reason}", "", f"**Decided.** {a.decided}", "",
                f"**Code.** {'; '.join(a.code)}", ""]  # fmt: skip
    return out


@dataclass(frozen=True)
class BuildDeviation:
    """A departure made when the font is built, after the engine drew
    Knuth's shapes: the reference the anchors are held to does not change,
    so it is measured by the build's own records (tools.check.point_steps)
    rather than by `measure`. Not an `omit` id of generate."""

    id: str
    title: str
    change: str  # what changes
    reason: str  # why
    decided: str  # who, when
    evidence: tuple[str, ...]  # paths from the repository root
    code: tuple[str, ...]  # where it lives
    steps: tuple[str, str]  # the point_steps records whose difference is its effect


BUILD_DEVIATIONS: list[BuildDeviation] = [
    BuildDeviation(
        "refit-cubics",
        "Runs of cubics refitted as one",
        "Before cu2qu, consecutive cubics become one cubic with the run's end points "
        "and tangents wherever it lies within 0.25 units (UPM 2000) of the run in every "
        "master.",
        "Fewer, longer segments (the spike's idea 6). 0.25 units is an eighth of the "
        "anchors' 2.",
        "Jon, 2026-12-30, the approved spec",
        ("notes/phase3-point-reduction.md", "notes/evidence/phase3/point-reduction/steps.md"),
        ("tools/build/refit.py", "tools/build/variable.py (REFIT_UNITS)"),
        ("baseline", "refit"),
    ),
    BuildDeviation(
        "cu2qu-per-glyph",
        "cu2qu tolerance per glyph",
        "Each glyph's cubics go to quadratics within its own tolerance, 1, 0.5 or 0.25 "
        "units (UPM 2000), the loosest at which it passes every check. It was 0.25 for "
        "every glyph.",
        "The spike's idea 5, with \"not above 1: at 2 the repair strains\", from the spec.",
        "Jon, 2026-12-30, the approved spec",
        ("notes/phase3-point-reduction.md", "notes/evidence/phase3/point-reduction/tolerance-search.md",
         "notes/evidence/phase3/point-reduction/steps.md"),
        ("sources/designspace/cu2qu.json", "tools/space/tolerance.py",
         "tools/build/variable.py (committed_tolerances)"),
        ("refit", "tolerance"),
    ),
]


def build_section(steps_dir: Path | None = None) -> list[str]:
    """"## Build-stage departures": each BUILD_DEVIATIONS entry, with its
    measured effect (point_steps.effect_text of its two records in
    `steps_dir`, default point_steps.STEP_DIR), or "not measured yet" while
    a record is missing."""
    from tools.check.point_steps import STEP_DIR, effect_text, load_steps

    records = load_steps(STEP_DIR if steps_dir is None else steps_dir)
    out = [
        "## Build-stage departures",
        "",
        "Made when the font is built, after the engine drew the shipped design: the "
        "reference the anchors are held to is unchanged, and the anchors' check measures "
        "the built font against it. Each effect is the difference of two step records "
        "(`tools/check/point_steps.py`; the records are in "
        f"[steps/]({_rel('notes/evidence/phase3/point-reduction/steps')})).",
        "",
    ]
    for d in BUILD_DEVIATIONS:
        before, after = d.steps
        if before in records and after in records:
            effect = effect_text(records[before], records[after])
            effect = effect[0].lower() + effect[1:]  # a sentence's start, after the colon
        else:
            missing = [s for s in d.steps if s not in records]
            effect = f"not measured yet (no `{'`, `'.join(missing)}` record)."
        out += [f"### `{d.id}`: {d.title}", "", f"**What changes.** {d.change}", "",
                f"**Why.** {d.reason}", "", f"**Decided.** {d.decided}", "",
                f"**Code.** {'; '.join(d.code)}", "",
                "**Evidence.** " + ", ".join(f"[{p}]({_rel(p)})" for p in d.evidence), "",
                f"**Measured effect.** From `{before}` to `{after}`: {effect}", ""]  # fmt: skip
    return out


NOT_DEVIATIONS = (
    "The a and 7 switch rules (`sources/designspace/rules.json`, "
    "tools/space/branches.py) and the overlay's `cpm_*` branch hooks "
    "(`cpm_a_foot`, `cpm_arm_flip`) are **not** deviations: they select one of "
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
    for w in AXES["wght"]:
        for d in AXES["wdth"]:
            for s in AXES["opsz"]:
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
    floor = omit & PARAM_DEVIATIONS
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


# --- the watch list: parameters that change sign away from the anchors ------

# the box's 16 corners, and the corners of Knuth's own range (the anchors' box)
WATCH_CORNERS = [
    Location(w, d, s, sl)
    for w in AXES["wght"] for d in AXES["wdth"] for s in AXES["opsz"] for sl in AXES["slnt"]
]  # fmt: skip
KNUTH_RANGE = [
    Location(w, d, s, sl)
    for w in (400, 700) for d in (100, 115) for s in (5, 17.28) for sl in (0, SLNT_SL)
]  # fmt: skip
FLOORED_BY = {k: d for k, d in {"o#": OVERSHOOT_FLOOR, "apex_o#": APEX_FLOOR,
                                **dict.fromkeys(FLOORED, HAIRLINE_FLOOR)}
              .items() if d in PARAM_DEVIATIONS}  # fmt: skip
# floored and settled: off the watch list while the floor ships
UNWATCHED = {"apex_o#": APEX_FLOOR}
# what a parameter's new sign probably does (read from Knuth's sources; untested)
WATCH_EFFECTS = {
    "o#": "`oo` <= 0, so the sloped serifs that drop by `min(oo, serif_drop)` skip "
    "their erase (`if drop>0`, cmbase.mf:71, 83) in d, u, fi, ffi; round strokes "
    "fall short of the baseline and x height instead of overshooting",
    "apex_o#": "the apexes of A, Delta, Lambda and 4 sit below the cap and figure "
    "heights (`h+apex_o+apex_oo`, romanu.mf:19, greeku.mf:30, 75, romand.mf:124), the "
    "points of v and w above the baseline (`-apex_oo`, romanl.mf:645, 675), and the "
    "ring accent moves (accent.mf:92); plain arithmetic, no guard",
    "apex_corr#": "the flat between the diagonals at the apex of A, Delta, Lambda, 4, "
    "v, w, y goes negative, so the diagonals' edges pass each other (`x3r=x2r+apex_corr`, "
    "romanu.mf:19; `x2l+apex_corr=x3l`, romanl.mf:645, 674); it also enters `diag_ratio` "
    "and the y's branch test `if alpha1<alpha2` (romanl.mf:766-768), which may flip",
    "width_adj#": "E, F, Gamma and the other `-width_adj#` capitals get wider, the "
    "`+width_adj#` ones narrower (beginchar widths, romanu.mf:122, 148; greeku.mf); "
    "plain arithmetic, no guard",
    "stem_corr#": "a fraction of a unit (stems shaved by `-stem_corr` thicken that "
    "much); the `max(tiny.breadth, ...)` guards (romanl.mf:349-352) don't bind",
}


@dataclass(frozen=True)
class Watch:
    param: str
    anchor_signs: tuple[float, ...]
    anchor_min: float  # units
    anchor_max: float
    flips: tuple[Location, ...]  # corners where the sign is none of the anchors'
    extreme: tuple[Location, float]  # the farthest from the anchors' sign, units
    floored_by: str | None
    effect: str


def watch_list() -> list[Watch]:
    """Every numeric parameter whose sign at a corner of the box or of Knuth's
    range is none of its signs at the 21 anchors, from Knuth's extrapolated
    values (the floors left out); UNWATCHED's are dropped."""

    def nums(loc: Location) -> dict[str, float]:
        return {k: v for k, v in params_at(loc, PARAM_DEVIATIONS).values.items()
                if isinstance(v, float)}  # fmt: skip

    anchors = [nums(loc) for loc in ANCHORS.values()]
    corners = [(loc, nums(loc)) for loc in WATCH_CORNERS + KNUTH_RANGE]
    out = []
    for k in anchors[0]:
        if UNWATCHED.get(k) in PARAM_DEVIATIONS:
            continue
        signs = tuple(sorted({float(np.sign(a[k])) for a in anchors}))
        flips = [(loc, v[k]) for loc, v in corners if np.sign(v[k]) not in signs]
        if not flips:
            continue
        extreme = max(flips, key=lambda f: (abs(f[1]), f[0].slnt))  # slnt 0 on a tie
        out.append(Watch(k, signs, min(a[k] for a in anchors) * UPM,
                         max(a[k] for a in anchors) * UPM, tuple(loc for loc, _ in flips),
                         (extreme[0], extreme[1] * UPM), FLOORED_BY.get(k),
                         WATCH_EFFECTS.get(k, "not yet looked at")))  # fmt: skip
    return out


def _box_text() -> str:
    """The box's corners in words: wght 300/800 × wdth 80/135 × opsz 5/24."""
    return " × ".join(f"{t} {lo:g}/{hi:g}" for t, (lo, hi) in AXES.items() if t != "slnt")


def _where(loc: Location) -> str:
    return f"wght {loc.wght:g} wdth {loc.wdth:g} opsz {loc.opsz:g} slnt {loc.slnt:g}"


def _watch_section() -> list[str]:
    out = [
        "## Watch list (not deviations)",
        "",
        f"Numeric parameters whose sign at some corner of the box ({_box_text()} × "
        "slnt 0/−12) or of Knuth's own range (wght 400/700 × wdth "
        "100/115 × opsz 5/17.28 × slnt 0/cmsl's) is none of their signs at the 21 "
        "anchors, from Knuth's extrapolated values (the floors left out). `o#` is "
        "floored; the others are listed with what they probably do, not fixed. "
        f"`apex_o#` also changes sign, and is floored (`{APEX_FLOOR}`) and not listed. "
        "Parameters whose sign already varies over the anchors (`letter_fit#`, "
        "`math_spread`) are not listed; `hair#` and `cap_hair#` keep their sign (their "
        "floor is the `tiny` pen, not 0).",
        "",
        "| parameter | signs at the anchors | anchor range (u) | corners where it flips | "
        "farthest (u) | floored | likely effect |",
        "|---|---|---|---|---|---|---|",
    ]
    sign = {-1.0: "−", 0.0: "0", 1.0: "+"}
    for w in watch_list():
        loc, v = w.extreme
        n_box = sum(f in WATCH_CORNERS for f in w.flips)
        n_knuth = len(w.flips) - n_box
        where = f"{n_box} of {len(WATCH_CORNERS)} box corners" + (
            f", {n_knuth} of Knuth's range" if n_knuth else "")
        out.append(
            f"| `{w.param}` | {' '.join(sign[s] for s in w.anchor_signs)} | "
            f"{w.anchor_min:.1f} to {w.anchor_max:.1f} | {where} | {v:.1f} at {_where(loc)} | "
            f"{f'`{w.floored_by}`' if w.floored_by else 'no'} | {w.effect} |"
        )
    return out + [""]


# --- the note ----------------------------------------------------------------


def _name(code: int) -> str:
    return {0o13: "ff", 0o14: "fi", 0o15: "fl", 0o16: "ffi", 0o17: "ffl"}.get(
        code, chr(code) if 32 < code < 127 else f"#{code}")


def _glyph(e: Effect) -> str:
    c = chr(e.code) if 32 < e.code < 127 else f"#{e.code}"
    return f"{e.name or c} (`{c}`)" if e.name else f"`{c}`"


def _anchor_names() -> set[str]:
    return set(ANCHORS)


def new_erase_window(a: Char, b: Char) -> tuple[float, float, float, float] | None:
    """Box, in units, around the erases `b` paints that `a` has no
    counterpart for (each of a's erases takes b's nearest, by box); None if
    there are none."""

    def boxes(ch: Char) -> list[tuple[float, ...]]:
        k = units_per_px(ch)
        return [tuple(v * k for v in it.bbox()) for it in ch.items if it.op == "erase"]

    new = boxes(b)
    for x in boxes(a):
        if new:
            new.remove(min(new, key=lambda y: max(abs(u - v) for u, v in zip(x, y))))
    if not new:
        return None
    b_ = np.array(new)
    return b_[:, 0].min(), b_[:, 1].min(), b_[:, 2].max(), b_[:, 3].max()


ZOOM_PAD = 60.0  # units around a close-up's erase, besides MARGIN


def _panel(args: tuple[str, str, Location, int, bool]) -> tuple | str:
    """A small picture of one glyph's change, in a worker: (RGB image,
    extent) with Knuth's ink grey, added red, removed blue. `zoom`: only
    around the erases the deviation adds."""
    dev, _, loc, code, zoom = args
    try:
        a = chars_at(loc, omit=KNUTH)[code]
        b = chars_at(loc, omit=omit_for(dev))[code]
        near = new_erase_window(a, b) if zoom else None
        if near is None:
            window, pixels = changed_window(a, b), 4e5
        else:  # a close-up, finer
            x0, y0, x1, y1 = near
            window, pixels = (x0 - ZOOM_PAD, y0 - ZOOM_PAD, x1 + ZOOM_PAD, y1 + ZOOM_PAD), 3e6
        _, _, _, ra, rb, box, res = compare(build_outline(a), build_outline(b), window, pixels)
    except Exception as e:  # noqa: BLE001 — the panel says so
        return f"{type(e).__name__}: {e}"
    img = np.ones(ra.shape + (3,))
    img[ra & rb] = 0.6
    img[rb & ~ra] = (0.85, 0.1, 0.1)
    img[ra & ~rb] = (0.1, 0.3, 0.9)
    return img, (box[0] / res, box[2] / res, box[1] / res, box[3] / res)


# a deviation's figure opens with these glyphs at this location (then the
# rest, each where it changes most)
FOCUS: dict[str, tuple[str, tuple[int, ...]]] = {
    OVERSHOOT_FLOOR: (f"wght 800 wdth {AXES['wdth'][1]:g} opsz 24", (0o14, ord("d"), ord("u"))),  # fi, d, u
}


def _figure(dev: str, effects: list[Effect], locs: dict[str, Location], pool) -> Path | None:
    """One panel per affected glyph, at the location where it changes most
    (FOCUS's glyphs first, at its location): Knuth's outline in grey, ink
    added in red, removed in blue."""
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
    if dev in FOCUS:
        where, codes = FOCUS[dev]
        at = {e.code: e for e in effects if e.location == where and e.code in codes}
        missing = [c for c in codes if c not in at]
        if missing:
            raise ValueError(f"{dev}: no change at {where} for codes {missing}")
        picks = [at[c] for c in codes] + [e for e in picks if e.code not in codes]
    zoom = set(FOCUS[dev][1]) if dev in FOCUS else set()
    panels = pool.map(_panel, [(dev, e.location, locs[e.location], e.code, e.code in zoom)
                               for e in picks])  # fmt: skip
    cols = min(8, len(picks))
    rows = -(-len(picks) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(max(2.6 * cols, 9), 2.9 * rows + 0.4),
                             squeeze=False)  # fmt: skip
    for ax in axes.flat:
        ax.set_axis_off()
    for ax, e, panel in zip(axes.flat, picks, panels):
        c = _name(e.code)
        if isinstance(panel, str):
            ax.text(0.5, 0.5, panel[:60], ha="center", va="center", fontsize=6, wrap=True)
        else:
            ax.imshow(panel[0], extent=panel[1])
        where, of = ("close-up at the restored erase", " (whole glyph)") if e.code in zoom \
            else (f"at {e.location}", "")  # fmt: skip
        ax.set_title(f"{c} {where}\n+{e.added:.0f} −{e.removed:.0f} u²{of}, "
                     f"{e.distance:.1f} u", fontsize=7)  # fmt: skip
    first = (f"{', '.join(_name(c) for c in FOCUS[dev][1])} at {FOCUS[dev][0]} around the "
             "erase it restores, then " if dev in FOCUS else "")  # fmt: skip
    fig.suptitle(f"{dev}: {first}each glyph where it changes most (at an anchor if it "
                 "changes at one). Grey: Knuth's ink; red: added; blue: removed",
                 fontsize=10)  # fmt: skip
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.6 / fig.get_figheight()))  # the title's band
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
    out += ["", *additions_section()]
    out += build_section()
    out += [
        "## How the effects are measured",
        "",
        "Each measured deviation is applied alone to Knuth's design (pixel constants at "
        "zero, every other deviation left out: `chars_at(loc, omit=...)`) and compared "
        "with Knuth's design; the last section compares the whole shipped design. "
        f"Locations: the 21 anchors, the box's corners ({_box_text()}, slnt 0), "
        "slnt −12 at the default, and one witness, wght 700 wdth "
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
    out += _watch_section()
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


# --- the overshoot floor's probe ----------------------------------------------

PROBE = FIGURES / "overshoot-floor-probe.md"
PROBE_FLOORS = (0.0, 0.1, 1.0, 8.0)  # units at UPM
PROBE_GLYPHS = (0o14, 0o16, ord("d"), ord("u"))  # fi, ffi, d, u
# Task 7's 20 masters (tests/test_plan.py: FOUR + CORNERS); the first is the default
PROBE_MASTERS = (
    (400, 100, 10, 0), (700, 100, 10, 0), (400, 100, 5, 0), (400, 100, 24, 0),
    *[(w, d, s, sl) for w in AXES["wght"] for d in AXES["wdth"] for s in AXES["opsz"]
      for sl in (0, -12)],
)  # fmt: skip


def probe_box() -> str:
    """The axis box PROBE_MASTERS' corners are taken from (AXES when the probe
    runs), as the probe notes name it: a note measured on another box says so."""
    return ", ".join(f"{t} {_num_text(AXES[t][0])} to {_num_text(AXES[t][1])}" for t in ("wght", "wdth", "opsz", "slnt"))


def _num_text(v: float) -> str:
    return f"{v:g}".replace("-", "−")


def _probe(args: tuple[float, int]) -> dict:
    """plan_glyph for one glyph over PROBE_MASTERS with the overshoot floor at
    `units`, in a worker: the floor is set in this worker's axes module only."""
    units, code = args
    from tools.check.point_budget import plan_glyph
    from tools.space import axes

    axes.OVERSHOOT_FLOOR_UNITS = units
    try:
        return plan_glyph(code, PROBE_MASTERS)
    except Exception as e:  # noqa: BLE001 — recorded in the note
        return {"error": f"{type(e).__name__}: {e}"}


def probe_markdown(res: dict[tuple[float, int], dict], floors, glyphs) -> str:
    out = [
        "# Overshoot floor: which floors keep fi, ffi, d and u plannable",
        "",
        f"Generated by `{COMMAND} probe-floor`; do not edit. Each glyph is planned "
        "(tools/geom/plan.py, via tools.check.point_budget.plan_glyph) across Task 7's "
        f"{len(PROBE_MASTERS)} masters (cmr10, cmb10, opsz 5 and 24 at the default, and "
        f"the 16 corners of the box {probe_box()}) with `o#` held at least the floor. The shipped floor is "
        f"{_units(OVERSHOOT_FLOOR_UNITS)}.",
        "",
        "| floor (units) | " + " | ".join(_name(c) for c in glyphs) + " |",
        "|---|" + "---|" * len(glyphs),
    ]
    for f in floors:
        cells = []
        for c in glyphs:
            r = res[(f, c)]
            if "error" in r:
                cells.append("PlanError: " + r["error"].split(": [")[0])
            elif r["compatible"]:
                cells.append(f"compatible, tight ≤ {max(r['tight']):.2f} u")
            else:
                cells.append(f"not compatible, tight ≤ {max(r['tight']):.2f} u")
        out.append(f"| {f:g} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def probe_floor(workers: int = WORKERS) -> int:
    jobs = [(f, c) for f in PROBE_FLOORS for c in PROBE_GLYPHS]
    with ProcessPoolExecutor(workers, max_tasks_per_child=1) as pool:
        res = dict(zip(jobs, pool.map(_probe, jobs)))
    FIGURES.mkdir(parents=True, exist_ok=True)
    PROBE.write_text(probe_markdown(res, PROBE_FLOORS, PROBE_GLYPHS))
    print(f"wrote {PROBE}")
    return 0


# --- the apex floor's probe ---------------------------------------------------

APEX_PROBE = FIGURES / "apex-floor-probe.md"
# every user of apex_o or apex_oo (the register entry names their lines):
# Delta, Lambda, the ring accent, 4, A, V, W, v, w
APEX_PROBE_GLYPHS = (0o1, 0o3, 0o27, *map(ord, "4AVWvw"))
APEX_NAMES = {0o1: "Delta", 0o3: "Lambda", 0o27: "ring accent"}


def apex_clamped_masters() -> int:
    """How many of PROBE_MASTERS the floor binds in."""
    return sum(
        params_at(Location(*m), frozenset({APEX_FLOOR})).values["apex_o#"] * UPM
        < APEX_FLOOR_UNITS
        for m in PROBE_MASTERS
    )


def _apex_probe(args: tuple[float | None, int]) -> dict:
    """plan_glyph for one glyph over PROBE_MASTERS with the apex floor at
    `units` (None: no floor), in a worker."""
    units, code = args
    from tools.check.point_budget import plan_glyph
    from tools.space import axes

    axes.APEX_FLOOR_UNITS = -math.inf if units is None else units
    try:
        return plan_glyph(code, PROBE_MASTERS)
    except Exception as e:  # noqa: BLE001 — recorded in the note
        return {"error": f"{type(e).__name__}: {e}"}


def _cell(r: dict) -> str:
    if "error" in r:
        return "PlanError: " + r["error"].split(": [")[0]
    word = "compatible" if r["compatible"] else "not compatible"
    return f"{word}, tight ≤ {max(r['tight']):.2f} u"


def apex_probe_markdown(res: dict[tuple[float | None, int], dict], glyphs) -> str:
    out = [
        "# Apex floor: the glyphs that use apex_o# stay plannable",
        "",
        f"Generated by `{COMMAND} probe-apex`; do not edit. Each glyph is planned "
        "(tools/geom/plan.py, via tools.check.point_budget.plan_glyph) across Task 7's "
        f"{len(PROBE_MASTERS)} masters (cmr10, cmb10, opsz 5 and 24 at the default, and "
        f"the 16 corners of the box {probe_box()}), {apex_clamped_masters()} of which the floor binds in and "
        "the rest not, so the plan spans the clamp.",
        "",
        f"| glyph | no floor (Knuth's apex_o#) | apex_o# ≥ {_units(APEX_FLOOR_UNITS)} (shipped) |",
        "|---|---|---|",
    ]
    for c in glyphs:
        out.append(f"| {APEX_NAMES.get(c, _name(c))} | {_cell(res[(None, c)])} | "
                   f"{_cell(res[(APEX_FLOOR_UNITS, c)])} |")  # fmt: skip
    return "\n".join(out) + "\n"


def probe_apex(workers: int = WORKERS) -> int:
    jobs = [(f, c) for f in (None, APEX_FLOOR_UNITS) for c in APEX_PROBE_GLYPHS]
    with ProcessPoolExecutor(workers, max_tasks_per_child=1) as pool:
        res = dict(zip(jobs, pool.map(_apex_probe, jobs)))
    FIGURES.mkdir(parents=True, exist_ok=True)
    APEX_PROBE.write_text(apex_probe_markdown(res, APEX_PROBE_GLYPHS))
    print(f"wrote {APEX_PROBE}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["probe-floor"]:
        return probe_floor()
    if argv == ["probe-apex"]:
        return probe_apex()
    if argv:
        print(f"usage: {COMMAND} [probe-floor | probe-apex]", file=sys.stderr)
        return 2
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
