"""Quadratic, integer master outlines: the font's coordinates.

    quantize_fonts(fonts, max_err, model=master_model(doc), tolerances=, refit=, cache=)

converts the masters' cubics to quadratics together (fontTools.cu2qu,
interpolatable, within `max_err` font units, contours turned to TrueType's
direction) and rounds them, in place. ufo2ft then compiles them as they are
(no conversion of its own, no rounding left to do), so that the font at
each master's location has exactly these coordinates. quantize_masters is
the same, returning only the defects left.

It works glyph by glyph: each glyph with contours is one job
(tools.build.convert.convert_glyph) in the pool, in every master at once.
The job refits runs of cubics within `refit` units (tools.build.refit, if
set), converts at the glyph's own tolerance (`tolerances`, by name, else
`max_err`) and rounds (quantize_across) against the cubics as they came,
before the refit. With `cache` (a directory) each result is kept by a
digest of the job's inputs and of this code (convert.glyph_key): hits are
read in this process and only the misses go to the pool. A cached result is
the computed one's pickle, so the bytes are the same either way, with one
worker or several. The report (QuantizeReport) gives the tolerances, the
glyphs computed and cached, the jobs' CPU seconds (cached ones as they
were computed) and the knots the refit merged.

A delta is a whole number. At a master that takes a fraction of other
masters' deltas (one inside their regions of the variation model), those
fractions give a base S, and its coordinates are S plus whole numbers:
varLib's delta for it is then exactly those numbers (quantize_across). With
only whole weights (two masters, or masters on a grid) S is an integer and
so are all the coordinates.

Rounding is to the nearest such value (otRound), checked against the
engine's own outline (the cubics, before conversion) as the tight check
measures against the paint: the boundaries of the two inks may lie no
farther than QUANT_UNITS apart (defects()). Plain rounding moves an edge by
up to 0.7 units, but three places magnify that:

- a cusp, where the outline turns back on itself and the two curves leave
  a point in the same direction (the engine's join at a concave knot runs
  backwards, tangent to the offsets it joins). Rounding turns the first
  point beside it by up to 0.7/L radians (L its distance), and if the
  outgoing curve turns past the incoming one the two cross a unit or so out:
  a speck of reversed winding, a pinhole in the ink (cmr10's Sigma).
- a crotch, where two contours cross at a shallow angle (the B's bowls): the
  crossing moves along them by the edge's move over the angle's sine, and a
  sliver of ink under a pixel thick can open into a slit.
- the tip of a narrow cut, the same: the white wedge between a stem and a
  stroke leaving it at a shallow angle (an M's, a nine's) grows or shrinks
  along its length; the points that place it can be far away, at the ends
  of the two edges.

And where the engine's outline is near the tight check's tolerance already
(cmbx5's #, %, + and /: 1.8 units from the paint), half a unit of rounding
takes it past (2.06): given the characters (quantize_masters' `chars`, as
the build passes them), defects() holds the rounded outline to the tight
check of their logged paint too.

Where plain rounding leaves a defect, repair() moves the points whose sides
pass near it to another of their four neighbours (floor or ceiling in x and
y), one at a time and then two at once (two contours crossing: the slanted
B's crotch), until none is left: no point moves more than a unit from its
float place.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fontTools.misc.roundTools import otRound
from fontTools.pens.basePen import BasePen
from scipy.ndimage import distance_transform_edt, label

from tools.check.compare import LOOSE_RES, TIGHT_RES, TIGHT_UNITS, _boundary
from tools.check.raster import FLATTEN_STEPS, paint, winding
from tools.geom.bezier import flatten

QUANT_UNITS = 1.5  # how far the rounded outline's edges may lie from the engine's
UPM = 2000  # the units of QUANT_UNITS, RESOLUTIONS, WINDOW and REACH (the check's); a
# font at another UPM scales them (upm=)
# pixels per unit at which defects() compares: the tight check's and the
# loose check's (one pixel per unit, as METAFONT's at 2000 px/em, whose pixel
# centres an integer edge never passes through: a sliver under a unit thick
# that the float outline draws between two centres, the integer outline can
# widen to a whole row of them, the B's crotch)
RESOLUTIONS = (TIGHT_RES, LOOSE_RES)
WINDOW = 16.0  # units around a defect that repair() looks at
REACH = 8.0  # units from a defect within which a point's sides pass for repair() to move it
PASSES = 4  # greedy passes over the points near one defect
PAIRS = 8  # the nearest points whose pairs repair() tries when single moves stop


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


class PaintInk:
    """A character's logged paint (the tight check's reference) as ink at
    TIGHT_RES on a pixel box of the check's grid."""

    def __init__(self, ch):
        self.ch = ch

    def __call__(self, box: tuple[int, int, int, int]) -> np.ndarray:
        return paint(self.ch, TIGHT_RES, box).ink


