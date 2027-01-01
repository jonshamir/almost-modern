"""Runs of cubics merged into one cubic where one cubic fits in every master.

A run is a stretch of consecutive cubics in one contour, read from the
contour's first on-curve point (so no run wraps past it): lines end runs,
and so does a corner, a knot whose incoming and outgoing handles turn by
more than KNOT_ANGLE_DEG (or where either handle has no length) in any
master. A run merges into one cubic, with the run's end points and end
tangents and its two handle lengths fitted by least squares (`fit_run`),
only if that cubic lies within the tolerance of the run in every master;
the masters then change alike and stay compatible.

The refit changes Knuth's shapes (within the tolerance, 0.25 units in the
build), so it is registered in tools/space/deviations.py with its measured
effect at the anchors (Task 5 of the Phase 3 point-reduction plan).

`fit_run`, `_cubic_segments`, `_draw_segments` and `refit_glyphs` are ported
from the spike's `fit_run`, `_cubic_segments`, `_draw_segments` and
`refit_masters` (tools/check/point_reduction.py). The duplication is
deliberate: the spike is frozen evidence, its numbers made with its own
copy. The port adds four rules: a glyph with no merge is not redrawn; the
knot count is the return value; a zero-length end handle gives no fit (the
spike fell back to the other handle); and a corner ends a run (the spike
had no corner rule, so a corner failed only by distance). It also fits and
measures closer, so that an exact split of one cubic comes back exact:
Gauss-Newton after the spike's six Schneider steps (which leave such a
split 0.5 units off), and each sampled distance refined by Newton's method
on the nearest samples' parameters (the spike's nearest sample alone is up
to half a sample spacing off). Both let more runs merge than in the spike.
"""

from __future__ import annotations

import math

import numpy as np
import ufoLib2
from fontTools.pens.basePen import decomposeQuadraticSegment
from scipy.spatial import cKDTree

# degrees; a knot whose tangents turn by more than this is a corner. In the
# committed masters (2026-12-30) the engine's smooth knots turn by at most
# 1.05° and its corners by at least 4.9°
# (python -m tools.check.knot_angles, notes/evidence/phase3/point-reduction/knot-angles.md).
KNOT_ANGLE_DEG = 2.0
NEAREST = 3  # samples each distance is refined from, between cubics
NEWTON_STEPS = 6  # of each refinement
GN_STEPS = 30  # Gauss-Newton steps at most
BACKTRACK = 8  # halvings of a step that does not lower the cost
CONVERGED = 1e-9  # units; a step that moves nothing farther is the last


def _bez(s: np.ndarray, u: np.ndarray) -> np.ndarray:
    u = u[:, None]
    return (1 - u) ** 3 * s[0] + 3 * (1 - u) ** 2 * u * s[1] + 3 * (1 - u) * u**2 * s[2] + u**3 * s[3]


def _unit(v: np.ndarray) -> np.ndarray | None:
    n = float(np.hypot(*v))
    return v / n if n > 1e-9 else None


