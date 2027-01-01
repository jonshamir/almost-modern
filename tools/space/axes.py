"""Knuth's parameters at any location of the variable font's axes.

`opsz` picks the regular and the bold set from Knuth's sizes, `wght` goes
from one to the other, `wdth` scales the width parameters and `slnt` sets
the slant. Interpolation is piecewise linear; a location outside `AXES`
continues the end pieces (`wdth`: the same power of the ratio).

One deliberate departure from Knuth (tools/space/deviations.py): the
hairline floor. `hair#` and `cap_hair#` are held at least FLOOR_UNITS (at
UPM) wider than the `tiny` pen at every location, so that Knuth's own check
(`pos`, cmbase.mf:676, "bad pos") passes at wght 300. Knuth's own gap is at
least 5.5 units at every anchor, so the anchors keep his parameters.
`params_at(loc, omit={HAIRLINE_FLOOR})` leaves it out.

A second one: the overshoot floor. `o#` is held at least
OVERSHOOT_FLOOR_UNITS (1 unit at UPM) at every location. It extrapolates below
0 at the heavy, large corner (wght 800 opsz 24), where the sloped serifs whose
drop is `min(oo, serif_drop)` (d, u, and the i of fi and ffi) skip their erase
(`if drop>0`, cmbase.mf:71, 83), so those glyphs lose a paint item there. Not
0: there the erase has no height and cuts nothing, which the structure plan
(tools/geom/plan.py) still sees as a change. `o#` is at least 22 units at every
anchor. `omit={OVERSHOOT_FLOOR}` leaves it out.

A third: the apex floor. `apex_o#` is held at least APEX_FLOOR_UNITS (0) at
every location. It extrapolates below 0 (`apex_zero_wght`) from about wght 660
at opsz 24 and 753 at opsz 20; never at opsz 17.28 or below. There the A's apex
falls below the cap height and the V's point stops above the baseline; the floor
puts both on their lines. `apex_o#` is >= 0 at every anchor.
`omit={APEX_FLOOR}` leaves it out.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass
from functools import cache

from tools.check.raster import UPM
from tools.space.params import Params, read_params


@dataclass(frozen=True)
class Location:
    wght: float
    wdth: float
    opsz: float  # design size in points
    slnt: float  # degrees, negative leans right


DEFAULT = Location(400, 100, 10, 0)
SLNT_SL = -math.degrees(math.atan(1 / 6))  # cmsl's slant
# wdth 80-135: Jon, 2026-12-29 (was 90-125), from the extrapolation specimens
AXES = {"wght": (300, 800), "wdth": (80, 135), "opsz": (5, 24), "slnt": (-12.0, 0)}

# one per Knuth font; 17.28 is cmr17's design size
ANCHORS: dict[str, Location] = {
    **{f"cmr{s}": Location(400, 100, s, 0) for s in (5, 6, 7, 8, 9, 10, 12)},
    "cmr17": Location(400, 100, 17.28, 0),
    "cmb10": Location(700, 100, 10, 0),
    **{f"cmbx{s}": Location(700, 115, s, 0) for s in (5, 6, 7, 8, 9, 10, 12)},
    **{f"cmsl{s}": Location(400, 100, s, SLNT_SL) for s in (8, 9, 10, 12)},
    "cmbxsl10": Location(700, 115, 10, SLNT_SL),
}

# Knuth's cmr5 is ligs=1 (no f-ligatures, no kerns after f); cmr6 up and cmbx5
# are ligs=2. The font has no ligatures below both bounds (`ligs_at`); its
# glyph set is the same everywhere.
LIGS1_OPSZ = 5.5
LIGS1_WGHT = 550.0

# the parameters in which cmbx10 is wider than cmb10
WIDTH_PARAMS = ("u#", "width_adj#", "cap_serif_fit#", "cap_jut#")

Numbers = dict[str, float]

HAIRLINE_FLOOR = "hairline-floor"  # its id in the register
FLOORED = ("hair#", "cap_hair#")  # the hairlines whose `pos` trips "bad pos"
FLOOR_UNITS = 4.0  # font units at UPM, above `tiny#`

OVERSHOOT_FLOOR = "overshoot-floor"  # its id in the register
OVERSHOOT_FLOOR_UNITS = 1.0  # font units at UPM: o#'s least value
APEX_FLOOR = "apex-floor"  # its id in the register
APEX_FLOOR_UNITS = 0.0  # font units at UPM: apex_o#'s least value
# the ones params_at takes
PARAM_DEVIATIONS = frozenset({HAIRLINE_FLOOR, OVERSHOOT_FLOOR, APEX_FLOOR})


@cache
def _numbers(font: str) -> tuple[float, Numbers]:
    """A Knuth font's design size and numeric parameters."""
    p = read_params(font)
    return p.design_size, {k: v for k, v in p.values.items() if isinstance(v, float)}