class PolygonInk:
    """Closed polylines (UPM units) as ink at TIGHT_RES: a reference for tests."""

    def __init__(self, polys: list[np.ndarray]):
        self.polys = polys

    def __call__(self, box: tuple[int, int, int, int]) -> np.ndarray:
        return winding(self.polys, TIGHT_RES, box) != 0


def defects(
    ref: list[np.ndarray],
    polys: list[np.ndarray],
    window=None,
    limit: float = QUANT_UNITS,
    upm: int = UPM,
    reference=None,
) -> list[tuple[float, np.ndarray, tuple[int, int, int, int]]]:
    """Per resolution of RESOLUTIONS, (res, mask, box), on `window` (font
    units; default one that holds both outlines), the ink by nonzero
    winding, `res` in pixels per font unit, `limit` in UPM's units (2000 to
    the em, as the check): the check's own distance at both its
    resolutions, the boundary pixels of either outline farther than `limit`
    units from the other's (compare's boundary_distance, both ways). It sees
    a speck, a slit, and a cut's tip moved along the cut.

    With `reference` (the ink the tight check compares with, at TIGHT_RES
    on a box: PaintInk), the tight check itself joins the first: boundary
    pixels of `polys` or of the reference farther than TIGHT_UNITS from the
    other's. Where the engine's outline is that far already, they stay."""
    if window is None:
        window = _window(ref + polys)
    out = []
    for check_res in RESOLUTIONS:
        res = check_res * UPM / upm
        box = _pixels(window, res)
        a = winding(ref, res, box) != 0
        b = winding(polys, res, box) != 0
        far = limit * check_res
        ea, eb = _boundary(a), _boundary(b)
        to_b = distance_transform_edt(~eb)
        mask = (ea & (to_b > far)) | (eb & (distance_transform_edt(~ea) > far))
        if reference is not None and check_res == TIGHT_RES:
            ep = _boundary(reference(box))
            check = TIGHT_UNITS * check_res
            mask |= (ep & (to_b > check)) | (eb & (distance_transform_edt(~ep) > check))
        out.append((res, mask, box))
    return out


def _count(found) -> int:
    return int(sum(mask.sum() for _, mask, _ in found))


Contours = list[list[tuple[float, float]]]


def _polys(contours: Contours, on: list[list[bool]]) -> list[np.ndarray]:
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


def _spots(found) -> list[np.ndarray]:
    """Each connected defect's pixel centres (units), the largest (by area)
    first."""
    spots = []
    for res, mask, box in found:
        lab, n = label(mask, structure=np.ones((3, 3)))
        for k in range(1, n + 1):
            js, iis = np.nonzero(lab == k)
            centres = np.column_stack([(box[0] + iis + 0.5) / res, (box[3] - js - 0.5) / res])
            spots.append((len(js) / res**2, centres))
    return [c for _, c in sorted(spots, key=lambda s: -s[0])]


class _Cached:
    """A reference's ink, painted once per box."""

    def __init__(self, reference):
        self.reference, self.boxes = reference, {}

    def __call__(self, box):
        if box not in self.boxes:
            self.boxes[box] = self.reference(box)
        return self.boxes[box]


def _lattice(f: float, b: float) -> list[float]:
    """The values b + n (n whole) on either side of f."""
    lo = b + math.floor(f - b)
    return [lo] if lo == f else [lo, lo + 1]