def fit_run(run: list[np.ndarray]) -> tuple[np.ndarray, float] | None:
    """One cubic for a run of (4, 2) cubics: the run's end points and end
    tangents kept, the two handle lengths by least squares (Schneider's,
    with Newton reparametrization, then Gauss-Newton), and the distance
    between the cubic and the run (sampled both ways, each sample's
    distance refined). None where an end handle has no length,
    where a handle length comes out ≤ 0, or where the system is singular."""
    p0, p3 = run[0][0], run[-1][3]
    t0, t1 = _unit(run[0][1] - p0), _unit(run[-1][2] - p3)
    if t0 is None or t1 is None:
        return None
    us = np.linspace(0, 1, 33)
    q = np.vstack([_bez(s, us if k == 0 else us[1:]) for k, s in enumerate(run)])
    chord = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    if chord[-1] < 1e-9:
        return None
    u = chord / chord[-1]
    for _ in range(6):
        b = np.stack([(1 - u) ** 3, 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u**2, u**3], axis=1)
        a1, a2 = b[:, 1:2] * t0, b[:, 2:3] * t1
        rhs = q - (b[:, 0:1] + b[:, 1:2]) * p0 - (b[:, 2:3] + b[:, 3:4]) * p3
        M = np.array([[np.sum(a1 * a1), np.sum(a1 * a2)], [np.sum(a1 * a2), np.sum(a2 * a2)]])
        r = np.array([np.sum(a1 * rhs), np.sum(a2 * rhs)])
        try:
            alpha, beta = np.linalg.solve(M, r)
        except np.linalg.LinAlgError:
            return None
        if alpha <= 0 or beta <= 0:
            return None
        s = np.array([p0, p0 + alpha * t0, p3 + beta * t1, p3])
        # Newton step on u
        d1 = 3 * np.stack([(1 - u) ** 2, 2 * (1 - u) * u, u**2], axis=1) @ np.diff(s, axis=0)
        d2 = 6 * np.stack([1 - u, u], axis=1) @ np.diff(s, n=2, axis=0)
        e = _bez(s, u) - q
        num = np.sum(e * d1, axis=1)
        den = np.sum(d1 * d1, axis=1) + np.sum(e * d2, axis=1)
        u = np.clip(u - np.where(np.abs(den) > 1e-12, num / den, 0), 0, 1)
    found = _gauss_newton(q, p0, t0, p3, t1, alpha, beta, u)
    if found is None:
        return None
    alpha, beta = found
    if alpha <= 0 or beta <= 0:
        return None
    s = np.array([p0, p0 + alpha * t0, p3 + beta * t1, p3])
    d_a = _distance(q, [s], 2049)
    d_b = _distance(_bez(s, np.linspace(0, 1, 257)), run, 513)
    return s, max(d_a, d_b)


def _gauss_newton(q, p0, t0, p3, t1, alpha, beta, u):
    """(alpha, beta) refined from Schneider's estimate by Gauss-Newton on
    the sum of squared distances between the samples q and the cubic at
    their parameters u, the u's moving with the handles (each eliminated
    from the normal equations), so that it converges where Schneider's
    alternation crawls (an exact split of one cubic needs hundreds of its
    steps); None where the system is singular."""
    theta = np.array([alpha, beta], dtype=float)

    def residuals(theta, u):
        s = np.array([p0, p0 + theta[0] * t0, p3 + theta[1] * t1, p3])
        return s, _bez(s, u) - q

    s, r = residuals(theta, u)
    cost = float(np.sum(r * r))
    for _ in range(GN_STEPS):
        d = 3 * np.stack([(1 - u) ** 2, 2 * (1 - u) * u, u**2], axis=1) @ np.diff(s, axis=0)
        pa = (3 * (1 - u) ** 2 * u)[:, None] * t0
        pb = (3 * (1 - u) * u**2)[:, None] * t1
        dd = np.sum(d * d, axis=1)
        w = np.divide(1, dd, out=np.zeros_like(dd), where=dd > 1e-12)

        def across(v):  # v less its part along the tangent: u_i eliminated
            return v - (np.sum(v * d, axis=1) * w)[:, None] * d

        ca, cb, cr = across(pa), across(pb), across(r)
        M = np.array([[np.sum(ca * ca), np.sum(ca * cb)], [np.sum(ca * cb), np.sum(cb * cb)]])
        g = np.array([np.sum(ca * cr), np.sum(cb * cr)])
        try:
            dtheta = -np.linalg.solve(M, g)
        except np.linalg.LinAlgError:
            return None
        du = -np.sum(d * (r + pa * dtheta[0] + pb * dtheta[1]), axis=1) * w
        if max(np.abs(dtheta).max(), (np.abs(du) * np.sqrt(dd)).max()) < CONVERGED:
            break
        for _ in range(BACKTRACK):  # halve the step until it lowers the cost
            nt, nu = theta + dtheta, np.clip(u + du, 0, 1)
            ns, nr = residuals(nt, nu)
            ncost = float(np.sum(nr * nr))
            if ncost < cost:
                break
            dtheta, du = dtheta / 2, du / 2
        else:
            break
        theta, u, s, r, cost = nt, nu, ns, nr, ncost
    return float(theta[0]), float(theta[1])


