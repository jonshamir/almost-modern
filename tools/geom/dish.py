"""Dish serifs: the lens METAFONT erases from a serif's base, as a cut.

CM paints a serif and its stem, then erases a thin lens
(x@1,dish_out)..(x$,dish_in){right}..(x@@1,dish_out)--cycle: a straight chord
on the base line and a curve that bites into the ink. Each earlier piece the
lens covers is cut along the curve, never the chord: the chord lies on (or a
hair inside) the piece's base, where a cut against it would be ill posed. So
the piece loses all its ink between the curve and the base. The lens's tips
have no depth; a tip within TIP of the contour is a crossing there.

As in negative.cut, everything is read from the contour's own elements as
travelled, so a turned (reversed) contour is cut by its geometry.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tools.geom.bezier import TINY, Segs, _nearer_params, fit_points, intersect
from tools.geom.negative import (
    SNAP,
    SPACING,
    CutError,
    _element_point,
    _Path,
    _snap,
    flips_along,
    splice,
)
from tools.geom.outline import Contour

SAME_Y = 1e-6  # units; knots this close in y share a chord
STRAIGHT = 1e-3  # units; controls this close to a cubic's chord leave it straight
TIP = 1e-3  # units; a lens tip this near the contour is a crossing there
TIP_REACH = 0.5  # units of arc length; how far from a tip its crossing may be found
BAND = 0.05  # units; how far past the chord the stretch cut away may reach
GRAPH_STEPS = 512  # samples per cubic of the curve, as a function of x
FIT_SAMPLES = 64  # samples of the curve's stretch that fit_points() fits


@dataclass
class Lens:
    tip_a: np.ndarray  # the left tip (smaller x)
    tip_b: np.ndarray
    curve: Segs  # 2 cubics, tip_a -> tip_b
    chord_y: float
    below: bool  # the curve lies above the chord: a bottom serif


def _straight(s: np.ndarray) -> bool:
    """Whether a cubic's controls lie on the line through its ends."""
    chord = s[3] - s[0]
    length = np.hypot(*chord)
    if length <= TINY:
        return bool(np.hypot(*(s - s[0]).T).max() <= STRAIGHT)
    normal = np.array((-chord[1], chord[0])) / length
    return bool(np.abs((s[1:3] - s[0]) @ normal).max() <= STRAIGHT)


def as_dish(it_segs: Segs) -> Lens | None:
    """The lens, if a path is a dish serif's; else None.

    A cyclic path of 3 segments, two of whose knots share a y within SAME_Y
    and are joined by a straight segment (the chord), the third knot off the
    chord. Knot order is not assumed (bottom lenses are logged reversed). The
    way back over the third knot must bend: Δ's counter is a triangle on a
    horizontal base, a hole, not a dish.
    """
    segs = np.asarray(it_segs, dtype=float)
    if len(segs) != 3 or not np.allclose(segs[-1, 3], segs[0, 0]):
        return None
    for i, s in enumerate(segs):
        y = s[0, 1]
        chord = abs(s[3, 1] - y) <= SAME_Y and np.all(abs(s[1:3, 1] - y) <= SAME_Y)
        rest = segs[(i + 1) % 3], segs[(i + 2) % 3]
        off = abs(rest[0][3, 1] - y) > SAME_Y
        bent = not all(_straight(r) for r in rest)
        if chord and abs(s[3, 0] - s[0, 0]) > SAME_Y and off and bent:
            curve = np.array(rest)  # from the chord's end back to its start
            if curve[0, 0, 0] > curve[-1, 3, 0]:
                curve = curve[::-1, ::-1].copy()
            chord_y = float(y)
            return Lens(
                tip_a=curve[0, 0].copy(),
                tip_b=curve[-1, 3].copy(),
                curve=curve,
                chord_y=chord_y,
                below=bool(curve[0, 3, 1] > chord_y),
            )
    return None


def _graph(lens: Lens) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The curve sampled as y over x: (x, y, curve parameter), x increasing."""
    k = len(lens.curve)
    us = np.linspace(0, k, k * GRAPH_STEPS + 1)
    pts = np.array([_element_point(lens.curve, u) for u in us])
    if not np.all(np.diff(pts[:, 0]) > 0):
        raise CutError("the dish curve is not a graph over x")
    return pts[:, 0], pts[:, 1], us


def _curve_param(lens: Lens, graph: tuple, q: np.ndarray) -> float:
    """The parameter of the curve's point nearest q."""
    xs, ys, us = graph
    u = float(us[np.argmin(np.hypot(xs - q[0], ys - q[1]))])
    j = min(int(u), len(lens.curve) - 1)
    t = np.array([u - j])
    for _ in range(8):
        t = _nearer_params(lens.curve[j], q[None], t)
    return j + float(t[0])


