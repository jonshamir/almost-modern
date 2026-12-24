"""Negative paint applied to the earlier pieces it covers.

A negative wholly inside one piece becomes a hole: a contour of its own
segments, turned against the piece. Otherwise it cuts each piece it covers:
the piece keeps its elements outside the negative, the two elements it crosses
are truncated at the crossings (each keeping its own cubic count), and the
negative's stretch inside the piece becomes one `cut` element of a fixed number
of cubics. So the structure depends only on which elements the negative
removes, never on where exactly it crosses them.

Everything is read from the contour's own elements as travelled, never from
positions in the source: on a turned (reversed) contour, element i is not
source segment i and its cubics run against the source.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from tools.geom.bezier import (
    TINY,
    Segs,
    _bernstein,
    _chord_params,
    _nearer_params,
    arc,
    fit_points,
    flatten,
    intersect,
    point,
    subseg,
    unit_tangent,
)
from tools.geom.outline import Contour, Element, Piece
from tools.geom.stroke import _has_direction
from tools.mfrun.analysis import GRID, _winding

CUT_SAMPLES = 32  # points along the cutter's stretch that fit_points() fits
SIDE = 1e-3  # units; how far beside a boundary point its side is tested
NORMAL_SPAN = 0.01  # units along a path either side of a point, for its normal
SPACING = 0.5  # units; most arc length between samples of a contour
SNAP = 0.05  # units of arc length; a transition this near an intersect() hit is it
INSIDE_STEPS = 256  # chords per cubic when testing points against a path
TABLE_STEPS = 64  # chords per cubic in arc length tables
FIT_STEPS = 16  # samples when one cubic is fitted over two of an element's
CORNER = 1e-3  # radians; a sharper turn of the cutter at a knot is a corner


class CutError(ValueError):
    """A negative that cannot be applied as one cut to a contour."""


def _material(contour: Contour, pts: np.ndarray) -> np.ndarray:
    """Which points lie on the contour's ink side (left of travel)."""
    inside = _winding(flatten(contour.segs(), INSIDE_STEPS), np.atleast_2d(pts)) != 0
    return inside if contour.area() > 0 else ~inside


