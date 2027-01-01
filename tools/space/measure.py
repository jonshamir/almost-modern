"""How far an instance of the variable font is from direct generation.

    measure_point(ttf, loc)                   # between the masters
    measure_point(ttf, ANCHORS[a], anchor=a)  # at one of Knuth's fonts

instance() pins every axis of the variable TTF at `loc` (fontTools'
instancer, at the location rounded as fvar stores it: 16.16) and reads each
glyph's quadratic contours, with the font's `rvrn` substitutions applied: at
a location inside the a's or the 7's switch rule, `a` and `seven` are drawn
as `a.alt` and `seven.alt`, as a shaper draws them there.

measure_point() compares those outlines with the characters generated
directly at `loc` (tools.space.generate.chars_at), glyph by glyph by name:

- at an anchor, against Knuth's own branch (chars_at(loc)) and METAFONT
  (reference_at(loc)): every check of tools.check.compare.check_glyph, and
  the advance width exact, round(TFM width) == the instance's advance;
  and the text (text_failures): every kern of the instance equal to
  Knuth's TFM kern in font units (absent = 0), and its `liga` the TFM's
  f-ligatures (none in the ligs=1 region);
- elsewhere, against the branch the font's rule picks (forced_for(loc)):
  the boundary distance to the logged paint (tight_distance, computed by
  interior_distance) may be no more than INTERP_UNITS.

`worst` is the largest of those boundary distances (also at an anchor),
`worst_glyph` the glyph it is on. The comparisons run in the pool
(tools.space.pool), one glyph per job; with workers=1 they run in this
process, so that a caller can run points in its own pool (measure_points
does either, by the number of points). A job that raises is its glyph's
failure, named, either way.

The cache (PointCache, under MEASURE_CACHE/<point_key>) keeps each glyph's
comparison by the digest of the instance's outline, and the references'
part of it: an interior point's logged paint as its boundary pixels
(ref_edge), an anchor's paint, removals and METAFONT bitmap as check_glyph
reads them (anchor_ref; anchor_check gives check_glyph's verdict from it).
Painting dominates a comparison and depends only on the location, and a
glyph an added master leaves unchanged is not compared again. The key
covers generate's keys and MEASURE_CODE.

    python -m tools.space.measure [--ttf F] [--anchors cmr10 cmb10]

builds the font from masters at the anchors (or takes --ttf), measures it at
the anchors and at INTERIOR, and writes the table to EVIDENCE and a figure
of the worst glyphs at FIGURE_AT beside it.
"""

from __future__ import annotations

import hashlib
import pickle
import sys
import zlib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree

from tools.build.glyphs import SPACES, glyph_identity
from tools.build.kerning import font_kerning, font_names, knuth_kerning, knuth_tfm, with_alternates
from tools.build.liga import font_ligatures, tfm_ligatures
from tools.build.variable import ROOT, location_text
from tools.check.compare import (
    LOOSE_RES,
    TIGHT_RES,
    TIGHT_UNITS,
    GlyphCheck,
    _boundary,
    _cover_box,
    _loose_box,
    _loose_raster,
    _tight_images,
    boundary_distance,
    check_glyph,
    loose_limit,
    topology,
)
from tools.check.gf import GFChar
from tools.check.raster import Box, glyph_box, paint, winding
from tools.mfrun.spy import Char
from tools.space.axes import ANCHORS, Location, params_at
from tools.space.branches import forced_for
from tools.space.generate import CACHE, cache_key, chars_at, reference_at
from tools.space.masters import code_closure, write_atomic
from tools.space.pool import default_workers, run_parallel

INTERP_UNITS = 80.0  # font units at UPM 2000, away from the anchors (Jon, 2026-12-28; was 20)

# Interior points Jon accepted past INTERP_UNITS: (location, glyph) -> the
# ceiling it may not pass (the measured value, rounded up), so a regression
# there still fails. An accepted point is reported in PointResult.accepted.
ACCEPTED_INTERIOR: dict[tuple[Location, str], float] = {
    # Jon, 2026-12-29; per-glyph masters later (PLAN Phase 3). Interior points
    # over INTERP_UNITS on the 80-135 placement, each capped at its measured
    # distance rounded up to the next whole unit. Every entry must be a test
    # point: tests/test_measure.py.
    (Location(550, 80, 5, -12), "percent"): 82.0,  # 81.51
    (Location(550, 80, 5, 0), "percent"): 83.0,  # 82.01
    (Location(800, 80, 5, -6), "g"): 100.0,  # 99.77
    (Location(722.45, 92.21, 5.81, -3.33), "two"): 94.0,  # 93.69, a Sobol point
}
TAGS = ("wght", "wdth", "opsz", "slnt")
FEATURE = "rvrn"  # where varLib puts the designspace rules

