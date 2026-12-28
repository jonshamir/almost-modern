"""Quadratic, integer master outlines: the font's coordinates.

    quantize_masters(fonts, max_err)

converts the masters' cubics to quadratics together (fontTools.cu2qu,
interpolatable, within `max_err` font units, contours turned to TrueType's
direction) and rounds every point to an integer, in place. ufo2ft then
compiles them as they are (no conversion of its own, no rounding left to
do), so the glyf table of the default master and every master's deltas hold
exactly these coordinates.

Rounding is to the nearest integer (otRound), checked against the engine's
own outline (the cubics, before conversion): the integer outline's ink may
differ from it only within QUANT_UNITS of its edges (defects()). Plain
rounding moves an edge by up to 0.7 units, but two places magnify that:

- a cusp, where the outline turns back on itself and the two curves leave
  a point in the same direction (the engine's join at a concave knot runs
  backwards, tangent to the offsets it joins). Rounding turns the first
  point beside it by up to 0.7/L radians (L its distance), and if the
  outgoing curve turns past the incoming one the two cross a unit or so out:
  a speck of reversed winding, a pinhole in the ink (cmr10's Sigma).
- a crotch, where two contours cross at a shallow angle (the B's bowls): the
  crossing moves along them by the edge's move over the angle's sine.

Where plain rounding leaves a defect, repair() moves points near it to
another of their four integer neighbours (floor or ceiling in x and y)
until none is left: no point moves more than a unit from its float place.
"""

from __future__ import annotations

import math

import numpy as np
from fontTools.cu2qu.ufo import fonts_to_quadratic
from fontTools.misc.roundTools import otRound
from fontTools.pens.basePen import BasePen
from scipy.ndimage import binary_dilation, label

from tools.check.compare import LOOSE_RES, TIGHT_RES, _boundary
from tools.check.raster import FLATTEN_STEPS, winding
from tools.geom.bezier import flatten

QUANT_UNITS = 1.5  # the integer outline's ink may differ from the engine's this near its edges
# pixels per unit at which defects() compares: the tight check's and the
# loose check's (one pixel per unit, as METAFONT's at 2000 px/em, whose pixel
# centres an integer edge never passes through: a sliver under a unit thick
# that the float outline draws between two centres, the integer outline can
# widen to a whole row of them, the B's crotch)
RESOLUTIONS = (TIGHT_RES, LOOSE_RES)
WINDOW = 16.0  # units around a defect that repair() looks at
REACH = 8.0  # units from a defect within which repair() moves points
PASSES = 4  # greedy passes over the points near one defect


class _Polys(BasePen):
    """Closed polylines of a glyph: FLATTEN_STEPS chords per curve (cubic or
    quadratic), one per line."""

    def __init__(self):
        super().__init__(None)
        self.polys: list[np.ndarray] = []
        self._pts: list[np.ndarray] = []

    def _moveTo(self, p):
        self._pts = [np.array([p], dtype=float)]

    def _lineTo(self, p):
        self._pts.append(np.array([p], dtype=float))

    def _curveToOne(self, p1, p2, p3):
        s = np.array([[self._getCurrentPoint(), p1, p2, p3]], dtype=float)
        self._pts.append(flatten(s, FLATTEN_STEPS)[1:])

    def _qCurveToOne(self, p1, p2):
        p0 = np.array(self._getCurrentPoint(), dtype=float)
        c, p2 = np.array(p1, dtype=float), np.array(p2, dtype=float)
        t = np.linspace(0, 1, FLATTEN_STEPS + 1)[1:, None]
        self._pts.append((1 - t) ** 2 * p0 + 2 * (1 - t) * t * c + t**2 * p2)

    def _closePath(self):
        if self._pts:
            pts = np.vstack(self._pts)
            self.polys.append(np.vstack([pts, pts[:1]]))
        self._pts = []

    _endPath = _closePath