@cache
def _template() -> Params:
    """cmr10's parameters: the names, order and booleans of every location."""
    return read_params("cmr10")


def _lerp(a: Numbers, b: Numbers, t: float) -> Numbers:
    """From `a` (t = 0) to `b` (t = 1), exact at both ends."""
    return {k: v if v == b[k] else v * (1 - t) + b[k] * t for k, v in a.items()}


def _by_size(family: str, sizes: tuple[int, ...], s: float) -> Numbers:
    """The family's parameters at size `s`, linear between Knuth's sizes."""
    knots = [_numbers(f"{family}{n}") for n in sizes]
    i = min(max(bisect_left([size for size, _ in knots], s), 1), len(knots) - 1)
    (s0, a), (s1, b) = knots[i - 1], knots[i]
    return _lerp(a, b, (s - s0) / (s1 - s0))


def _regular(s: float) -> Numbers:
    return _by_size("cmr", (5, 6, 7, 8, 9, 10, 12, 17), s)


def _width_ratios() -> Numbers:
    bx, b = _numbers("cmbx10")[1], _numbers("cmb10")[1]
    return {k: bx[k] / b[k] for k in WIDTH_PARAMS}


def _bold(s: float) -> Numbers:
    """The non-extended bold: cmbx with cmbx10's extension taken out.

    There is no cmbx past 12 pt; there the bold keeps the per-em difference
    from the regular that it has at 12 pt.
    """
    if s > 12:
        b12, r12 = _bold(12), _regular(12)
        return {k: v + (b12[k] - r12[k]) for k, v in _regular(s).items()}
    bold = _by_size("cmbx", (5, 6, 7, 8, 9, 10, 12), s)
    bold.update({k: bold[k] / r for k, r in _width_ratios().items()})
    return bold


def params_at(loc: Location, omit: frozenset[str] = frozenset()) -> Params:
    """The parameters at `loc`, with the floors in PARAM_DEVIATIONS that
    `omit` doesn't name (one taken out of PARAM_DEVIATIONS is off)."""
    if set(omit) - PARAM_DEVIATIONS:
        raise ValueError(f"not a parameter deviation: {sorted(set(omit) - PARAM_DEVIATIONS)}")
    numbers = _lerp(_regular(loc.opsz), _bold(loc.opsz), (loc.wght - 400) / 300)
    for k, r in _width_ratios().items():
        numbers[k] *= r ** ((loc.wdth - 100) / 15)
    numbers["slant"] = math.tan(math.radians(-loc.slnt))
    numbers["ligs"] = 2  # cmr5's 1 would change the glyph set
    shipped = PARAM_DEVIATIONS - set(omit)
    if HAIRLINE_FLOOR in shipped:
        floor = numbers["tiny#"] + FLOOR_UNITS / UPM  # sharp lengths are per em
        for k in FLOORED:
            numbers[k] = max(numbers[k], floor)
    if OVERSHOOT_FLOOR in shipped:
        numbers["o#"] = max(numbers["o#"], OVERSHOOT_FLOOR_UNITS / UPM)
    if APEX_FLOOR in shipped:
        numbers["apex_o#"] = max(numbers["apex_o#"], APEX_FLOOR_UNITS / UPM)
    # booleans are the same in every font of the family
    values = {k: numbers.get(k, v) for k, v in _template().values.items()}
    return Params(values, loc.opsz)


def ligs_at(loc: Location) -> int:
    """Knuth's `ligs` at `loc`: 1 (no f-ligatures) or 2."""
    return 1 if loc.opsz < LIGS1_OPSZ and loc.wght < LIGS1_WGHT else 2


def apex_zero_wght(opsz: float) -> float | None:
    """The wght past which Knuth's `apex_o#` (no floor) is negative at `opsz`;
    None if it is not negative anywhere on the wght axis."""
    # linear in wght (params_at), the same at every wdth and slnt
    a, b = (
        params_at(Location(w, 100, opsz, 0), PARAM_DEVIATIONS).values["apex_o#"] for w in (400, 700)
    )
    if a <= b:
        return None
    wght = 400 + 300 * a / (a - b)
    return wght if wght < AXES["wght"][1] else None
