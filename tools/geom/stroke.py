"""Pieces from fills and circular pen strokes.

Every source segment gives k offset cubics and every join or cap m arc cubics,
whatever the geometry, so zero-length segments and null pens keep their places.
Contours follow the source's direction.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

import numpy as np

from tools.geom.bezier import (
    TINY,
    Segs,
    arc,
    distance_to,
    fit_offset,
    flatten,
    intersect,
    point,
    unit_tangent,
)
from tools.geom.outline import Contour, Element, Piece

STRAIGHT = 1e-6  # radians; a smaller turn against the contour is not concave
KNOT = 1e-6  # parameter distance from a segment's end within which a hit is at its knot
NEAR = 1.0  # units; a segment this close to a crossing of its path is in it


def _orientation(segs: Segs) -> int:
    """+1 for a counter-clockwise (or area-less) closed path, -1 for clockwise."""
    return -1 if Contour([Element("seg", 0, segs)]).area() < 0 else 1


def _has_direction(s: np.ndarray) -> bool:
    """Whether a cubic reaches more than TINY from both its ends.

    The same answer for the cubic reversed.
    """
    return all(np.hypot(*(s - end).T).max() > TINY for end in (s[0], s[3]))


def _directions(
    segs: Segs, cyclic: bool, default: tuple[float, float] = (1.0, 0.0)
) -> list[np.ndarray | None]:
    """For each segment too short to have one, the direction of travel it inherits.

    That is the end tangent of the last segment before it that has one (on an
    open path's first segments, the start tangent of the first one after), so
    the whole turn falls on the knot that follows. None for other segments.
    If no segment has a direction, all get `default`.
    """
    real = [_has_direction(s) for s in segs]
    n = len(segs)
    out: list[np.ndarray | None] = [None] * n
    for i in range(n):
        if real[i]:
            continue
        before = range(i - 1, i - n if cyclic else -1, -1)
        j = next((j % n for j in before if real[j % n]), None)
        if j is not None:
            out[i] = unit_tangent(segs[j], 1.0)
        else:
            j = next((j for j in range(i + 1, n) if real[j]), None)
            if j is not None:
                out[i] = unit_tangent(segs[j], 0.0)
            else:
                out[i] = np.array(default)
    return out


def concave_knots(segs: Segs) -> list[int]:
    """Knots of a closed path where it turns against its own orientation.

    Knot i is the start of segment i. A half turn (a cusp) does not count.
    """
    orient = _orientation(segs)
    inherited = _directions(segs, cyclic=True)

    def tangent(i: int, t: float) -> np.ndarray:
        return unit_tangent(segs[i], t) if inherited[i] is None else inherited[i]

    out = []
    for i in range(len(segs)):
        a, b = tangent(i - 1, 1.0), tangent(i, 0.0)
        turn = orient * np.arctan2(a[0] * b[1] - a[1] * b[0], a @ b)
        if -np.pi + STRAIGHT < turn < -STRAIGHT:
            out.append(i)
    return out


def _close_gaps(segs: Segs) -> Segs:
    """Joins cubics of one offset that fit_offset() left apart.

    A split on a cusp of the source puts the two sides' offsets 2r apart. Both
    ends move to the midpoint, their handles with them.
    """
    for a, b in zip(segs[:-1], segs[1:]):
        half = (b[0] - a[3]) / 2
        a[2:] += half
        b[:2] -= half
    return segs


def _translate(s: np.ndarray, d: np.ndarray, r: float, k: int) -> Segs:
    """The chord of `s`, moved by r to the right of d, in k equal straight cubics."""
    along = np.linspace(0, 1, 3 * k + 1)[:, None]
    p = (1 - along) * s[0] + along * s[3] + r * np.array((d[1], -d[0]))
    return np.array([p[3 * i : 3 * i + 4] for i in range(k)])


Ks = int | Sequence[int]  # cubics per offset: one count for all segments, or one each


def _per_segment(k: Ks, n: int) -> list[int]:
    return [k] * n if isinstance(k, (int, np.integer)) else list(k)


def _offsets(
    segs: Segs,
    r: float,
    k: Ks,
    cyclic: bool,
    default: tuple[float, float] = (1.0, 0.0),
) -> list[Segs]:
    """Each segment offset by r to the right of travel (left if r < 0), in k
    cubics (k[i] for segment i if k is a sequence).

    A segment with an inherited direction is only moved aside, so its own
    tangents, which are noise at that size, play no part.
    """
    return [
        # fit_offset's parts can be shorter than TINY: they fall back on the
        # whole segment's direction at the same place
        _close_gaps(fit_offset(s, r, ki, partial(unit_tangent, s)))
        if d is None
        else _translate(s, d, r, ki)
        for s, d, ki in zip(segs, _directions(segs, cyclic, default), _per_segment(k, len(segs)))
    ]


def offset_parts(segs: Segs, r: float, k: int, cyclic: bool) -> list[Segs]:
    """Each segment's offset by r in k cubics, as the pieces build it (for
    choosing k: tools/geom/plan.py)."""
    return _offsets(segs, r, k, cyclic)


def _round(
    centre: np.ndarray, r: float, start: np.ndarray, end: np.ndarray, turn: int, m: int
) -> Segs:
    """The arc about `centre` from `start` to `end`, the short way.

    A half turn goes in the direction `turn` (+1 counter-clockwise).
    """
    a = start - centre
    b = end - centre
    a0 = np.arctan2(a[1], a[0])
    sweep = (np.arctan2(b[1], b[0]) - a0 + np.pi) % (2 * np.pi) - np.pi
    if abs(sweep) > np.pi - STRAIGHT and sweep * turn < 0:
        sweep += turn * 2 * np.pi  # the same end point, round the other side
    return arc(centre, abs(r), a0, sweep, m)


def crossing_segments(segs: Segs) -> list[int]:
    """Indices of the segments of a closed path in a crossing with itself, sorted.

    A crossing is where two of its segments intersect, other than at a knot
    shared by both (each hit within KNOT of an end); segments too short to
    have a direction are not searched. Every segment that passes within NEAR
    of a crossing is in it: a crossing at a knot belongs to all the segments
    there, whichever of them, tiny ones included, the intersection lands on
    (cmr10's 6 against cmb10's).
    """
    real = [_has_direction(s) for s in segs]
    lo, hi = segs.min(axis=1), segs.max(axis=1)  # control boxes hold the curves
    hits, found = [], set()
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            if not (real[i] and real[j]) or (lo[i] > hi[j]).any() or (lo[j] > hi[i]).any():
                continue
            for _, ta, _, tb in intersect(segs[i : i + 1], segs[j : j + 1]):
                if min(ta, 1 - ta) <= KNOT and min(tb, 1 - tb) <= KNOT:
                    continue
                hits.append(point(segs[i], ta).reshape(2))
                found |= {i, j}
    for x in hits:
        for i, s in enumerate(segs):
            if i in found or (lo[i] - NEAR > x).any() or (hi[i] + NEAR < x).any():
                continue
            if distance_to(s, x) <= NEAR:
                found.add(i)
    return sorted(found)


def fill_piece(segs: Segs, ordinal: int, op: str) -> Piece:
    elements = [Element("seg", i, s[None].copy()) for i, s in enumerate(segs)]
    return Piece(ordinal, op, [Contour(elements)])


def filldraw_piece(
    segs: Segs, r: float, k: Ks, m: int, ordinal: float, op: str
) -> Piece:
    """A closed path's region grown by a circular pen of radius r (k cubics
    per segment's offset: one count, or one per segment).

    At a concave knot the join runs backwards, inside the shape.
    """
    n = len(segs)
    orient = _orientation(segs)
    sides = _offsets(segs, orient * r, k, cyclic=True)
    elements = []
    for i in range(n):
        j = (i + 1) % n
        join = _round(segs[j, 0], r, sides[i][-1, 3], sides[j][0, 0], orient, m)
        elements += [Element("seg", i, sides[i]), Element("join", j, join)]
    return Piece(ordinal, op, [Contour(elements)])


def draw_piece(
    segs: Segs,
    r: float,
    k: Ks,
    m: int,
    ordinal: float,
    op: str,
    cyclic: bool | None = None,
) -> Piece:
    """The stroke of an open path, counter-clockwise: out along its right side,
    round the end, back along its left side, round the start.

    Without `cyclic`, a path of some length that ends where it starts is taken
    to be a cycle.
    """
    if cyclic is None:
        closed = np.hypot(*(segs[-1, 3] - segs[0, 0])) <= TINY
        cyclic = bool(closed and np.ptp(flatten(segs), axis=0).max() > TINY)
    if cyclic:
        raise NotImplementedError("cyclic draw")
    n = len(segs)
    back = segs[::-1, ::-1]
    ks = _per_segment(k, n)
    there = _offsets(segs, r, ks, cyclic=False)
    # a path that is a single point is travelled back the other way: a disc
    again = _offsets(back, r, ks[::-1], cyclic=False, default=(-1.0, 0.0))
    # per side: the path as travelled, its offsets, their source segments, what
    # to add to a source index for the knot where it is entered, the far knot
    out = (segs, there, range(n), 0, n)
    home = (back, again, range(n - 1, -1, -1), 1, 0)
    elements = []
    for (path, sides, src, entry, far), other in ((out, again), (home, there)):
        for i in range(n):
            if i:
                join = _round(path[i, 0], r, sides[i - 1][-1, 3], sides[i][0, 0], 1, m)
                elements.append(Element("join", src[i] + entry, join))
            elements.append(Element("seg", src[i], sides[i]))
        cap = _round(path[-1, 3], r, sides[-1][-1, 3], other[0][0, 0], 1, m)
        elements.append(Element("cap", far, cap))
    return Piece(ordinal, op, [Contour(elements)])
