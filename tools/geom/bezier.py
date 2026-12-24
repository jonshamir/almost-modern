"""Cubic Bézier toolkit for the outline engine.

A cubic is an array (4, 2) of [p0, c1, c2, p3]; `Segs` is (n, 4, 2), in font
units. Every constructor returns a segment count set by its arguments alone,
never by the geometry, so that font masters stay point-compatible.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from tools.mfrun.analysis import _dist_to_polyline
from tools.mfrun.spy import Knot

Segs = np.ndarray

TINY = 1e-3  # units; a shorter derivative or control vector has no direction
FIT_SAMPLES = 16
OFFSET_SOLVES = 5  # least squares solves per piece in fit_offset()
CHECK_SAMPLES = 129  # points per curve when fit_offset() judges a solve
FIT_PASSES = 100  # reparameterisations in fit_points()
FLAT = 0.1  # units; intersect() subdivides until a piece is this close to its chord
MIN_SIZE = 0.01  # units; intersect() stops splitting nearly tangent pieces here
OVERLAP = 2e-4  # units; unit-long stretches this close coincide (MetaPost: 6e-5)
MERGE = 0.05  # units; intersect() hits farther apart than this are never one


def knots_to_segs(knots: list[Knot], cyclic: bool, scale: float) -> Segs:
    """The cubics of a MetaPost path, with coordinates multiplied by `scale`."""
    n = len(knots)
    segs = [
        (knots[i][0], knots[i][2], knots[(i + 1) % n][1], knots[(i + 1) % n][0])
        for i in range(n if cyclic else n - 1)
    ]
    return np.array(segs, dtype=float).reshape(-1, 4, 2) * scale


def point(s: np.ndarray, t: float | np.ndarray) -> np.ndarray:
    """B(t): (2,) for a scalar t, (len(t), 2) for an array."""
    t = np.asarray(t, dtype=float)[..., None]
    u = 1 - t
    return u**3 * s[0] + 3 * u**2 * t * s[1] + 3 * u * t**2 * s[2] + t**3 * s[3]


def deriv(s: np.ndarray, t: float | np.ndarray) -> np.ndarray:
    t = np.asarray(t, dtype=float)[..., None]
    u = 1 - t
    d = 3 * np.diff(s, axis=0)
    return u**2 * d[0] + 2 * u * t * d[1] + t**2 * d[2]


def subseg(s: np.ndarray, t0: float, t1: float) -> np.ndarray:
    """The part of `s` from t0 to t1 as a cubic (reversed if t0 > t1)."""

    def blossom(a: float, b: float, c: float) -> np.ndarray:
        p = s
        for t in (a, b, c):
            p = (1 - t) * p[:-1] + t * p[1:]
        return p[0]

    return np.array(
        [
            blossom(t0, t0, t0),
            blossom(t0, t0, t1),
            blossom(t0, t1, t1),
            blossom(t1, t1, t1),
        ]
    )


def split(s: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray]:
    return subseg(s, 0.0, t), subseg(s, t, 1.0)


def flatten(segs: Segs, steps: int = 16) -> np.ndarray:
    """Polyline with `steps` chords per cubic, the final end point included.

    So its first and last points coincide when the path is closed. Each
    segment is taken to start where the one before it ends.
    """
    t = np.linspace(0, 1, steps, endpoint=False)
    return np.vstack([point(s, t) for s in segs] + [segs[-1:, 3]])


def unit_tangent(
    s: np.ndarray, t: float, fallback: np.ndarray | None = None
) -> np.ndarray:
    """Direction of travel at t, never NaN.

    Where the derivative vanishes, take the control polygon, seen from the
    nearer end (at an end this is the limit of the tangent), then `fallback`,
    then +x.
    """
    s = np.asarray(s, dtype=float)
    if t <= 0.5:
        legs = (s[1] - s[0], s[2] - s[0], s[3] - s[0])
    else:
        legs = (s[3] - s[2], s[3] - s[1], s[3] - s[0])
    if 0 < t < 1:
        legs = (s[3] - s[0], *legs)
    for v in (deriv(s, t), *legs):
        length = np.hypot(*v)
        if length > TINY:
            return v / length
    return np.array((1.0, 0.0) if fallback is None else fallback, dtype=float)


def _chord_params(pts: np.ndarray) -> np.ndarray:
    """0..1 by cumulative chord length; all zero if the points coincide."""
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    return d / d[-1] if d[-1] > 0 else d


def _bernstein(u: np.ndarray) -> np.ndarray:
    v = 1 - u
    return np.stack([v**3, 3 * v**2 * u, 3 * v * u**2, u**3])


def _nearer_params(s: np.ndarray, q: np.ndarray, u: np.ndarray) -> np.ndarray:
    """One Newton step of each u toward the point of `s` nearest its sample q."""
    d = 3 * np.diff(s, axis=0)
    diff, first = point(s, u) - q, deriv(s, u)
    second = 2 * ((1 - u)[:, None] * (d[1] - d[0]) + u[:, None] * (d[2] - d[1]))
    slope = (first**2).sum(1) + (diff * second).sum(1)
    move = np.divide(
        (diff * first).sum(1), slope, out=np.zeros_like(u), where=slope > 0
    )
    return np.clip(u - move, 0, 1)


def fit_offset(
    s: np.ndarray,
    r: float,
    k: int,
    fallback: np.ndarray | Callable[[float], np.ndarray] | None = None,
) -> Segs:
    """`k` cubics offset from `s` by `r` to the right of travel.

    `s` is split at equal t. Each piece keeps the exact offset end points and
    the source's end tangent directions; the two handle lengths are a linear
    least squares fit to exact offset samples, at chord-length parameters first
    and then re-solved as the parameters move toward the samples' nearest points
    on the fitted cubic (OFFSET_SOLVES solves in all). The solve whose curve
    lies nearest the exact offset, measured both ways, is kept: a later one can
    overshoot between the samples while fitting them better. A length comes out negative where r exceeds the radius of curvature, as the
    exact offset runs backwards there. `fallback` is the direction of travel
    to assume where a piece is too short to have one: a single direction (if
    `s` is a single point, say), or a function of the parameter of `s`.
    """
    out = np.empty((k, 4, 2))
    for i in range(k):
        part = subseg(s, i / k, (i + 1) / k)
        if callable(fallback):
            at0, at1 = fallback(i / k), fallback((i + 1) / k)
        else:
            at0 = at1 = fallback
        d0 = unit_tangent(part, 0.0, at0)
        d1 = unit_tangent(part, 1.0, at1)

        def direction(t: float) -> np.ndarray:
            """Of travel at t on the part."""
            spare = fallback((i + t) / k) if callable(fallback) else d0
            return unit_tangent(part, t, spare)

        def offset(t: float, d: np.ndarray) -> np.ndarray:
            return point(part, t) + r * np.array((d[1], -d[0]))

        q0, q3 = offset(0.0, d0), offset(1.0, d1)
        inner = np.linspace(0, 1, FIT_SAMPLES + 2)[1:-1]
        q = np.array([offset(t, direction(t)) for t in inner])
        dense = np.linspace(0, 1, CHECK_SAMPLES)
        exact = np.array([offset(t, direction(t)) for t in dense])
        best_error = np.inf
        u = _chord_params(np.vstack([q0, q, q3]))[1:-1]
        for solve in range(OFFSET_SOLVES):
            if solve:
                u = _nearer_params(fit, q, u)
            b = _bernstein(u)
            # q = (b0 + b1) q0 + (b2 + b3) q3 + (b1 d0) a0 - (b2 d1) a1
            matrix = np.column_stack(
                [np.outer(b[1], d0).ravel(), np.outer(-b[2], d1).ravel()]
            )
            rest = q - np.outer(b[0] + b[1], q0) - np.outer(b[2] + b[3], q3)
            a0, a1 = np.linalg.lstsq(matrix, rest.ravel(), rcond=None)[0]
            fit = np.array([q0, q0 + a0 * d0, q3 - a1 * d1, q3])
            curve = point(fit, dense)
            error = max(
                _dist_to_polyline(exact, curve, False).max(),
                _dist_to_polyline(curve, exact, False).max(),
            )
            if error < best_error:
                out[i], best_error = fit, error
    return out


def arc(c: np.ndarray, r: float, a0: float, sweep: float, m: int) -> Segs:
    """A circular arc as `m` cubics; angles in radians, counter-clockwise."""
    theta = sweep / m
    a = a0 + theta * np.arange(m + 1)
    radial = np.column_stack([np.cos(a), np.sin(a)])
    p = np.asarray(c, dtype=float) + r * radial
    h = 4 / 3 * np.tan(theta / 4) * r * np.column_stack([-radial[:, 1], radial[:, 0]])
    return np.stack([p[:-1], p[:-1] + h[:-1], p[1:] - h[1:], p[1:]], axis=1)


def _fit_controls(q0: np.ndarray, q3: np.ndarray, q: np.ndarray) -> np.ndarray:
    """The cubic from q0 to q3 nearest the samples q, both controls free.

    Least squares at chord-length parameters, then again each time the
    parameters have moved toward the samples' nearest points on the curve.
    """
    # Solve for departures from the straight cubic, so that a rank deficient
    # system (all samples coincide) leaves it straight.
    line = np.array([q0, q0 + (q3 - q0) / 3, q0 + 2 * (q3 - q0) / 3, q3])
    u = _chord_params(np.vstack([q0, q, q3]))[1:-1]
    best, best_error = line, np.inf
    for _ in range(FIT_PASSES):
        b = _bernstein(u)
        e = np.linalg.lstsq(b[1:3].T, q - b.T @ line, rcond=None)[0]
        s = line + np.vstack([(0, 0), e, (0, 0)])
        error = ((point(s, u) - q) ** 2).sum()
        if error < best_error:
            best, best_error = s, error
        u = _nearer_params(s, q, u)
    return best


def fit_points(pts: np.ndarray, n: int) -> Segs:
    """`n` cubics through a sampled curve, its two ends exact.

    The joints divide the samples' polyline into equal lengths. Each cubic's
    two controls are free (no tangent continuity is forced, so a corner that
    falls on a joint stays sharp).
    """
    pts = np.asarray(pts, dtype=float)
    u = _chord_params(pts)

    def at(v: np.ndarray) -> np.ndarray:
        return np.column_stack([np.interp(v, u, pts[:, 0]), np.interp(v, u, pts[:, 1])])

    cuts = np.linspace(0, 1, n + 1) * u[-1]
    joints = at(cuts)
    joints[0], joints[-1] = pts[0], pts[-1]
    out = np.empty((n, 4, 2))
    for i in range(n):
        q0, q3 = joints[i], joints[i + 1]
        inner = pts[(u > cuts[i]) & (u < cuts[i + 1])]
        if len(inner) < 4:  # too few to fix two controls: sample the polyline
            inner = at(np.linspace(cuts[i], cuts[i + 1], 10)[1:-1])
        out[i] = _fit_controls(q0, q3, inner)
    return out


def _flatness(s: np.ndarray) -> float:
    """How far the controls are from a uniformly travelled straight cubic."""
    third = (s[3] - s[0]) / 3
    return max(np.hypot(*(s[1] - s[0] - third)), np.hypot(*(s[3] - s[2] - third)))


def _size(s: np.ndarray) -> float:
    return max(np.hypot(*(c - s[0])) for c in s[1:])


def _outside_fat_line(p: np.ndarray, q: np.ndarray, tol: float) -> bool:
    """Whether q's controls all lie beyond the strip that holds p along its chord."""
    chord = p[3] - p[0]
    length = np.hypot(*chord)
    if length == 0:
        return False
    normal = np.array((-chord[1], chord[0])) / length
    dp, dq = (p - p[0]) @ normal, (q - p[0]) @ normal
    return bool(dq.min() > dp.max() + tol or dq.max() < dp.min() - tol)