def _bez_each(S: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Point, first and second derivative of each cubic S[i] (n, 4, 2) at t[i]."""
    t = t[:, None]
    dS = np.diff(S, axis=1)
    p = (1 - t) ** 3 * S[:, 0] + 3 * (1 - t) ** 2 * t * S[:, 1] + 3 * (1 - t) * t**2 * S[:, 2] + t**3 * S[:, 3]
    d1 = 3 * ((1 - t) ** 2 * dS[:, 0] + 2 * (1 - t) * t * dS[:, 1] + t**2 * dS[:, 2])
    d2 = 6 * ((1 - t) * (dS[:, 1] - dS[:, 0]) + t * (dS[:, 2] - dS[:, 1]))
    return p, d1, d2


def _distance(points: np.ndarray, cubics: list[np.ndarray], density: int) -> float:
    """The largest distance from `points` to the cubics: the nearest
    NEAREST of `density` samples on each cubic (so that a point near a
    joint tries both cubics there; one for one cubic), each refined by
    Newton's method on its cubic's parameter, the nearest result kept
    (never farther than the sample it started from)."""
    ts = np.linspace(0, 1, density)
    dense = np.vstack([_bez(c, ts) for c in cubics])
    near = NEAREST if len(cubics) > 1 else 1
    sampled, k = cKDTree(dense).query(points, k=[*range(1, near + 1)])
    pts = np.repeat(points, near, axis=0)
    k = k.ravel()
    S = np.stack(cubics)[k // density]  # each start's cubic
    t = ts[k % density]
    for _ in range(NEWTON_STEPS):
        p, d1, d2 = _bez_each(S, t)
        e = p - pts
        den = np.sum(d1 * d1, axis=1) + np.sum(e * d2, axis=1)
        step = np.divide(np.sum(e * d1, axis=1), den, out=np.zeros_like(t), where=den > 1e-12)
        t = np.clip(t - step, 0, 1)
    refined = np.hypot(*(_bez_each(S, t)[0] - pts).T).reshape(-1, near)
    return float(np.minimum(sampled, refined).min(axis=1).max())


def _smooth(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether cubic `a` runs into cubic `b` without a corner: both handles
    at the knot have length, and they turn by at most KNOT_ANGLE_DEG."""
    ta, tb = _unit(a[3] - a[2]), _unit(b[1] - b[0])
    if ta is None or tb is None:
        return False
    turn = math.atan2(abs(float(ta[0] * tb[1] - ta[1] * tb[0])), float(ta @ tb))
    return turn <= math.radians(KNOT_ANGLE_DEG)


def _cubic_segments(glyph: ufoLib2.objects.Glyph) -> list[list[np.ndarray]]:
    """A cubic glyph's closed contours as segments, (4, 2) cubics and (2, 2)
    lines, read from its points (so that a closing line of no length in one
    master is still a segment there, as in the others); quadratic pieces
    (pathops writes some) raised to cubics exactly."""
    out = []
    for c in glyph.contours:
        pts = [(np.array((p.x, p.y), dtype=float), p.type) for p in c.points]
        k = next(i for i, (_, t) in enumerate(pts) if t is not None)
        pts = pts[k + 1 :] + pts[: k + 1]  # end on an on-curve point; start after it
        cur = pts[-1][0]
        segs, offs = [], []
        for xy, t in pts:
            if t is None:
                offs.append(xy)
                continue
            if t == "line" or (t in ("move",) and not offs):
                segs.append(np.array([cur, xy]))
            elif t == "curve":
                if len(offs) == 2:
                    segs.append(np.array([cur, offs[0], offs[1], xy]))
                elif len(offs) == 1:
                    segs.append(np.array([cur, cur + 2 / 3 * (offs[0] - cur), xy + 2 / 3 * (offs[0] - xy), xy]))
                else:
                    segs.append(np.array([cur, cur, xy, xy]))
            elif t == "qcurve":
                q = cur
                for cc, e in decomposeQuadraticSegment([tuple(o) for o in offs] + [tuple(xy)]):
                    cc, e = np.array(cc, dtype=float), np.array(e, dtype=float)
                    segs.append(np.array([q, q + 2 / 3 * (cc - q), e + 2 / 3 * (cc - e), e]))
                    q = e
            cur, offs = xy, []
        out.append(segs)
    return out


def _draw_segments(glyph: ufoLib2.objects.Glyph, contours: list[list[np.ndarray]]) -> None:
    """Replace a glyph's contours with segment lists (cubics and lines)."""
    glyph.clearContours()
    pen = glyph.getPen()
    for c in contours:
        pen.moveTo(tuple(c[0][0]))
        for s in c:
            if len(s) == 2:
                pen.lineTo(tuple(s[1]))
            else:
                pen.curveTo(tuple(s[1]), tuple(s[2]), tuple(s[3]))
        pen.closePath()


def _fit_everywhere(runs: list[list[np.ndarray]], tol: float) -> list[np.ndarray] | None:
    """One master's run each: the fitted cubics, or None from the first
    master where fit_run fails or lies farther than `tol`."""
    out = []
    for run in runs:
        f = fit_run(run)
        if f is None or f[1] > tol:
            return None
        out.append(f[0])
    return out


def _check_compatible(name: str | None, segs: list[list[list[np.ndarray]]]) -> None:
    """ValueError unless every master has the first's number of contours,
    of segments in each, and the same kind of segment (line or cubic) at
    each place."""
    for m, s in enumerate(segs[1:], 1):
        if len(s) != len(segs[0]):
            raise ValueError(f"refit {name!r}: master {m} has {len(s)} contours, master 0 {len(segs[0])}")
        for ci, (a, b) in enumerate(zip(segs[0], s)):
            if len(a) != len(b):
                raise ValueError(
                    f"refit {name!r}: contour {ci} has {len(b)} segments in master {m}, {len(a)} in master 0"
                )
            for si, (sa, sb) in enumerate(zip(a, b)):
                if len(sa) != len(sb):
                    kind = {2: "a line", 4: "a cubic"}
                    raise ValueError(
                        f"refit {name!r}: contour {ci} segment {si} is {kind[len(sb)]} in master {m}, "
                        f"{kind[len(sa)]} in master 0"
                    )


def refit_glyphs(glyphs: list[ufoLib2.objects.Glyph], tol: float) -> int:
    """Merge runs of cubics into one cubic wherever fit_run holds within
    `tol` units in every master (`glyphs`, one cubic glyph per master,
    compatible), greedily from each contour's first on-curve point, which
    stays first. In place, all masters alike; a glyph with no merge is left
    untouched. Returns the number of knots merged (once, not per master).
    ValueError, naming the glyph, if the masters differ in their number of
    contours or of segments in a contour."""
    segs = [_cubic_segments(g) for g in glyphs]
    _check_compatible(glyphs[0].name, segs)
    merged = 0
    new = [[] for _ in glyphs]
    for ci in range(len(segs[0])):
        n = len(segs[0][ci])
        out = [[] for _ in glyphs]
        i = 0
        while i < n:
            j, best = i, None
            while (
                len(segs[0][ci][j]) == 4
                and j + 1 < n
                and len(segs[0][ci][j + 1]) == 4
                and all(_smooth(s[ci][j], s[ci][j + 1]) for s in segs)
            ):
                fits = _fit_everywhere([s[ci][i : j + 2] for s in segs], tol)
                if fits is None:
                    break
                best, j = fits, j + 1
            for m, s in enumerate(segs):
                out[m].append(s[ci][i] if best is None else best[m])
            merged += j - i
            i = j + 1
        for m in range(len(glyphs)):
            new[m].append(out[m])
    if merged:
        for g, contours in zip(glyphs, new):
            _draw_segments(g, contours)
    return merged