def overlap(piece: Piece, neg: Segs) -> tuple[bool, bool]:
    """(overlaps, contained): whether some, and whether all, of the negative's
    area lies on the piece's ink.

    Sampled as analysis.classify_negative does: a GRID x GRID lattice over the
    negative's box (control points included), the points inside the negative,
    tested by non-zero winding on the piece's polygons.
    """
    pts = neg.reshape(-1, 2)
    (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
    xs, ys = np.linspace(x0, x1, GRID), np.linspace(y0, y1, GRID)
    grid = np.array(np.meshgrid(xs, ys)).reshape(2, -1).T
    samples = grid[_winding(flatten(neg), grid) != 0]
    if not len(samples):
        return (False, False)
    count = sum(_winding(flatten(c.segs()), samples) for c in piece.contours)
    covered = np.asarray(count) != 0
    return (bool(covered.any()), bool(covered.all()))


def add_hole(piece: Piece, neg: Segs) -> None:
    """Add the negative as a contour turned against the piece's outer one."""
    hole = Contour([Element("cut", -1, s[None].copy()) for s in neg])
    if hole.area() * piece.contours[0].area() > 0:
        hole = hole.turned()
    piece.contours.append(hole)


# --- paths as functions of arc length ---------------------------------------


class _Path:
    """A closed path of cubics, with a table from parameter (cubic index + t)
    to arc length."""

    def __init__(self, segs: Segs):
        self.segs = segs
        n = len(segs)
        self.g = np.linspace(0, n, n * TABLE_STEPS + 1)
        self.table = self.at(self.g)
        steps = np.hypot(*np.diff(self.table, axis=0).T)
        self.s = np.concatenate([[0.0], np.cumsum(steps)])
        self.length = float(self.s[-1])

    def at(self, g: float | np.ndarray) -> np.ndarray:
        g = np.atleast_1d(np.asarray(g, dtype=float)) % len(self.segs)
        i = np.minimum(g.astype(int), len(self.segs) - 1)
        out = np.empty((len(g), 2))
        for k in np.unique(i):
            mask = i == k
            out[mask] = point(self.segs[k], g[mask] - k)
        return out

    def length_at(self, g: float) -> float:
        return float(np.interp(g, self.g, self.s))

    def param(self, s: float | np.ndarray) -> np.ndarray:
        """Parameters at arc lengths s (taken round the cycle)."""
        s = np.asarray(s, dtype=float) % self.length if self.length else 0 * s
        return np.interp(s, self.s, self.g)

    def points(self, s: float | np.ndarray) -> np.ndarray:
        return self.at(self.param(np.atleast_1d(s)))

    def left(self, s: float | np.ndarray) -> np.ndarray:
        """Unit normals to the left of travel at arc lengths s.

        From the chord over NORMAL_SPAN either side, so that at a corner (or on
        a cubic of no length) it is about the corner's bisector.
        """
        s = np.atleast_1d(s)
        d = self.points(s + NORMAL_SPAN) - self.points(s - NORMAL_SPAN)
        norm = np.hypot(*d.T)[:, None]
        d = np.divide(d, norm, out=np.tile([1.0, 0.0], (len(d), 1)), where=norm > 0)
        return np.column_stack([-d[:, 1], d[:, 0]])

    def ahead(self, s0: float, s1: float) -> float:
        """Arc length from s0 forward to s1, round the cycle."""
        return (s1 - s0) % self.length if self.length else 0.0

    def nearest(self, q: np.ndarray) -> float:
        """The parameter of the path's point nearest q.

        Each cubic is searched from its own nearest table sample and the best
        is kept, so that near a corner the other edge is not passed over.
        """
        q = np.asarray(q, dtype=float)
        dist = np.hypot(*(self.table - q).T)
        best, best_d = 0.0, np.inf
        for j in range(len(self.segs)):
            lo = j * TABLE_STEPS
            k = lo + int(np.argmin(dist[lo : lo + TABLE_STEPS + 1]))
            u = np.array([min(max(self.g[k] - j, 0.0), 1.0)])
            for _ in range(8):
                u = _nearer_params(self.segs[j], q[None], u)
            d = float(np.hypot(*(point(self.segs[j], u)[0] - q)))
            if d < best_d:
                best, best_d = j + float(u[0]), d
        return best


def flips_along(
    path: _Path, inside: Callable[[np.ndarray], np.ndarray]
) -> tuple[list[tuple[float, bool]], bool]:
    """Where a closed path passes into or out of a region, and whether all of
    it lies inside.

    Each flip is (arc length, inside before it). A point of the path counts as
    in the region if the point SIDE to its left (the ink side) is:
    inside(points) says which are. The path is sampled at most SPACING apart
    (at least 1024 times) and each change bisected to fp precision.
    """

    def side(s: np.ndarray) -> np.ndarray:
        s = np.atleast_1d(s)
        return inside(path.points(s) + SIDE * path.left(s))

    count = max(1024, int(np.ceil(path.length / SPACING)))
    step = path.length / count
    s = np.arange(count) * step
    state = side(s)
    flips = np.flatnonzero(state != np.roll(state, -1))
    if not flips.size:
        return [], bool(state[0])
    out = []
    for k in flips:
        lo, hi, before = s[k], s[k] + step, bool(state[k])
        for _ in range(60):
            mid = (lo + hi) / 2
            if side(mid)[0] == before:
                lo = mid
            else:
                hi = mid
        out.append(((lo + hi) / 2, before))
    return out, False


def _transitions(
    contour: Contour, cutter: Segs
) -> tuple[list[tuple[float, float, bool]], bool]:
    """Where the contour passes into or out of the cutter, and whether all of it
    lies inside.

    Each transition is (g, h, enters): the contour parameter (cubic index in
    contour.segs() + t), the cutter's, and whether the contour enters the
    cutter there; sorted by g. A point of the contour counts as inside the
    cutter if the ink just beside it is (SIDE to its left), so that a stretch
    the two share is inside when the cutter lies over the ink there and
    outside when it lies beyond it, and a touch (the contour on the same side
    of the cutter just before and after) is no transition. Transitions are
    found between samples at most SPACING apart; one near an intersect() hit
    is that hit.
    """
    segs = contour.segs()
    path, knife = _Path(segs), _Path(cutter)
    poly = flatten(cutter, INSIDE_STEPS)

    def inside(pts: np.ndarray) -> np.ndarray:
        return _winding(poly, pts) != 0

    flips, all_inside = flips_along(path, inside)
    if not flips:
        return [], all_inside
    hits = [(i + ta, j + tb) for i, ta, j, tb in intersect(segs, cutter)]
    hit_s = np.array([path.length_at(g) for g, _ in hits])
    out = []
    for at, before in flips:
        if len(hits):
            gap = np.abs((hit_s - at + path.length / 2) % path.length - path.length / 2)
            best = int(np.argmin(gap))
        if len(hits) and gap[best] <= SNAP:
            g, h = hits[best]
        else:
            g = float(path.param(at))
            h = knife.nearest(path.at(g)[0])
        out.append((g % len(segs), h, not before))
    return sorted(out), False


def crossings(contour: Contour, cutter: Segs) -> list[tuple[float, float]]:
    """Where the contour passes into or out of the cutter, as (g, h) pairs.

    See _transitions(): touches are not crossings, and a stretch the contour
    shares with the cutter counts as inside it or not by where the ink is.
    """
    return [(g, h) for g, h, _ in _transitions(contour, cutter)[0]]


# --- truncating elements ----------------------------------------------------


def _element_point(segs: Segs, u: float) -> np.ndarray:
    i = min(int(u), len(segs) - 1)
    return point(segs[i], u - i)


def _snap(segs: Segs, start: np.ndarray, end: np.ndarray) -> Segs:
    """Move the two end points (with their handles) exactly onto start, end."""
    d0, d1 = start - segs[0, 0], end - segs[-1, 3]
    segs[0, :2] += d0
    segs[-1, 2:] += d1
    return segs


def _fit_span(segs: Segs, a: float, b: float) -> np.ndarray:
    """One cubic over the element's stretch a..b (which spans a joint).

    Exact end points and end tangent directions; the two handle lengths are
    a least squares fit to samples of the stretch, re-solved as the
    parameters move toward the samples' nearest points.
    """
    q0, q3 = _element_point(segs, a), _element_point(segs, b)
    i, j = min(int(a), len(segs) - 1), max(int(np.ceil(b)) - 1, 0)
    d0 = unit_tangent(segs[i], a - i)
    d1 = unit_tangent(segs[j], b - j, d0)
    inner = np.linspace(a, b, FIT_STEPS + 2)[1:-1]
    q = np.array([_element_point(segs, u) for u in inner])
    u = _chord_params(np.vstack([q0, q, q3]))[1:-1]
    third = np.hypot(*(q3 - q0)) / 3
    fit = np.array([q0, q0 + third * d0, q3 - third * d1, q3])
    for solve in range(5):
        if solve:
            u = _nearer_params(fit, q, u)
        bern = _bernstein(u)
        matrix = np.column_stack(
            [np.outer(bern[1], d0).ravel(), np.outer(-bern[2], d1).ravel()]
        )
        rest = q - np.outer(bern[0] + bern[1], q0) - np.outer(bern[2] + bern[3], q3)
        a0, a1 = np.linalg.lstsq(matrix, rest.ravel(), rcond=None)[0]
        fit = np.array([q0, q0 + a0 * d0, q3 - a1 * d1, q3])
    return fit


def _part_of_curve(segs: Segs, u0: float, u1: float) -> Segs:
    """The element's stretch u0..u1 as len(segs) cubics at equal steps of u.

    A step within one of the element's cubics is that cubic's exact part.
    """
    k = len(segs)
    bounds = np.linspace(u0, u1, k + 1)
    out = np.empty((k, 4, 2))
    for p, (a, b) in enumerate(zip(bounds[:-1], bounds[1:])):
        i = min(int(a), k - 1)
        if b <= i + 1 + 1e-12:
            out[p] = subseg(segs[i], a - i, min(b - i, 1.0))
        else:
            out[p] = _fit_span(segs, a, b)
    return out


def _circle(segs: Segs) -> tuple[np.ndarray, float] | None:
    """Centre and radius of an arc element, None if it has no size or bend."""
    k = len(segs)
    a, m, b = (_element_point(segs, u) for u in (0.0, k / 2, float(k)))
    ab, am = b - a, m - a
    det = 2 * (ab[0] * am[1] - ab[1] * am[0])
    if abs(det) < TINY**2:
        return None
    c = a + np.array(
        (am[1] * (ab @ ab) - ab[1] * (am @ am), ab[0] * (am @ am) - am[0] * (ab @ ab))
    ) / det
    r = float(np.hypot(*(a - c)))
    return (c, r) if r > TINY else None


def _part_of_arc(segs: Segs, u0: float, u1: float) -> Segs | None:
    """A join's or cap's stretch u0..u1, as an arc of its own cubic count."""
    circle = _circle(segs)
    if circle is None:
        return None
    c, r = circle
    k = len(segs)
    us = np.linspace(0, k, 16 * k + 1)
    pts = np.array([_element_point(segs, u) for u in us])
    turn = np.unwrap(np.arctan2(*(pts - c).T[::-1]))

    def angle(u: float) -> float:
        rough = np.interp(u, us, turn)
        exact = np.arctan2(*(_element_point(segs, u) - c)[::-1])
        return float(exact + 2 * np.pi * np.round((rough - exact) / (2 * np.pi)))

    a0 = angle(u0)
    return arc(c, r, a0, angle(u1) - a0, k)


def _truncate(e: Element, u0: float, u1: float) -> Element:
    """The element's stretch from u0 to u1, with its own cubic count."""
    part = None
    if e.kind in ("join", "cap"):
        part = _part_of_arc(e.segs, u0, u1)
    if part is None:
        part = _part_of_curve(e.segs, u0, u1)
    ends = _element_point(e.segs, u0), _element_point(e.segs, u1)
    return Element(e.kind, e.src, _snap(part, *ends))


# --- the cut ----------------------------------------------------------------


def _locate(contour: Contour, g: float) -> tuple[int, float]:
    """(element index, parameter u in 0..its cubic count) of contour parameter g."""
    starts = np.cumsum([0] + [len(e.segs) for e in contour.elements])
    total = starts[-1]
    g = min(max(g, 0.0), float(total))
    e = int(np.searchsorted(starts, g, side="right")) - 1
    e = min(e, len(contour.elements) - 1)
    return e, g - starts[e]


def _turns(path: Segs) -> np.ndarray:
    """How sharply the closed path turns at each knot, in radians.

    Segments too short to have a direction are passed over: the turn at a
    zero-length segment falls on both its knots.
    """
    n = len(path)
    real = [_has_direction(s) for s in path]
    if not any(real):
        return np.zeros(n)
    out = np.zeros(n)
    for j in range(n):
        before = next(i % n for i in range(j - 1, j - 1 - n, -1) if real[i % n])
        after = next(i % n for i in range(j, j + n) if real[i % n])
        a, b = unit_tangent(path[before], 1.0), unit_tangent(path[after], 0.0)
        out[j] = abs(np.arctan2(a[0] * b[1] - a[1] * b[0], a @ b))
    return out


def _stretch(
    knife: _Path, start: float, span: float, p0: np.ndarray, p1: np.ndarray, n: int
) -> Segs:
    """n cubics along the cutter from arc length `start` for `span` (negative:
    backwards), from exactly p0 to exactly p1.

    fit_points() over CUT_SAMPLES samples, except that the cutter's sharpest
    corners on the stretch (up to n - 1 of them) become joints, the stretches
    between them sharing out the n cubics by length.
    """
    length, sign = abs(span), (1.0 if span >= 0 else -1.0)
    knots = np.array([knife.length_at(j) for j in range(len(knife.segs))])
    offsets = ((knots - start) * sign) % knife.length if knife.length else knots * 0
    turns = _turns(knife.segs)
    on = (offsets > TINY) & (offsets < length - TINY) & (turns > CORNER)
    corners: list[float] = []
    for j in sorted(np.flatnonzero(on), key=lambda j: -turns[j]):
        if len(corners) < n - 1 and all(abs(offsets[j] - c) > TINY for c in corners):
            corners.append(float(offsets[j]))
    bounds = [0.0] + sorted(corners) + [length]
    sizes = np.diff(bounds)
    counts = np.ones(len(sizes), dtype=int)
    for _ in range(n - len(sizes)):
        counts[np.argmax(sizes / counts)] += 1
    inner = np.sort(offsets[(offsets > TINY) & (offsets < length - TINY)])
    out = []
    for a, b, m in zip(bounds[:-1], bounds[1:], counts):
        samples = max(8, round(CUT_SAMPLES * (b - a) / length)) if length else 8
        between = inner[(inner > a) & (inner < b)]
        o = np.concatenate([np.linspace(a, b, samples), between])
        pts = knife.at(knife.param(start + sign * np.sort(o)))
        out.append(fit_points(pts, int(m)))
    segs = np.concatenate(out)
    return _snap(segs, p0, p1)


def cut(contour: Contour, cutter: Segs, n: int) -> Contour:
    """The contour with the cutter's area taken away, as one cut.

    Needs exactly two crossings (touches do not count), else CutError.
    Elements wholly inside the cutter go; the two crossed elements are
    truncated at the crossings; the cutter's stretch on the contour's ink side
    goes in between as one `cut` element of n cubics. Element order and the
    contour's orientation are kept.
    """
    return _cut(contour, cutter, n, *_transitions(contour, cutter))


def _cut(
    contour: Contour,
    cutter: Segs,
    n: int,
    hits: list[tuple[float, float, bool]],
    swallowed: bool,
) -> Contour:
    if swallowed:
        raise CutError("the contour lies wholly inside the cutter")
    if len(hits) != 2:
        raise CutError(f"needs exactly 2 crossings, found {len(hits)}")
    knife = _Path(cutter)
    # the kept stretch runs from `leave` (where the contour leaves the cutter)
    # forward to `enter`
    (g_enter, h_enter, _), (g_leave, h_leave, _) = sorted(hits, key=lambda h: not h[2])

    # the cutter's stretch from `enter` to `leave` that runs over the ink (its
    # outside, just beside it, is ink)
    out_side = -1.0 if Contour([Element("cut", -1, cutter)]).area() > 0 else 1.0
    k_enter, k_leave = knife.length_at(h_enter), knife.length_at(h_leave)

    def over_ink(s0: float, span: float) -> float:
        s = s0 + span * np.linspace(0, 1, 11)[1:-1]
        pts = knife.points(s) + out_side * SIDE * knife.left(s)
        return float(_material(contour, pts).mean())

    ahead, behind = knife.ahead(k_enter, k_leave), knife.ahead(k_leave, k_enter)
    forward, backward = over_ink(k_enter, ahead), over_ink(k_enter, -behind)
    if forward == backward:
        raise CutError("cannot tell which stretch of the cutter is inside")
    span = ahead if forward > backward else -behind

    return splice(
        contour,
        g_enter,
        g_leave,
        lambda p0, p1: _stretch(knife, k_enter, span, p0, p1, n),
    )


def splice(
    contour: Contour,
    g_enter: float,
    g_leave: float,
    part: Callable[[np.ndarray, np.ndarray], Segs],
) -> Contour:
    """The contour with its stretch from g_enter forward to g_leave (contour
    parameters) replaced by one `cut` element, part(p_enter, p_leave).

    Elements wholly in the stretch go; the two elements it ends in are
    truncated there, each keeping its cubic count; the cut element goes in
    between. Element order and the contour's orientation are kept, so the
    structure depends only on which elements the stretch removes.
    """
    e_leave, u_leave = _locate(contour, g_leave)
    e_enter, u_enter = _locate(contour, g_enter)
    els = contour.elements
    count = len(els)
    # a crossing on an element's very end belongs to its neighbour
    if u_leave >= len(els[e_leave].segs) - 1e-9:
        e_leave, u_leave = (e_leave + 1) % count, 0.0
    if u_enter <= 1e-9:
        e_enter = (e_enter - 1) % count
        u_enter = float(len(els[e_enter].segs))
    p_leave = _element_point(els[e_leave].segs, u_leave)
    p_enter = _element_point(els[e_enter].segs, u_enter)

    knife_part = Element("cut", -1, part(p_enter, p_leave))

    def whole(i: int) -> Element:
        return els[i]

    def head(i: int) -> Element:  # the element up to where it enters the cutter
        return _truncate(els[i], 0.0, u_enter)

    def tail(i: int) -> Element:  # the element from where it leaves the cutter
        return _truncate(els[i], u_leave, float(len(els[i].segs)))

    if e_leave == e_enter and u_leave < u_enter:  # all kept is inside one element
        out = [_truncate(els[e_leave], u_leave, u_enter), knife_part]
    elif e_leave < e_enter:  # the kept stretch does not pass element 0's start
        out = (
            [tail(e_leave)]
            + [whole(i) for i in range(e_leave + 1, e_enter)]
            + [head(e_enter), knife_part]
        )
    else:  # the kept stretch passes element 0's start (or e_leave == e_enter:
        # the cutter bites into one element, which is kept on both sides)
        out = (
            [whole(i) for i in range(e_enter)]
            + [head(e_enter), knife_part, tail(e_leave)]
            + [whole(i) for i in range(e_leave + 1, count)]
        )
    return Contour(out, reversed=contour.reversed)


def cut_piece(piece: Piece, cutter: Segs, n: int) -> list[Contour]:
    """The piece's contours with the cutter taken away (the piece is unchanged).

    The cutter may cross one contour, which is cut; hole contours it swallows
    go. If it crosses none but swallows holes, it lies in the outer contour
    and becomes the hole in their place. CutError if it crosses several
    contours ("multi-contour"), swallows the whole piece ("swallowed"), or
    neither crosses nor swallows anything.
    """
    found = [_transitions(c, cutter) for c in piece.contours]
    if found[0][1]:
        raise CutError("swallowed: the cutter covers the whole piece")
    crossed = [i for i, (hits, _) in enumerate(found) if hits]
    swallowed = {i for i, (_, inside) in enumerate(found) if inside}
    if len(crossed) > 1:
        raise CutError(f"multi-contour: the cutter crosses {len(crossed)} contours")
    if crossed:
        (i,) = crossed
        return [
            _cut(c, cutter, n, *found[i]) if j == i else c
            for j, c in enumerate(piece.contours)
            if j not in swallowed
        ]
    if swallowed:
        kept = [c for j, c in enumerate(piece.contours) if j not in swallowed]
        rest = Piece(piece.ordinal, piece.op, kept)
        add_hole(rest, cutter)
        return rest.contours
    _cut(piece.contours[0], cutter, n, *found[0])  # raises, saying why
    raise AssertionError("unreachable")