def _heading(s: np.ndarray) -> tuple[float, float] | None:
    """(angle, spread): every tangent is within `spread` of `angle` or its reverse.

    None for a point. The derivative stays in the cone of the control polygon's
    legs; if they do not fit in a half plane it may point anywhere.
    """
    legs = np.diff(s, axis=0)
    legs = legs[np.hypot(*legs.T) > 1e-9]
    if not len(legs):
        return None
    angles = np.arctan2(legs[:, 1], legs[:, 0])
    turn = (angles - angles[0] + np.pi) % (2 * np.pi) - np.pi
    low, high = turn.min(), turn.max()
    spread = (high - low) / 2 if high - low < np.pi - 1e-9 else np.pi / 2
    return float(angles[0] + (low + high) / 2), float(spread)


def _may_cross_twice(p: np.ndarray, q: np.ndarray) -> bool:
    """Two crossings need parallel tangents somewhere (mean value theorem)."""
    a, b = _heading(p), _heading(q)
    if a is None or b is None:
        return False
    between = (a[0] - b[0] + np.pi / 2) % np.pi - np.pi / 2
    return bool(abs(between) <= a[1] + b[1] + 1e-9)


def _lies_on(q: np.ndarray, a: np.ndarray, t0: float, t1: float, tol: float) -> bool:
    """Whether the piece q runs along the cubic a, near a's parameters t0..t1."""
    samples = point(q, np.linspace(0, 1, 5))
    start, chord = point(a, t0), point(a, t1) - point(a, t0)
    along = (samples - start) @ chord / max(chord @ chord, 1e-12)
    u = np.clip(t0 + along * (t1 - t0), 0, 1)
    for _ in range(8):
        u = _nearer_params(a, samples, u)
    return bool(np.hypot(*(point(a, u) - samples).T).max() <= tol)