def glyph_polygons(glyph) -> list[np.ndarray]:
    """A ufoLib2 glyph's contours as closed polylines (cubic or quadratic)."""
    pen = _Polys()
    glyph.draw(pen)
    return pen.polys


def _window(polys: list[np.ndarray], margin: float = 3.0) -> tuple[float, float, float, float]:
    """A box in units that holds the polylines, `margin` around them."""
    pts = np.vstack(polys)
    lo, hi = pts.min(axis=0) - margin, pts.max(axis=0) + margin
    return float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])


def _pixels(window, res: float) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = window
    return (
        int(math.floor(x0 * res)),
        int(math.floor(y0 * res)),
        int(math.ceil(x1 * res)),
        int(math.ceil(y1 * res)),
    )


def _disc(r: float) -> np.ndarray:
    n = int(math.floor(r))
    y, x = np.mgrid[-n : n + 1, -n : n + 1]
    return x * x + y * y <= r * r


def defects(
    ref: list[np.ndarray], polys: list[np.ndarray], window=None, limit: float = QUANT_UNITS
) -> list[tuple[float, np.ndarray, tuple[int, int, int, int]]]:
    """Per resolution of RESOLUTIONS, (res, mask, box): the pixels where the
    ink of `polys` differs from that of `ref` (nonzero winding) farther than
    `limit` units from `ref`'s edge, on `window` (units; default one that
    holds both outlines)."""
    if window is None:
        window = _window(ref + polys)
    out = []
    for res in RESOLUTIONS:
        box = _pixels(window, res)
        a = winding(ref, res, box) != 0
        b = winding(polys, res, box) != 0
        edge = _boundary(a) | _boundary(~a)
        near = binary_dilation(edge, structure=_disc(limit * res))
        out.append((res, (a != b) & ~near, box))
    return out


def _count(found) -> int:
    return int(sum(mask.sum() for _, mask, _ in found))


Contours = list[list[tuple[float, float]]]


def _polys(contours: list[list[tuple[float, float]]], on: list[list[bool]]) -> list[np.ndarray]:
    """TrueType contours (on-curve flags, implied on-curves between two
    off-curve points) as closed polylines."""
    pen = _Polys()
    for pts, flags in zip(contours, on):
        if not pts:
            continue
        # start from an on-curve point, or an implied one
        n = len(pts)
        k = next((i for i in range(n) if flags[i]), None)
        if k is None:
            start = tuple((np.array(pts[-1]) + np.array(pts[0])) / 2)
            order = list(range(n))
        else:
            start = pts[k]
            order = [(k + 1 + i) % n for i in range(n)]
        pen.moveTo(start)
        offs = []
        for i in order:
            if flags[i]:
                pen.qCurveTo(*offs, pts[i]) if offs else pen.lineTo(pts[i])
                offs = []
            else:
                offs.append(pts[i])
        if offs:
            pen.qCurveTo(*offs, start)
        pen.closePath()
    return pen.polys


def _worst(found) -> np.ndarray | None:
    """The pixel centres (units) of the largest connected defect, None if none."""
    best = None
    for res, mask, box in found:
        if not mask.any():
            continue
        lab, _ = label(mask, structure=np.ones((3, 3)))
        sizes = np.bincount(lab.ravel())[1:]
        k = int(np.argmax(sizes)) + 1
        if best is None or sizes[k - 1] / res**2 > best[0]:
            js, iis = np.nonzero(lab == k)
            best = (sizes[k - 1] / res**2, np.column_stack([(box[0] + iis + 0.5) / res, (box[3] - js - 0.5) / res]))
    return None if best is None else best[1]