# a contour: segments, each two points (a line) or three (a quadratic)
Segment = np.ndarray


@dataclass
class InstanceOutline:
    """A glyph of an instance, duck-typing tools.geom.outline.Outline for
    check_glyph. `code` is its code point (-1 for none), not Knuth's slot."""

    name: str
    code: int
    advance: int  # font units
    contours: list[list[Segment]]
    unresolved: list = field(default_factory=list)

    def polygons(self, steps: int = 64) -> list[np.ndarray]:
        """One closed polyline per contour: `steps` chords per quadratic, as
        Outline.polygons takes per cubic (cu2qu splits a cubic into one or
        more quadratics, so this is never coarser), and one per line, which
        is the same polyline as a straight cubic's. The last point repeats
        the first."""
        t = np.linspace(0, 1, steps, endpoint=False)[:, None]
        polys = []
        for contour in self.contours:
            pts = []
            for s in contour:
                if len(s) == 2:
                    pts.append(s[:1])
                else:
                    p0, p1, p2 = s
                    pts.append((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t**2 * p2)
            pts.append(contour[-1][-1:])
            polys.append(np.vstack(pts))
        return polys


class _Contours(BasePen):
    """Records a glyph's contours as line and quadratic segments; every
    contour closed back to its start."""

    def __init__(self, glyphset):
        super().__init__(glyphset)
        self.contours: list[list[Segment]] = []
        self._start = None

    def _moveTo(self, p):
        self._start = p
        self.contours.append([])

    def _lineTo(self, p):
        self.contours[-1].append(np.array([self._getCurrentPoint(), p], dtype=float))

    def _qCurveToOne(self, p1, p2):
        self.contours[-1].append(np.array([self._getCurrentPoint(), p1, p2], dtype=float))

    def _curveToOne(self, p1, p2, p3):
        raise ValueError("a cubic in a TrueType glyph")

    def _closePath(self):
        if self._getCurrentPoint() != self._start:
            self._lineTo(self._start)
        if not self.contours[-1]:
            self.contours.pop()

    _endPath = _closePath


def fvar_location(loc: Location) -> Location:
    """`loc` as fvar stores a coordinate: rounded to 16.16 fixed point."""
    return Location(*(round(getattr(loc, t) * 65536) / 65536 for t in TAGS))


def _substitutions(font: TTFont) -> dict[str, str]:
    """The single substitutions of the font's FEATURE lookups, as they stand
    (after instancing, the ones whose conditions hold)."""
    if "GSUB" not in font:
        return {}
    gsub = font["GSUB"].table
    lookups: set[int] = set()
    for rec in gsub.FeatureList.FeatureRecord if gsub.FeatureList else []:
        if rec.FeatureTag == FEATURE:
            lookups.update(rec.Feature.LookupListIndex)
    subs: dict[str, str] = {}
    for i in sorted(lookups):
        lookup = gsub.LookupList.Lookup[i]
        for st in lookup.SubTable:
            if lookup.LookupType == 7:
                st = st.ExtSubTable
            if st.LookupType != 1:
                raise ValueError(f"{FEATURE} lookup {i}: type {st.LookupType}, not a single substitution")
            subs.update(st.mapping)
    return subs


def instance(ttf: Path, loc: Location) -> dict[str, InstanceOutline]:
    """Every glyph of the variable font at `loc` (its fvar rounding) by name,
    with FEATURE's substitutions applied: the glyph `a` has the outline of
    `a.alt` where the rule says so (and `a.alt` keeps its own)."""
    at = fvar_location(loc)
    font = TTFont(str(ttf))
    font = instantiateVariableFont(font, {t: getattr(at, t) for t in TAGS}, updateFontNames=False)
    cmap = {name: u for u, name in font.getBestCmap().items()}
    glyphset = font.getGlyphSet()
    hmtx = font["hmtx"]
    drawn: dict[str, list] = {}
    for name in font.getGlyphOrder():
        pen = _Contours(glyphset)
        glyphset[name].draw(pen)
        drawn[name] = pen.contours
    subs = _substitutions(font)
    return {
        name: InstanceOutline(
            name,
            cmap.get(name, -1),
            hmtx[subs.get(name, name)][0],
            drawn[subs.get(name, name)],
        )
        for name in font.getGlyphOrder()
    }


def text_failures(ttf: Path, loc: Location, anchor: str, chars: dict[int, Char]) -> list[str]:
    """The instance at `loc` (its fvar rounding) against Knuth's `anchor`
    TFM: a failure for each pair the font or Knuth kerns whose kerns differ
    (absent = 0; `a.alt` and `seven.alt` take the kerns of `a` and `seven`),
    and one if `liga` does not form exactly the TFM's f-ligatures. `chars`:
    the characters at `loc`, which give the glyph names."""
    at = fvar_location(loc)
    font = instantiateVariableFont(
        TTFont(str(ttf)), {t: getattr(at, t) for t in TAGS}, updateFontNames=False
    )
    names = font_names(chars)
    want = with_alternates(knuth_kerning(anchor, names))
    got = font_kerning(font)
    failures = [
        f"{a} {b}: kern {got.get((a, b), 0)} != {want.get((a, b), 0)} (TFM)"
        for a, b in sorted({*got, *want})
        if got.get((a, b), 0) != want.get((a, b), 0)
    ]
    ligatures = font_ligatures(font)
    knuth = tfm_ligatures(knuth_tfm(anchor), names)
    if ligatures != knuth:
        failures.append(f"liga: {_ligature_text(ligatures)} != {_ligature_text(knuth)}")
    return failures


def _ligature_text(ligatures: dict[tuple[str, ...], str]) -> str:
    return "{" + ", ".join(f"{' '.join(k)} -> {v}" for k, v in sorted(ligatures.items())) + "}"


@dataclass
class PointResult:
    loc: Location
    anchor: str | None
    worst: float  # units: the largest boundary distance to direct generation
    worst_glyph: str
    failures: list[str]
    distances: dict[str, float] = field(default_factory=dict)  # per glyph, units
    accepted: list[str] = field(default_factory=list)  # ACCEPTED_INTERIOR entries that applied


def accept_interior(loc: Location, name: str, d: float, failures: list[str]) -> tuple[list[str], str | None]:
    """`failures` for glyph `name` at interior point `loc`, without the
    INTERP_UNITS one if ACCEPTED_INTERIOR accepts `d` there; the note for
    PointResult.accepted, or None."""
    ceiling = ACCEPTED_INTERIOR.get((loc, name))
    if ceiling is None or not d <= ceiling or failures != [_interp_failure(name, d)]:
        return failures, None
    return [], f"{name}: {d:.2f} units, accepted to {ceiling:g} (ACCEPTED_INTERIOR)"


def _interp_failure(name: str, d: float) -> str:
    return f"{name}: {d:.2f} units from direct generation > {INTERP_UNITS:g}"


def _check_failures(name: str, c: GlyphCheck) -> list[str]:
    out = []
    if not c.tight <= TIGHT_UNITS:
        out.append(f"{name}: tight {c.tight:.2f} units > {TIGHT_UNITS:g}")
    if not c.loose_ok:
        out.append(
            f"{name}: loose {c.loose:.2f} > limit {loose_limit(c.ref_loose):.2f} "
            f"(reference {c.ref_loose:.2f})"
        )
    if not c.topo_ok:
        out.append(f"{name}: topology")
    if c.vanished:
        out.append(f"{name}: vanished {c.vanished}")
    if c.unresolved:
        out.append(f"{name}: unresolved {c.unresolved}")
    if not out and not c.ok:
        out.append(f"{name}: check failed")
    return out


def _anchor_job(
    ch: Char, out: InstanceOutline, gf: GFChar | None, tfm: float | None, ref: AnchorRef | None = None
) -> tuple[float, list[str], AnchorRef | None]:
    """anchor_check (check_glyph's verdict) and the advance; the AnchorRef
    made here (`ref` None) is returned, for the cache."""
    new = None
    if ref is None:
        ref = new = anchor_ref(ch, gf)
    c = anchor_check(ch, out, ref)
    failures = _check_failures(out.name, c)
    if tfm is None:
        failures.append(f"{out.name}: no TFM width")
    elif round(tfm) != out.advance:
        failures.append(f"{out.name}: advance {out.advance} != {round(tfm)} (TFM {tfm:.3f})")
    return c.tight, failures, new


def edge_distance(ea: np.ndarray, eb: np.ndarray, res: float) -> float:
    """The Hausdorff distance between two sets of boundary pixels (rows of
    pixel coordinates), in units; infinite if only one is empty."""
    if not len(ea) or not len(eb):
        return 0.0 if len(ea) == len(eb) else float("inf")
    to_b, _ = cKDTree(eb).query(ea)
    to_a, _ = cKDTree(ea).query(eb)
    return float(max(to_b.max(), to_a.max())) / res


def boundary_hausdorff(a: np.ndarray, b: np.ndarray, res: float) -> float:
    """tools.check.compare.boundary_distance by nearest neighbours among the
    boundary pixels (a k-d tree) instead of two distance transforms of the
    whole image: the same number, in about a tenth of the time."""
    return edge_distance(np.argwhere(_boundary(a)), np.argwhere(_boundary(b)), res)


def edge(img: np.ndarray, box: Box) -> np.ndarray:
    """The boundary pixels of `img` (rasterised on `box`) as (x, y) rows in
    whole pixels from the origin: the same pixels give the same rows on any
    box that holds them."""
    rows = np.argwhere(_boundary(img))
    out = np.column_stack([box[0] + rows[:, 1], box[3] - 1 - rows[:, 0]])
    return out.astype(np.int32)


def pixels(mask: np.ndarray, box: Box) -> np.ndarray:
    """The set pixels of `mask` (on `box`) as (x, y) rows, as edge() gives
    boundary pixels."""
    rows = np.argwhere(mask)
    return np.column_stack([box[0] + rows[:, 1], box[3] - 1 - rows[:, 0]]).astype(np.int32)


def _at(img: np.ndarray, box: Box, xy: np.ndarray) -> np.ndarray:
    """img's values at absolute pixels `xy` (all inside `box`)."""
    return img[box[3] - 1 - xy[:, 1], xy[:, 0] - box[0]]


@dataclass
class AnchorRef:
    """What check_glyph reads from the references alone, for one glyph at
    an anchor: the logged paint's edge and topology at TIGHT_RES, each
    negative's removal (its far part and all of it, as vanished() judges
    them), and METAFONT's bitmap: its edge, topology and box at LOOSE_RES,
    and the logged paint's own loose distance from it (nan without a GF
    character). Pixels as (x, y) rows, as edge() gives them."""

    tight_edge: np.ndarray
    tight_topo: tuple[int, int]
    removed: list[tuple[int, np.ndarray, np.ndarray]]  # (key, far pixels, all pixels)
    loose_box: Box | None = None
    mf_edge: np.ndarray | None = None
    mf_topo: tuple[int, int] | None = None
    ref_loose: float = float("nan")


def anchor_ref(ch: Char, gf: GFChar | None) -> AnchorRef:
    """The references' part of check_glyph(ch, ·, gf). Every image is made on
    the box check_glyph would use without the outline (glyph_box, and
    _loose_box with no polygons), which holds all of each reference's ink
    with a margin, so edges, topologies and distances are the same as on the
    outline's larger box."""
    box = glyph_box(ch, TIGHT_RES)
    painted = paint(ch, TIGHT_RES, box)
    ink = painted.ink
    if ink.any():
        far = distance_transform_edt(~ink) > TIGHT_UNITS * TIGHT_RES
    else:
        far = np.ones_like(ink)
    removed = [(key, pixels(mask & far, box), pixels(mask, box)) for key, mask in painted.removed.items()]
    ref = AnchorRef(edge(ink, box), topology(ink, TIGHT_RES), removed)
    if gf is not None:
        lbox = _loose_box(ch, [], gf)
        mf, logged, _ = _loose_raster(ch, [], gf, lbox)
        ref.loose_box = lbox
        ref.mf_edge = edge(mf, lbox)
        ref.mf_topo = topology(mf, LOOSE_RES)
        ref.ref_loose = boundary_distance(mf, logged, LOOSE_RES)
    return ref


def anchor_check(ch: Char, out, ref: AnchorRef) -> GlyphCheck:
    """check_glyph(ch, out, gf), with the references' part from `ref`
    (anchor_ref(ch, gf)): the same verdict and numbers."""
    polys = out.polygons()
    box = _cover_box(glyph_box(ch, TIGHT_RES), polys, TIGHT_RES)
    img = winding(polys, TIGHT_RES, box) != 0
    tight = edge_distance(ref.tight_edge, edge(img, box), TIGHT_RES)
    topo_ok = topology(img, TIGHT_RES) == ref.tight_topo
    loose = ref_loose = float("nan")
    if ref.mf_edge is not None:
        lbox = _cover_box(ref.loose_box, polys, LOOSE_RES)
        limg = winding(polys, LOOSE_RES, lbox) != 0
        loose = edge_distance(ref.mf_edge, edge(limg, lbox), LOOSE_RES)
        ref_loose = ref.ref_loose
        topo_ok = topo_ok and topology(limg, LOOSE_RES) == ref.mf_topo
    speck = int(np.ceil(TIGHT_UNITS * TIGHT_RES)) ** 2
    gone = []
    for key, far_px, all_px in ref.removed:
        inked = int(_at(img, box, all_px).sum()) if len(all_px) else 0
        if (len(far_px) and _at(img, box, far_px).any()) or (len(all_px) >= speck and 2 * inked > len(all_px)):
            gone.append(key)
    loose_ok = bool(loose <= loose_limit(ref_loose))
    ok = bool(tight <= TIGHT_UNITS and loose_ok and topo_ok and not gone and not out.unresolved)
    return GlyphCheck(
        name=ch.name,
        tight=tight,
        loose=loose,
        ref_loose=ref_loose,
        loose_ok=loose_ok,
        topo_ok=topo_ok,
        vanished=gone,
        unresolved=list(out.unresolved),
        ok=ok,
    )


def ref_edge(ch: Char) -> np.ndarray:
    """edge() of the logged paint at TIGHT_RES. glyph_box holds every item
    and its pen with 2 pixels to spare, so the boundary is the one the paint
    has on any larger box (as _tight_images paints it)."""
    box = glyph_box(ch, TIGHT_RES)
    return edge(paint(ch, TIGHT_RES, box).ink, box)


def out_edge(ch: Char, out) -> np.ndarray:
    """edge() of the outline at TIGHT_RES, on _tight_images' box."""
    polys = out.polygons()
    box = _cover_box(glyph_box(ch, TIGHT_RES), polys, TIGHT_RES)
    return edge(winding(polys, TIGHT_RES, box) != 0, box)


def interior_distance(ch: Char, out) -> float:
    """tight_distance(ch, out), by boundary_hausdorff."""
    ref, img = _tight_images(ch, out, TIGHT_RES)
    return boundary_hausdorff(ref, img, TIGHT_RES)


def _interior_job(
    ch: Char, out: InstanceOutline, ref: np.ndarray | None = None
) -> tuple[float, list[str], np.ndarray | None]:
    """interior_distance(ch, out) from the paint's edge `ref` (ref_edge),
    painted here if None; the edge painted here is returned, for the cache."""
    new = None
    if ref is None:
        ref = new = ref_edge(ch)
    d = edge_distance(ref, out_edge(ch, out), TIGHT_RES)
    if not d <= INTERP_UNITS:
        return d, [_interp_failure(out.name, d)], new
    return d, [], new


def _failed(name: str, error: str) -> tuple:
    return float("inf"), [f"{name}: {error}"], None


def _run(jobs: list, workers: int | None, names: list[str]) -> list[tuple]:
    """Each job's value, in order; with workers=1 in this process. A job that
    raises gives (inf, ["<name>: <ExceptionType>: <message>"], None) either
    way, and the others go on."""
    if workers == 1:
        out = []
        for name, (fn, args, kwargs) in zip(names, jobs):
            try:
                out.append(fn(*args, **kwargs))
            except Exception as e:
                out.append(_failed(name, f"{type(e).__name__}: {e}"))
        return out
    results = run_parallel(jobs, workers, quiet=True)
    return [r.value if r.ok else _failed(name, r.error) for name, r in zip(names, results)]


# --- the cache ---------------------------------------------------------------

MEASURE_CACHE = CACHE / "measure"
# the code a cached comparison depends on (besides generate's, in its keys)
# the checks with everything they import, and this module
MEASURE_MODULES = ["tools.check.compare", "tools.build.glyphs"]
MEASURE_CODE = sorted({*code_closure(MEASURE_MODULES), Path(__file__).resolve()})


@cache
def _code_digest() -> str:
    h = hashlib.sha256()
    for path in MEASURE_CODE:
        data = path.read_bytes()
        h.update(f"\0{path.name}\0{len(data)}\0".encode())
        h.update(data)
    return h.hexdigest()


def point_key(loc: Location, anchor: str | None = None) -> str:
    """16 hex digits naming what a comparison at `loc` is made against:
    generate's cache keys of the directly generated characters (and, at an
    anchor, of METAFONT's reference), the tolerances' code and MEASURE_CODE.
    Not the font: a cached comparison is looked up by the outline's digest."""
    params = params_at(loc)
    if anchor is None:
        parts = ["interior", cache_key(params, "overlay", forced_for(loc))]
    else:
        # reference_at reads the knuth run and the straight quotes' run
        parts = ["anchor", anchor, cache_key(params, "overlay", {}), cache_key(params, "knuth", {}),
                 cache_key(params, "quotes", {})]  # fmt: skip
    text = "\0".join([*parts, f"{INTERP_UNITS!r} {TIGHT_UNITS!r} {TIGHT_RES!r}", _code_digest()])  # accepted: applied after the cache
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def outline_digest(out: InstanceOutline) -> str:
    """A digest of everything a comparison reads from an instance's glyph."""
    h = hashlib.sha256(f"{out.name}\0{out.code}\0{out.advance}\0{len(out.unresolved)}".encode())
    for contour in out.contours:
        h.update(b"\0contour")
        for seg in contour:
            h.update(bytes([len(seg)]))
            h.update(np.ascontiguousarray(seg, dtype=float).tobytes())
    return h.hexdigest()[:24]


class PointCache:
    """MEASURE_CACHE/<point_key>/: `results.pkl`, each glyph's comparison by
    (name, outline_digest), and `refs.pkl.z`, what each comparison reads
    from the references alone, per glyph (ref_edge at an interior point,
    anchor_ref at an anchor), compressed. Both are rewritten whole and
    renamed into place; two processes on one point lose entries, not
    correctness."""

    def __init__(self, key: str):
        self.dir = MEASURE_CACHE / key
        self._results: dict | None = None
        self._refs: dict | None = None
        self.new_results: dict = {}
        self.new_refs: dict = {}

    def results(self) -> dict:
        if self._results is None:
            try:
                self._results = pickle.loads((self.dir / "results.pkl").read_bytes())
            except (OSError, EOFError, pickle.UnpicklingError):
                self._results = {}
        return self._results

    def refs(self) -> dict:
        if self._refs is None:
            try:
                self._refs = pickle.loads(zlib.decompress((self.dir / "refs.pkl.z").read_bytes()))
            except (OSError, EOFError, zlib.error, pickle.UnpicklingError):
                self._refs = {}
        return self._refs

    def save(self) -> None:
        if self.new_results:
            merged = {**self.results(), **self.new_results}
            write_atomic(self.dir / "results.pkl", pickle.dumps(merged, protocol=4))
            self._results, self.new_results = merged, {}
        if self.new_refs:
            merged = {**self.refs(), **self.new_refs}
            data = zlib.compress(pickle.dumps(merged, protocol=4), 6)
            write_atomic(self.dir / "refs.pkl.z", data)
            self._refs, self.new_refs = merged, {}


def measure_point(
    ttf: Path,
    loc: Location,
    anchor: str | None = None,
    workers: int | None = None,
    cache: bool = True,
) -> PointResult:
    """The instance at `loc` against direct generation (see the module).

    `anchor` names the Knuth font at `loc` (ValueError if ANCHORS[anchor] is
    not `loc`). `workers`: the pool's size (default all cores but two); 1
    runs every comparison in this process. With `cache` a glyph whose
    instance outline was compared at this point before (by outline_digest,
    in PointCache) is not compared again, and the references' part of a
    comparison (the logged paint, METAFONT's bitmap) is made once. At an
    anchor the failures also hold text_failures' (not cached: one more
    instancing)."""
    if anchor is not None and ANCHORS[anchor] != loc:
        raise ValueError(f"{anchor} is at {ANCHORS[anchor]}, not at {loc}")
    glyphs = instance(ttf, loc)
    failures: list[str] = []
    if anchor is not None:
        chars = chars_at(loc)
        gf, widths = reference_at(loc)
    else:
        chars = chars_at(loc, forced=forced_for(loc))
    store = PointCache(point_key(loc, anchor)) if cache else None
    names, digests, found, jobs, todo = [], {}, {}, [], []
    for code in sorted(chars):
        ch = chars[code]
        name = glyph_identity(ch.name)[0]
        if name not in glyphs:
            failures.append(f"{name}: not in the font")
            continue
        names.append(name)
        out = glyphs[name]
        if store is not None:
            digests[name] = outline_digest(out)
            hit = store.results().get((name, digests[name]))
            if hit is not None:
                found[name] = hit
                continue
        todo.append(name)
        ref = store.refs().get(name) if store is not None else None
        if anchor is not None:
            jobs.append((_anchor_job, (ch, out, gf.chars.get(code), widths.get(code), ref), {}))
        else:
            jobs.append((_interior_job, (ch, out, ref), {}))
    blank = {n for n in SPACES if n in glyphs and not glyphs[n].contours}  # no Char behind them
    extra = set(glyphs) - set(names) - blank - {".notdef"} - {n for n in glyphs if n.endswith(".alt")}
    failures += [f"{n}: not generated" for n in sorted(extra)]
    for name, (d, f, new_ref) in zip(todo, _run(jobs, workers, todo)):
        found[name] = (d, f)
        if store is not None:
            if d != float("inf"):  # an error is not cached
                store.new_results[(name, digests[name])] = (d, f)
            if new_ref is not None:
                store.new_refs[name] = new_ref
    if store is not None:
        store.save()
    worst, worst_glyph, distances, accepted = 0.0, "", {}, []
    for name in names:
        d, f = found[name]
        if anchor is None:
            f, note = accept_interior(loc, name, d, f)
            if note:
                accepted.append(note)
        failures += f
        distances[name] = d
        if d > worst or not worst_glyph:
            worst, worst_glyph = d, name
    if anchor is not None:  # after the glyphs' (views show the first few)
        failures += text_failures(ttf, loc, anchor, chars)
    return PointResult(loc, anchor, worst, worst_glyph, failures, distances, accepted)


def measure_points(
    ttf: Path, points: list[tuple[Location, str | None]], workers: int | None = None
) -> list[PointResult]:
    """measure_point at each (loc, anchor), in order. Fewer points than
    workers run one after another, each with the pool; more run in the pool,
    one point per job (workers=1 inside)."""
    n = workers or default_workers()
    if n == 1 or len(points) < n:
        return [measure_point(ttf, loc, a, workers) for loc, a in points]
    jobs = [(measure_point, (ttf, loc, a), {"workers": 1}) for loc, a in points]
    results = run_parallel(jobs, n, quiet=True)
    bad = [r.error for r in results if not r.ok]
    if bad:
        raise RuntimeError(bad[0])
    return [r.value for r in results]


# --- evidence --------------------------------------------------------------

EVIDENCE = ROOT / "notes" / "evidence" / "phase2" / "measure-two-master.md"
COMMAND = "python -m tools.space.measure"
INTERIOR = [Location(w, 100, 10, 0) for w in (450, 500, 550, 600, 650)]
TOP = 8  # glyphs per point in the table


def _row(r: PointResult) -> str:
    where = location_text(r.loc) + (f" ({r.anchor})" if r.anchor else "")
    over = sum(d > INTERP_UNITS for d in r.distances.values())
    return f"| {where} | {r.worst:.2f} | {r.worst_glyph} | {over} | {len(r.failures)} |"


def report(ttf: Path, anchors: list[str], results: list[PointResult], seconds: float) -> str:
    lines = [
        "# A two-master variable font against direct generation",
        "",
        f"Generated by `{COMMAND}`. Font: masters at {', '.join(anchors)} "
        f"(`tools.build.variable`), UPM 2000.",
        "",
        "Distance: the boundary distance (tight_distance, 2 px per unit) between "
        "the instance's outline (fontTools instancer, `rvrn` applied) and the "
        "logged MetaPost paint generated directly at the location, with the branch "
        f"the font's rule picks. Away from the anchors it may be {INTERP_UNITS:g} units. "
        "At an anchor every check_glyph check and exact advances are also run "
        "(failures column).",
        "",
        f"| location | worst (units) | glyph | glyphs over {INTERP_UNITS:g} | failures |",
        "|---|---:|---|---:|---:|",
        *(_row(r) for r in results),
        "",
        f"Time: {seconds:.0f} s for {len(results)} points. "
        f"Figure: `{EVIDENCE.with_suffix('.png').name}`, the worst glyphs at {location_text(FIGURE_AT)}.",
        "",
        "## Worst glyphs per point",
        "",
    ]
    for r in results:
        top = sorted(r.distances.items(), key=lambda kv: -kv[1])[:TOP]
        where = location_text(r.loc) + (f" ({r.anchor})" if r.anchor else "")
        lines.append(f"- {where}: " + ", ".join(f"{n} {d:.1f}" for n, d in top))
    anchored = [r for r in results if r.anchor and r.failures]
    if anchored:
        lines += ["", "## Failures at the anchors", ""]
        for r in anchored:
            lines += [f"- {r.anchor}: " + "; ".join(r.failures)]
    return "\n".join(lines) + "\n"


FIGURE_AT = Location(550, 100, 10, 0)
FIGURE_GLYPHS = 4  # the worst at FIGURE_AT


def figure(ttf: Path, r: PointResult, path: Path) -> None:
    """The worst glyphs of `r` (interior): the directly generated paint in grey,
    the instance's outline in red, a circle where they are farthest apart."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.ndimage import distance_transform_edt

    from tools.check.compare import _cover_box
    from tools.check.raster import glyph_box

    glyphs = instance(ttf, r.loc)
    chars = chars_at(r.loc, forced=forced_for(r.loc))
    by_name = {glyph_identity(c.name)[0]: c for c in chars.values()}
    names = sorted(r.distances, key=lambda n: -r.distances[n])[:FIGURE_GLYPHS]
    fig, axs = plt.subplots(1, len(names), figsize=(4 * len(names), 5))
    for ax, name in zip(axs, names):
        ch, out = by_name[name], glyphs[name]
        ref, img = _tight_images(ch, out, TIGHT_RES)
        box = _cover_box(glyph_box(ch, TIGHT_RES), out.polygons(), TIGHT_RES)
        x0, y0, x1, y1 = (v / TIGHT_RES for v in box)
        ax.imshow(ref, cmap="Greys", vmin=0, vmax=2.5, extent=(x0, x1, y0, y1), interpolation="nearest")
        for p in out.polygons():
            ax.plot(p[:, 0], p[:, 1], color="#c0392b", lw=0.8)
        # the farthest boundary pixel, either way
        best = (-1.0, 0.0, 0.0)
        for e, other in ((_boundary(img), _boundary(ref)), (_boundary(ref), _boundary(img))):
            d = np.where(e, distance_transform_edt(~other), 0)
            j, i = np.unravel_index(int(d.argmax()), d.shape)
            if d[j, i] > best[0]:
                best = (float(d[j, i]), x0 + (i + 0.5) / TIGHT_RES, y1 - (j + 0.5) / TIGHT_RES)
        ax.plot(best[1], best[2], "o", ms=18, mfc="none", mec="#1f4e9c", mew=1.5)
        ax.set_title(f"{name}: {r.distances[name]:.1f} units", fontsize=10)
        ax.set_aspect("equal")
        ax.tick_params(labelsize=7)
    fig.suptitle(
        f"{location_text(r.loc)}: direct generation (grey) and the two-master instance (red); "
        "circle = farthest apart",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="white")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import time

    from tools.build.variable import build_variable
    from tools.space.masters import masters_at

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ttf", type=Path, help="a built font (default: build one)")
    ap.add_argument("--anchors", nargs="+", default=["cmr10", "cmb10"], help="the masters")
    ap.add_argument("--out", type=Path, default=EVIDENCE)
    args = ap.parse_args(argv)
    ttf = args.ttf
    if ttf is None:
        ttf = build_variable(masters_at([ANCHORS[a] for a in args.anchors]), ROOT / "build" / "measure").ttf
    points = [(ANCHORS[a], a) for a in args.anchors] + [(loc, None) for loc in INTERIOR]
    start = time.perf_counter()
    results = measure_points(ttf, points)
    seconds = time.perf_counter() - start
    text = report(ttf, args.anchors, results, seconds)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    figure(ttf, next(r for r in results if r.loc == FIGURE_AT), args.out.with_suffix(".png"))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