def _closest_on_chords(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    """(distance, ta, tb) of the closest points of the chords of two cubics."""
    p, r = a[0], a[3] - a[0]
    q, s = b[0], b[3] - b[0]
    denom = r[0] * s[1] - r[1] * s[0]
    if denom != 0:
        w = q - p
        ta = (w[0] * s[1] - w[1] * s[0]) / denom
        tb = (w[0] * r[1] - w[1] * r[0]) / denom
        if 0 <= ta <= 1 and 0 <= tb <= 1:
            return 0.0, ta, tb

    def project(x, origin, v):
        vv = v @ v
        t = min(max((x - origin) @ v / vv, 0.0), 1.0) if vv > 0 else 0.0
        return float(np.hypot(*(x - origin - t * v))), t

    best = []
    for end in (0.0, 1.0):
        d, tb = project(p + end * r, q, s)
        best.append((d, end, tb))
        d, ta = project(q + end * s, p, r)
        best.append((d, ta, end))
    return min(best)


def _newton(
    a: np.ndarray, b: np.ndarray, ta: float, tb: float, tol: float
) -> tuple[float, float] | None:
    """Refine a crossing; None if there is none near, or the curves only touch."""
    for _ in range(50):
        f = point(a, ta) - point(b, tb)
        if np.hypot(*f) <= tol * 1e-3:
            break
        jac = np.column_stack([deriv(a, ta), -deriv(b, tb)])
        step = np.linalg.lstsq(jac, -f, rcond=None)[0]
        ta = min(max(ta + step[0], 0.0), 1.0)
        tb = min(max(tb + step[1], 0.0), 1.0)
    if np.hypot(*(point(a, ta) - point(b, tb))) > tol:
        return None
    da, db = unit_tangent(a, ta), unit_tangent(b, tb)
    if abs(da[0] * db[1] - da[1] * db[0]) < 1e-6:  # tangential touch or overlap
        return None
    return float(ta), float(tb)


def _crossings(a: np.ndarray, b: np.ndarray, tol: float) -> list[tuple[float, float]]:
    """(ta, tb) candidates of two cubics, possibly with repeats.

    Pieces are split until both are nearly straight and, so that no leaf pair
    holds two crossings, until their directions differ or they are tiny.
    """
    out = []
    stack = [(a, 0.0, 1.0, b, 0.0, 1.0)]
    while stack:
        p, p0, p1, q, q0, q1 = stack.pop()
        if np.any(p.min(0) > q.max(0) + tol) or np.any(q.min(0) > p.max(0) + tol):
            continue
        if _outside_fat_line(p, q, tol) or _outside_fat_line(q, p, tol):
            continue
        fp, fq = _flatness(p), _flatness(q)
        flat = fp <= FLAT and fq <= FLAT
        parallel = flat and _may_cross_twice(p, q)
        sp, sq = _size(p), _size(q)
        # an overlapping stretch has no crossings; a long one may carry noise
        within = max(tol, OVERLAP) if sq >= 1 else tol
        if parallel and _lies_on(q, a, p0, p1, within):
            continue
        # the t-width limit only guards against non-finite or huge input
        deep = max(p1 - p0, q1 - q0) < 1e-9
        if deep or (flat and (not parallel or max(sp, sq) <= MIN_SIZE)):
            dist, s, t = _closest_on_chords(p, q)
            if dist <= fp + fq + tol:
                hit = _newton(a, b, p0 + s * (p1 - p0), q0 + t * (q1 - q0), tol)
                if hit:
                    out.append(hit)
        elif sp >= sq if flat else fp >= fq:
            m = (p0 + p1) / 2
            left, right = split(p, 0.5)
            stack += [(left, p0, m, q, q0, q1), (right, m, p1, q, q0, q1)]
        else:
            m = (q0 + q1) / 2
            left, right = split(q, 0.5)
            stack += [(p, p0, p1, left, q0, m), (p, p0, p1, right, m, q1)]
    return out


def _distance(s: np.ndarray, x: np.ndarray, t: float) -> float:
    """Distance from x to the cubic s, searching from the parameter t."""
    u, q = np.array([t]), x[None]
    for _ in range(8):
        u = _nearer_params(s, q, u)
    return float(np.hypot(*(point(s, u) - q)[0]))


def distance_to(s: np.ndarray, x: np.ndarray, samples: int = 64) -> float:
    """Distance from the point x to the cubic s: Newton steps from the nearest
    of `samples` + 1 points along it."""
    t = np.linspace(0, 1, samples + 1)
    start = t[np.argmin(np.hypot(*(point(s, t) - x).T))]
    return _distance(s, np.asarray(x, float), float(start))


def intersect(a: Segs, b: Segs, tol: float = 1e-6) -> list[tuple[int, float, int, float]]:
    """All crossings of two paths as (i, ta, j, tb), sorted by (i, ta).

    A crossing at a knot is reported once, on either of the two segments.
    Tangential touches and overlapping stretches are not reported.
    """
    hits = sorted(
        (i, ta, j, tb)
        for i, sa in enumerate(a)
        for j, sb in enumerate(b)
        for ta, tb in _crossings(sa, sb, tol)
    )

    def near(x: float, y: float, segs: Segs) -> bool:
        """Path parameters (segment index + t) less than half a segment apart."""
        d = abs(x - y)
        if np.allclose(segs[0, 0], segs[-1, 3]):
            d = min(d, len(segs) - d)
        return d < 0.5

    def same(first: tuple, second: tuple) -> bool:
        """One contact: close, and the curves do not part between the two hits."""
        i, ta, j, tb = first
        k, tc, m, td = second
        p, q = point(a[i], ta), point(a[k], tc)
        if not (
            np.hypot(*(p - q)) < MERGE
            and near(i + ta, k + tc, a)
            and near(j + tb, m + td, b)
        ):
            return False
        mid = (p + q) / 2
        return (
            min(_distance(a[i], mid, ta), _distance(a[k], mid, tc)) <= tol
            and min(_distance(b[j], mid, tb), _distance(b[m], mid, td)) <= tol
        )

    out: list[tuple[int, float, int, float]] = []
    for hit in hits:
        if not any(same(hit, other) for other in out):
            out.append(hit)
    return out