def repair(
    ref: list[np.ndarray], floats: Contours, on: list[list[bool]], q: Contours, limit: float = QUANT_UNITS
) -> tuple[Contours, int]:
    """`q` (the rounded `floats`) with points near each defect moved to other
    integer neighbours of their float places, greedily, while that lowers the
    defect pixels in a window about it. Returns the contours and the number
    of defect pixels left."""
    q = [list(c) for c in q]
    found = defects(ref, _polys(q, on), limit=limit)
    tried: set = set()
    while (spot := _worst(found)) is not None:
        key = tuple(np.round(spot.mean(axis=0)).astype(int))
        if key in tried:
            break  # this defect would not go
        tried.add(key)
        lo, hi = spot.min(axis=0) - WINDOW, spot.max(axis=0) + WINDOW
        window = (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))

        def score(cs: Contours) -> int:
            return _count(defects(ref, _polys(cs, on), window, limit))

        near = sorted(
            (float(np.hypot(*(spot - np.array(p)).T).min()), ci, pi)
            for ci, pts in enumerate(floats)
            for pi, p in enumerate(pts)
        )
        near = [(d, ci, pi) for d, ci, pi in near if d <= REACH]
        best = score(q)
        for _ in range(PASSES):
            improved = False
            for _, ci, pi in near:
                fx, fy = floats[ci][pi]
                for cand in sorted(
                    {(x, y) for x in (math.floor(fx), math.ceil(fx)) for y in (math.floor(fy), math.ceil(fy))}
                ):
                    if cand == q[ci][pi]:
                        continue
                    trial = [list(c) for c in q]
                    trial[ci][pi] = cand
                    s = score(trial)
                    if s < best:
                        best, q, improved = s, trial, True
                if best == 0:
                    break
            if best == 0 or not improved:
                break
        found = defects(ref, _polys(q, on), limit=limit)
    return q, _count(found)


def quantize_glyph(ref: list[np.ndarray], floats: Contours, on: list[list[bool]]) -> tuple[Contours, int]:
    """A glyph's quadratic contours rounded (otRound), then repaired against
    `ref` (the engine's outline as polylines): (integer contours, defect
    pixels left)."""
    q = [[(otRound(x), otRound(y)) for x, y in pts] for pts in floats]
    if not ref:
        return q, 0
    return repair(ref, floats, on, q)


def _contours(glyph) -> tuple[Contours, list[list[bool]]]:
    return (
        [[(p.x, p.y) for p in c.points] for c in glyph.contours],
        [[p.type is not None for p in c.points] for c in glyph.contours],
    )


def quantize_masters(fonts, max_err: float, workers: int | None = None) -> dict[tuple[int, str], int]:
    """The masters' glyphs (ufoLib2 fonts, cubic) converted to quadratic
    together, within `max_err` font units, in TrueType's direction, and
    rounded by quantize_glyph against their cubic outlines, in place, one
    glyph per job in the pool. Returns the defect pixels left, by (master
    index, glyph name), for the glyphs that keep any. `workers`: the pool's
    size (default all cores but two); 1 runs in this process."""
    from tools.space.pool import run_parallel

    refs = [{g.name: glyph_polygons(g) for g in font} for font in fonts]
    fonts_to_quadratic(fonts, max_err=max_err, reverse_direction=True, remember_curve_type=False)
    keys, jobs = [], []
    for m, font in enumerate(fonts):
        for glyph in font:
            floats, on = _contours(glyph)
            keys.append((m, glyph.name))
            jobs.append((quantize_glyph, (refs[m][glyph.name], floats, on), {}))
    if workers == 1:
        results = [fn(*args, **kwargs) for fn, args, kwargs in jobs]
    else:
        done = run_parallel(jobs, workers, quiet=True)
        bad = [f"{name} of master {m}: {r.error}" for (m, name), r in zip(keys, done) if not r.ok]
        if bad:
            raise RuntimeError("quantizing " + "; ".join(bad))
        results = [r.value for r in done]
    left = {}
    for (m, name), (q, n) in zip(keys, results):
        for contour, pts in zip(fonts[m][name].contours, q):
            for p, (x, y) in zip(contour.points, pts):
                p.x, p.y = x, y
        if n:
            left[(m, name)] = n
    return left