def _crossings(contour: Contour, lens: Lens) -> list[tuple[float, float, bool]]:
    """Where the contour passes under the curve (to its chord side) and back,
    as (contour parameter g, curve parameter h, enters), sorted by g.

    "Under" is beside the curve on its chord side, between the tips' x. A
    change that is not on the curve lies under a tip: it is that tip's
    crossing if the tip is within TIP of the contour, else CutError.
    """
    segs = contour.segs()
    path = _Path(segs)
    graph = _graph(lens)
    xs, ys, _ = graph
    xa, xb = float(lens.tip_a[0]), float(lens.tip_b[0])
    sign = 1.0 if lens.below else -1.0

    def under(pts: np.ndarray) -> np.ndarray:
        x, y = pts.T
        return (x > xa) & (x < xb) & (sign * (np.interp(x, xs, ys) - y) > 0)

    flips, all_under = flips_along(path, under)
    if all_under:
        raise CutError("the contour lies wholly under the dish")
    hits = [(i + ta, j + tb) for i, ta, j, tb in intersect(segs, lens.curve)]
    hit_s = np.array([path.length_at(g) for g, _ in hits])
    tips = []
    for tip, h in ((lens.tip_a, 0.0), (lens.tip_b, float(len(lens.curve)))):
        g = path.nearest(tip)
        if np.hypot(*(path.at(g)[0] - tip)) <= TIP:
            tips.append((path.length_at(g), g, h))

    def gap(s0: float, s1: float) -> float:
        return abs((s1 - s0 + path.length / 2) % path.length - path.length / 2)

    found: list[tuple[float, float, float, bool]] = []  # (s, g, h, enters)
    for at, before in flips:
        q = path.points(at)[0]
        near_hit = [k for k in range(len(hits)) if gap(at, hit_s[k]) <= SNAP]
        near_tip = [t for t in tips if gap(at, t[0]) <= TIP_REACH]
        if near_hit:
            k = min(near_hit, key=lambda k: gap(at, hit_s[k]))
            found.append((hit_s[k], *hits[k], not before))
        elif near_tip:
            s, g, h = min(near_tip, key=lambda t: gap(at, t[0]))
            found.append((s, g, h, not before))
        elif xa <= q[0] <= xb and abs(np.interp(q[0], xs, ys) - q[1]) <= SNAP:
            g = float(path.param(at))
            found.append((at, g, _curve_param(lens, graph, q), not before))
        else:
            raise CutError("the contour passes under a dish tip, past its chord")
    return [(g, h, enters) for _, g, h, enters in _merge(found, gap)]


def _merge(found: list, gap) -> list:
    """Flips that landed on one point: an odd run is one crossing (the first
    flip's), an even run a touch."""
    found = sorted(found)
    runs: list[list] = []
    for f in found:
        if runs and gap(runs[-1][-1][0], f[0]) <= 1e-6:
            runs[-1].append(f)
        else:
            runs.append([f])
    if len(runs) > 1 and gap(runs[-1][-1][0], runs[0][0][0]) <= 1e-6:
        runs[0] = runs.pop() + runs[0]
    return sorted(run[0] for run in runs if len(run) % 2)


def dish_cut(contour: Contour, lens: Lens, n: int) -> Contour:
    """The contour cut along the lens's curve: its ink between the curve and
    the chord goes.

    The same element rules as negative.cut, with crossings taken against the
    curve only (a tip within TIP of the contour is a crossing at its nearest
    point). Needs exactly 2 crossings, else CutError; also CutError if the
    stretch cut away reaches more than BAND past the chord, where METAFONT
    would have left ink. The `cut` element is n cubics fitted to the curve
    between the two crossings, in the contour's direction.
    """
    hits = _crossings(contour, lens)
    if len(hits) != 2 or hits[0][2] == hits[1][2]:
        raise CutError(f"needs exactly 2 crossings, found {len(hits)}")
    (g_enter, h_enter, _), (g_leave, h_leave, _) = sorted(hits, key=lambda h: not h[2])

    path = _Path(contour.segs())
    s0 = path.length_at(g_enter)
    span = path.ahead(s0, path.length_at(g_leave))
    count = max(64, int(np.ceil(span / SPACING)))
    away = path.points(s0 + span * np.linspace(0, 1, count + 1)[1:-1])
    past = (lens.chord_y - away[:, 1]) * (1.0 if lens.below else -1.0)
    if past.size and past.max() > BAND:
        raise CutError(f"the piece reaches {past.max():.3g} units past the dish's chord")

    us = np.linspace(h_enter, h_leave, FIT_SAMPLES)
    pts = np.array([_element_point(lens.curve, u) for u in us])

    def part(p0: np.ndarray, p1: np.ndarray) -> Segs:
        return _snap(fit_points(pts, n), p0, p1)

    return splice(contour, g_enter, g_leave, part)
