"""Knuth's parameters at any location of the variable font's axes.

`opsz` picks the regular and the bold set from Knuth's sizes, `wght` goes
from one to the other, `wdth` scales the width parameters and `slnt` sets
the slant. Interpolation is piecewise linear; a location outside `AXES`
continues the end pieces (`wdth`: the same power of the ratio).
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass
from functools import cache

from tools.space.params import Params, read_params


@dataclass(frozen=True)
class Location:
    wght: float
    wdth: float
    opsz: float  # design size in points
    slnt: float  # degrees, negative leans right


DEFAULT = Location(400, 100, 10, 0)
SLNT_SL = -math.degrees(math.atan(1 / 6))  # cmsl's slant
AXES = {"wght": (400, 700), "wdth": (100, 115), "opsz": (5, 17.28), "slnt": (SLNT_SL, 0)}

# one per Knuth font; 17.28 is cmr17's design size
ANCHORS: dict[str, Location] = {
    **{f"cmr{s}": Location(400, 100, s, 0) for s in (5, 6, 7, 8, 9, 10, 12)},
    "cmr17": Location(400, 100, 17.28, 0),
    "cmb10": Location(700, 100, 10, 0),
    **{f"cmbx{s}": Location(700, 115, s, 0) for s in (5, 6, 7, 8, 9, 10, 12)},
    **{f"cmsl{s}": Location(400, 100, s, SLNT_SL) for s in (8, 9, 10, 12)},
    "cmbxsl10": Location(700, 115, 10, SLNT_SL),
}

# the parameters in which cmbx10 is wider than cmb10
WIDTH_PARAMS = ("u#", "width_adj#", "cap_serif_fit#", "cap_jut#")

Numbers = dict[str, float]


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


def params_at(loc: Location) -> Params:
    numbers = _lerp(_regular(loc.opsz), _bold(loc.opsz), (loc.wght - 400) / 300)
    for k, r in _width_ratios().items():
        numbers[k] *= r ** ((loc.wdth - 100) / 15)
    numbers["slant"] = math.tan(math.radians(-loc.slnt))
    numbers["ligs"] = 2  # cmr5's 1 would change the glyph set
    # booleans are the same in every font of the family
    values = {k: numbers.get(k, v) for k, v in _template().values.items()}
    return Params(values, loc.opsz)