def _reach(spot: np.ndarray, pts: list[tuple[float, float]]) -> list[float]:
    """For each point of a closed contour, how near the spot's pixels come
    to the two sides of the control polygon at it: a point moves the
    outline along those sides (a long edge's crossing, far from its ends)."""
    p = np.array(pts, dtype=float)
    a, b = p, np.roll(p, -1, axis=0)  # side k: point k to point k + 1
    ab = b - a
    t = np.clip(
        ((spot[:, None, :] - a) * ab).sum(axis=2) / np.maximum((ab * ab).sum(axis=1), 1e-12), 0, 1
    )
    side = np.hypot(*(spot[:, None, :] - (a + t[..., None] * ab)).transpose(2, 0, 1)).min(axis=0)
    return np.minimum(side, np.roll(side, 1)).tolist()


def repair(
    ref: list[np.ndarray],
    floats: Contours,
    on: list[list[bool]],
    q: Contours,
    limit: float = QUANT_UNITS,
    base: Contours | None = None,
    upm: int = UPM,
    reference=None,
) -> tuple[Contours, int]:
    """`q` (the rounded `floats`) with points near each defect moved to other
    neighbours of their float places, greedily, while that lowers the defect
    pixels in a window about it; each defect (by its centre) is worked on
    once. A point's neighbours are the integers either side in x and y, or,
    with `base`, its base point plus those integers. Returns the contours
    and the number of defect pixels left. `upm`, `reference`: defects()'s."""
    k = upm / UPM  # font units per check unit
    if base is None:
        base = [[(0, 0)] * len(c) for c in floats]
    q = [list(c) for c in q]
    found = defects(ref, _polys(q, on), limit=limit, upm=upm, reference=reference)
    tried: set = set()
    while True:
        todo = [s for s in _spots(found) if tuple(np.round(s.mean(axis=0)).astype(int)) not in tried]
        if not todo:
            break
        spot = todo[0]
        tried.add(tuple(np.round(spot.mean(axis=0)).astype(int)))
        lo, hi = spot.min(axis=0) - WINDOW * k, spot.max(axis=0) + WINDOW * k
        window = (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
        ink = None if reference is None else _Cached(reference)

        def score(cs: Contours) -> int:
            return _count(defects(ref, _polys(cs, on), window, limit, upm, ink))

        near = sorted(
            (d, ci, pi)
            for ci, pts in enumerate(floats)
            for pi, d in enumerate(_reach(spot, pts))
            if d <= REACH * k
        )
        best = score(q)
        for _ in range(PASSES):
            improved = False
            for _, ci, pi in near:
                (fx, fy), (bx, by) = floats[ci][pi], base[ci][pi]
                for cand in [(x, y) for x in _lattice(fx, bx) for y in _lattice(fy, by)]:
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
        if best > 0:
            best, q = _pairs(q, near[:PAIRS], floats, base, best, score)
        found = defects(ref, _polys(q, on), limit=limit, upm=upm, reference=reference)
    return q, _count(found)


def _pairs(q: Contours, near, floats: Contours, base: Contours, best: int, score):
    """Two points moved at once (two contours that cross, each holding the
    other's crossing in place): the best pair of neighbours, among the
    nearest points, while that lowers the score. Returns (score, contours)."""
    while best > 0:
        found = None
        for (_, ci, pi), (_, cj, pj) in itertools.combinations(near, 2):
            (fx, fy), (bx, by) = floats[ci][pi], base[ci][pi]
            (gx, gy), (cx, cy) = floats[cj][pj], base[cj][pj]
            for a in [(x, y) for x in _lattice(fx, bx) for y in _lattice(fy, by)]:
                for b in [(x, y) for x in _lattice(gx, cx) for y in _lattice(gy, cy)]:
                    if a == q[ci][pi] or b == q[cj][pj]:
                        continue
                    trial = [list(c) for c in q]
                    trial[ci][pi], trial[cj][pj] = a, b
                    s = score(trial)
                    if s < best and (found is None or s < found[0]):
                        found = (s, trial)
        if found is None:
            break
        best, q = found
    return best, q


def quantize_glyph(
    ref: list[np.ndarray],
    floats: Contours,
    on: list[list[bool]],
    base: Contours | None = None,
    upm: int = UPM,
    reference=None,
) -> tuple[Contours, int]:
    """A glyph's quadratic contours rounded (otRound; with `base`, the base
    point plus the rounded difference), then repaired against `ref` (the
    engine's outline as polylines) and `reference` (the check's ink,
    PaintInk): (contours, defect pixels left)."""
    if base is None:
        q = [[(otRound(x), otRound(y)) for x, y in pts] for pts in floats]
    else:
        q = [
            [(bx + otRound(x - bx), by + otRound(y - by)) for (x, y), (bx, by) in zip(pts, bs)]
            for pts, bs in zip(floats, base)
        ]
    if not ref:
        return q, 0
    return repair(ref, floats, on, q, base=base, upm=upm, reference=reference)


Model = tuple[list[int], list[dict[int, float]]]


def quantize_across(
    refs: list[list[np.ndarray]],
    floats: list[Contours],
    on: list[list[bool]],
    model: Model,
    upm: int = UPM,
    references: list | None = None,
) -> tuple[list[Contours], list[int]]:
    """One glyph in every master, in the order of the variation model
    (master_model): where the earlier masters' whole deltas, weighted, give
    a master the base S, its coordinates are S plus whole numbers (rounded
    and repaired, quantize_glyph), so that varLib's delta for it is exactly
    those numbers and the font at its location exactly these coordinates.
    The first (the default) gets integers. `references`: each master's
    quantize_glyph reference, or None. Returns the coordinates and the
    defect pixels left, by master."""
    order, weights = model
    out: list = [None] * len(floats)
    left = [0] * len(floats)
    deltas: list[np.ndarray] = []
    for k, i in enumerate(order):
        flat = np.array([p for c in floats[i] for p in c], dtype=float).reshape(-1, 2)
        base_flat = sum((w * deltas[j] for j, w in weights[k].items()), np.zeros_like(flat))
        whole = bool(np.all(base_flat == np.round(base_flat)))
        base = None
        if not whole:
            it = iter(base_flat.tolist())
            base = [[tuple(next(it)) for _ in c] for c in floats[i]]
        q, left[i] = quantize_glyph(refs[i], floats[i], on, base, upm, references[i] if references else None)
        q_flat = np.array([p for c in q for p in c], dtype=float).reshape(-1, 2)
        deltas.append(q_flat - base_flat)
        out[i] = q
    return out, left


def _contours(glyph) -> tuple[Contours, list[list[bool]]]:
    return (
        [[(p.x, p.y) for p in c.points] for c in glyph.contours],
        [[p.type is not None for p in c.points] for c in glyph.contours],
    )


@dataclass
class QuantizeReport:
    left: dict[tuple[int, str], int]  # defect pixels left, by (master index, glyph), where any
    tolerances: dict[str, float]  # cu2qu's, by glyph (those with contours)
    computed: int  # glyphs converted in this run
    cached: int  # glyphs read from the cache
    cpu_seconds: float  # the jobs' seconds, cached ones as they were computed
    merged_knots: int  # the refit's, summed over the glyphs


def quantize_fonts(
    fonts,
    max_err: float,
    workers: int | None = None,
    model: Model | None = None,
    upm: int = UPM,
    chars: list[dict] | None = None,
    *,
    tolerances: Mapping[str, float] | None = None,
    refit: float | None = None,
    cache: Path | None = None,
) -> QuantizeReport:
    """The masters' glyphs (ufoLib2 fonts, cubic), in place: each glyph with
    contours one job (tools.build.convert.convert_glyph), refit within
    `refit` units (if set), converted to quadratic in every master together
    within tolerances.get(name, max_err) font units, in TrueType's
    direction, and rounded against its cubic outlines: by quantize_across
    with `model` (master_model), else each master to integers by itself
    (right when no master takes a fraction of another's deltas). `chars`:
    each master's characters by glyph name
    (tools.space.masters.master_glyphs), whose logged paint rounding is
    then held to the tight check of (PaintInk); without them, to the
    engine's outline only. `cache`: a directory of results by glyph_key,
    read here, the misses computed in the pool (`workers`, default all cores
    but two; 1 runs them in this process) and written there."""
    from tools.build.convert import apply_points, convert_and_keep, glyph_key, glyph_points, read_cached
    from tools.space.pool import run_parallel

    if model is None:
        model = (list(range(len(fonts))), [{} for _ in fonts])
    tolerances = {} if tolerances is None else tolerances
    sets = [set(font.keys()) for font in fonts]
    odd = sorted(set.union(*sets) - set.intersection(*sets))
    if odd:
        raise ValueError(f"the masters' glyphs differ: {', '.join(odd)} not in every master")
    names = [g.name for g in fonts[0] if g.contours]
    jobs, results = [], {}
    for name in names:
        paints = None
        if chars is not None:
            paints = [PaintInk(c[name]) if name in c else None for c in chars]
        args = (name, [glyph_points(font[name]) for font in fonts], model, upm, paints,
                tolerances.get(name, max_err), refit)  # fmt: skip
        key = None if cache is None else glyph_key(*args)
        found = None if cache is None else read_cached(Path(cache), key)
        if found is not None:
            results[name] = found
        else:
            jobs.append((name, (convert_and_keep, (cache, key, *args), {})))
    if workers == 1:
        done = [fn(*a, **kw) for _, (fn, a, kw) in jobs]
    else:
        out = run_parallel([job for _, job in jobs], workers, quiet=True)
        bad = [f"{name}: {r.error}" for (name, _), r in zip(jobs, out) if not r.ok]
        if bad:
            raise RuntimeError("quantizing " + "; ".join(bad))
        done = [r.value for r in out]
    results.update((name, r) for (name, _), r in zip(jobs, done))
    left = {}
    for name in names:
        r = results[name]
        for m, (font, pts) in enumerate(zip(fonts, r.masters)):
            apply_points(font[name], pts)
            if r.left[m]:
                left[(m, name)] = r.left[m]
    return QuantizeReport(
        left=left,
        tolerances={name: tolerances.get(name, max_err) for name in names},
        computed=len(jobs),
        cached=len(names) - len(jobs),
        cpu_seconds=sum(results[name].seconds for name in names),
        merged_knots=sum(results[name].merged_knots for name in names),
    )


def quantize_masters(
    fonts,
    max_err: float,
    workers: int | None = None,
    model: Model | None = None,
    upm: int = UPM,
    chars: list[dict] | None = None,
    *,
    tolerances: Mapping[str, float] | None = None,
    refit: float | None = None,
    cache: Path | None = None,
) -> dict[tuple[int, str], int]:
    """quantize_fonts' defect pixels left, by (master index, glyph name),
    for the glyphs that keep any."""
    return quantize_fonts(
        fonts, max_err, workers, model, upm, chars, tolerances=tolerances, refit=refit, cache=cache
    ).left


def _tidy(v):
    """A whole float as an int."""
    return int(v) if float(v).is_integer() else float(v)


def variation_model(doc):
    """The fontTools VariationModel varLib builds from the designspace `doc`
    (its sources' fonts loaded or not), over the sources in their order."""
    from fontTools.varLib import load_designspace
    from fontTools.varLib.models import VariationModel

    ds = load_designspace(doc, require_sources=False)
    locs = [{ds.axes[k].tag: v for k, v in loc.items()} for loc in ds.normalized_master_locs]
    return VariationModel(locs, axisOrder=[a.tag for a in ds.axes.values()])


def master_model(doc) -> Model:
    """The variation model varLib builds from the designspace `doc` (its
    sources' fonts loaded or not), in the font's arithmetic: (the master
    index at each position of the model's order, per position the weights
    of the earlier positions' deltas at its location, as the font computes
    them: master_scalars). Quantizing, the outline deltas and the advance
    deltas all use these, so that the font at each master is exactly that
    master's coordinates; the model's own weights (VariationModel's
    deltaWeights, from unrounded locations) differ from them by up to a
    few ten-thousandths, which moved cmbxsl10's 5 by 0.006 units and opened
    a pinhole at a cusp that the repaired coordinates had kept shut.
    ValueError if a later position's region reaches an earlier master, or a
    master's own region does not weigh 1 there (neither happens in varLib's
    model)."""
    model = variation_model(doc)
    scalars = master_scalars(doc)
    order = list(model.reverseMapping)
    weights = []
    for k, i in enumerate(order):
        if any(j > k for j in scalars[i]) or scalars[i].get(k) != 1.0:
            raise ValueError(f"master {i}: the regions at its location are not the model's: {scalars[i]}")
        weights.append({j: s for j, s in scalars[i].items() if j != k})
    return order, weights


# --- advances ---------------------------------------------------------------
#
# An advance is a whole number at every master, and the font's advance at a
# location is the rounded sum of whole deltas (gvar's phantom points, HVAR),
# each weighed by its region's scalar there. varLib takes each delta as
# round(width - S), S the base the earlier deltas give the master in the
# variation model's arithmetic. At a master that takes fractions of other
# masters' deltas S can sit on a half (weights of 0.5 and 0.75 times an odd
# delta): then the advance is left on a half and rounds a unit off (cmr7's
# Gamma: S 1301.5, 1413.5 rounds to 1414). Near a half, the font's own
# arithmetic decides: it evaluates at F2Dot14 coordinates, which move S by a
# hundredth of a unit or so (cmbx12's R: 1677.507 in the model, 1677.497 in
# the font, which rounds to 1677 and not 1678).
#
# In the font's arithmetic (master_model) there is always exactly one
# whole delta whose sum rounds to the width (advance_deltas). In the
# opsz chain of anchors (cmr5 to cmr10) every base comes from other anchors
# only, so no other master's advance could be moved to help instead.


Scalars = list[dict[int, float]]


def master_scalars(doc) -> Scalars:
    """Per source of `doc` (in its order), the scalar of each support of
    variation_model(doc) (by position) at the source's location, as the
    font computes it: the location as fvar holds it (16.16), normalized
    and then rounded to F2Dot14, as are the supports' regions in gvar and
    HVAR. Zero scalars are left out. ValueError if an axis has a map
    (avar): the normalization here is the plain one."""
    from fontTools.misc.fixedTools import floatToFixedToFloat
    from fontTools.varLib.models import normalizeValue, supportScalar

    mapped = [a.name for a in doc.axes if getattr(a, "map", None)]
    if mapped:
        raise ValueError(f"axis map (avar) on {', '.join(mapped)}: master_scalars normalizes without one")
    model = variation_model(doc)
    axes = {a.name: a for a in doc.axes}
    regions = [
        {t: tuple(floatToFixedToFloat(v, 14) for v in triple) for t, triple in sup.items()}
        for sup in model.supports
    ]
    out = []
    for src in doc.sources:
        loc = {}
        for name, v in src.getFullDesignLocation(doc).items():
            a = axes[name]
            n = normalizeValue(floatToFixedToFloat(v, 16), (a.minimum, a.default, a.maximum))
            loc[a.tag] = floatToFixedToFloat(n, 14)
        scalars = {j: supportScalar(loc, r) for j, r in enumerate(regions)}
        out.append({j: s for j, s in scalars.items() if s})
    return out


def advance_deltas(widths: list[int], model: Model) -> list[int]:
    """One glyph's advance deltas, by position of `model` (master_model:
    the font's arithmetic), from its whole `widths` by master: in the
    model's order, each the one whole number whose sum with the earlier
    deltas, weighed, rounds (otRound, as the font's advance) to the
    master's width."""
    order, weights = model
    d = [0] * len(order)
    for k, i in enumerate(order):
        base = sum(w * d[j] for j, w in weights[k].items())
        d[k] = math.ceil(widths[i] - 0.5 - base)
    return d
