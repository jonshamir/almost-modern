"""Phase 3 groundwork: ways to cut the variable font's points and bytes, measured.

    python -m tools.check.point_reduction --src DIR [--stage STAGE ...] [--workers 6]

DIR holds a placement's masters (ComputerPostmodern.designspace, its cubic UFOs,
before cu2qu) and the TTF and WOFF2 built from them
(tools.build.variable). Nothing here changes a product module: every
variant is built beside the baseline, under build/point-reduction/, from the
same UFOs and the build's own functions (quantize_across, the variation
model of master_model), and measured at the 21 anchors by
tools.space.measure.measure_points (every check_glyph check and the
advances). The tables and figures go to EVIDENCE.

Stages (in order; each saves its results as JSON under WORK, `report`
reads them all):

- baseline: per glyph on- and off-curve points, glyf and gvar bytes, the
  sample's WOFF2 share (the font's WOFF2 less the font's with the glyph
  emptied), and the anchors.
- budget: the tight distance of the engine's own outline (the UFO's
  cubics) of every glyph at the 21 anchors (all of them masters), beside the
  built font's (baseline): how much of the tight tolerance is left for
  cu2qu once the engine and rounding have taken theirs.
- lossless: (1) on-curve points that are the midpoint of their off-curve
  neighbours in every master; (2) collinear on-curve points between two
  lines, and points coincident with a neighbour, in every master (both
  decided in delta space, exactly: true in the default and in every
  tuple's deltas is true at every master and everywhere between); (3) gvar
  IUP at tolerance 0: a delta is left out only where IUP gives it back
  exactly, and only where that makes the tuple smaller. Whole font; each
  alone and all three; the masters checked against the baseline through
  fontTools' instancer.
- cu2qu: the sample re-quantized at CU2QU_ERRORS (quantize_across, with the
  masters' paint), spliced into the baseline font one tolerance at a time;
  the tight distance of the engine's outline (E), of cu2qu's floats (Q) and
  of the rounded outline (T) at the anchors that are masters.
- union: skia-pathops' union of each glyph in every master (cubic, before
  cu2qu); a glyph qualifies where every master's result has the same
  contours, point types and start points, by the original segments each
  on-curve point lies on. Whole font for the counts; the sample's
  qualifiers quantized and measured.
- refit: consecutive cubics merged into one where one cubic, with the run's
  end tangents, fits the run within REFIT_ERRORS in every master; REFIT
  glyphs only, quantized and measured.
- proxy: the whole font rebuilt from the UFOs for each of PROXIES (cu2qu
  tolerance, refitting), rounded onto the lattice quantize_across uses but
  without its repair (which takes about an hour per build): sizes for the
  whole font, where the sample alone misleads (brotli shares bytes between
  glyphs that draw one serif; changing a few glyphs breaks that sharing),
  and the anchors, beside the same proxy at the build's 0.25 (plain
  rounding leaves pinholes that the repair closes). Per glyph, the largest
  tolerance whose proxy passes the anchors gives an adaptive font.
- components: contours equal up to a translation (and the half-turn, and the
  mirrors) in every master: exactly in the font's deltas, and in the
  engine's floats within COMPONENT_TOL.
- cff2: ufo2ft.compileVariableCFF2 from the same UFOs (specialized and
  subroutinized); sizes, and every glyph at the anchors.
- combo: the lossless set on the whole font, and that set with the union
  and the largest cu2qu tolerance that keeps each sample glyph within the
  anchors' checks.
- report: EVIDENCE/tables.md and the figures.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import pickle
import sys
import time
from array import array
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build" / "point-reduction"
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "point-reduction"
COMMAND = "python -m tools.check.point_reduction"
SAMPLE = ("H", "n", "a", "e", "g", "o", "s", "ampersand", "f_l", "percent", "B", "m")
CU2QU_ERRORS = (0.5, 1.0, 2.0)  # font units; the build's is CUBIC_ERROR_UNITS (0.25)
REFIT = ("o", "s", "H")
REPRO = ("H", "o")  # re-quantized at the build's tolerance: the TTF's own coordinates back
REFIT_ERRORS = (0.25, 0.5)  # units: a merged cubic's distance from the run it replaces
COMPONENT_TOL = 1e-3  # units: the engine's floats, equal up to translation
LABEL_TOL = 1e-2  # units: an on-curve point of the union lies on an original segment
WORKERS = 6
STAGES = ("baseline", "budget", "lossless", "cu2qu", "union", "refit", "proxy", "components", "cff2", "combo", "report")
TAGS = ("wght", "wdth", "opsz", "slnt")
AXIS_TAGS = {"Weight": "wght", "Width": "wdth", "Optical size": "opsz", "Slant": "slnt"}
OVERLAP_SIMPLE = 0x40


# --- the source ----------------------------------------------------------------


def _snap(loc):
    """A designspace location (slnt written to 6 decimals) as the anchor's
    own Location where it is one."""
    from tools.space.axes import ANCHORS

    for a in ANCHORS.values():
        if all(abs(getattr(a, t) - getattr(loc, t)) < 1e-5 for t in TAGS):
            return a
    return loc


@dataclass
class Source:
    dir: Path

    def __post_init__(self):
        from fontTools.designspaceLib import DesignSpaceDocument

        from tools.build.quantize import master_model, variation_model
        from tools.space.axes import Location

        self.dir = Path(self.dir)
        self.designspace = self.dir / "ComputerPostmodern.designspace"
        self.doc = DesignSpaceDocument.fromfile(self.designspace)
        self.model = master_model(self.doc)
        self.supports = variation_model(self.doc).supports
        self.locs = [
            _snap(Location(**{AXIS_TAGS[k]: v for k, v in s.location.items()})) for s in self.doc.sources
        ]
        self.ufos = [Path(s.path) for s in self.doc.sources]
        self.ttf = self.dir / "ComputerPostmodern[wght,wdth,opsz,slnt].ttf"

    def glyph_fonts(self, name: str):
        """One ufoLib2 font per master holding only `name` (cubic, floats)."""
        import ufoLib2

        out = []
        for p in self.ufos:
            src = ufoLib2.Font.open(p, lazy=True)
            f = ufoLib2.Font()
            f.info.unitsPerEm = src.info.unitsPerEm
            g = f.newGlyph(name)
            src[name].draw(g.getPen())
            g.width = src[name].width
            out.append(f)
        return out

    def chars(self, name: str) -> list:
        """The glyph's Char in every master (its paint: quantize's reference)."""
        from tools.space.generate import chars_at
        from tools.space.masters import Master, master_glyphs, sides

        return [
            master_glyphs(Master(loc, chars_at(loc, forced=sides(False)), chars_at(loc, forced=sides(True))))[name]
            for loc in self.locs
        ]

    def anchor_masters(self) -> dict[int, str]:
        """Master index -> anchor name, for the anchors that are masters."""
        from tools.space.axes import ANCHORS

        return {i: a for i, loc in enumerate(self.locs) for a, l in ANCHORS.items() if l == loc}


def _f2(v: float) -> float:
    from fontTools.misc.fixedTools import floatToFixedToFloat

    return floatToFixedToFloat(v, 14)


def _key(axes: dict) -> tuple:
    return tuple(sorted((t, tuple(_f2(v) for v in tri)) for t, tri in axes.items()))


def tuples_by_position(tt, name: str, supports) -> list:
    """The glyph's TupleVariations by the model's position (None where gvar
    has none for that region; position 0, the default, is None)."""
    by = {_key(tv.axes): tv for tv in tt["gvar"].variations.get(name, [])}
    return [None] + [by.get(_key(s)) for s in supports[1:]]


def glyph_deltas(tt, name: str, supports) -> tuple[np.ndarray, np.ndarray]:
    """(the default's points (n, 2), the deltas by position (P, n, 2), the
    default's row zero) of a simple glyph, phantom points left out."""
    g = tt["glyf"][name]
    n = len(g.coordinates)
    tvs = tuples_by_position(tt, name, supports)
    d = np.zeros((len(supports), n, 2), dtype=np.int64)
    for k, tv in enumerate(tvs):
        if tv is not None:
            d[k] = [c if c is not None else (0, 0) for c in tv.coordinates[:n]]
    return np.array(g.coordinates, dtype=np.int64).reshape(-1, 2), d


def master_coords(default: np.ndarray, deltas: np.ndarray, model) -> np.ndarray:
    """Every master's coordinates (M, n, 2), in the sources' order, as the
    font gives them (master_model's arithmetic)."""
    order, weights = model
    rows = [default.astype(float)] + [deltas[k].astype(float) for k in range(1, len(order))]
    out = np.zeros((len(order),) + default.shape, dtype=float)
    for k, i in enumerate(order):
        base = sum((w * rows[j] for j, w in weights[k].items()), np.zeros(default.shape))
        out[i] = base + rows[k]
    return out


def deltas_of(masters: np.ndarray, model) -> np.ndarray:
    """Whole deltas by position from master coordinates (M, n, 2), as
    exact_variations takes them: each master less its base, rounded."""
    order, weights = model
    rows: list[np.ndarray] = []
    for k, i in enumerate(order):
        base = sum((w * rows[j] for j, w in weights[k].items()), np.zeros(masters.shape[1:]))
        rows.append(np.round(masters[i] - base))
    return np.array(rows, dtype=np.int64)


def splice(tt, name: str, masters: np.ndarray, on: list[bool], ends: list[int], src: Source) -> None:
    """Replace a simple glyph's outline in `tt` with master coordinates
    (M, n, 2, sources' order), on-curve flags and contour ends, in place:
    glyf from the default, gvar from deltas_of; the phantom points' deltas
    (the advances) kept."""
    from fontTools.ttLib.tables import ttProgram
    from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    glyf, hmtx = tt["glyf"], tt["hmtx"]
    old_n = len(glyf[name].coordinates)
    tvs = tuples_by_position(tt, name, src.supports)
    d = deltas_of(masters, src.model)
    if np.any(d[0] != masters[0]):
        raise ValueError(f"{name}: the default master is not whole")
    g = Glyph()
    g.numberOfContours = len(ends)
    g.coordinates = GlyphCoordinates([(int(x), int(y)) for x, y in d[0]])
    flags = array("B", [1 if o else 0 for o in on])
    flags[0] |= OVERLAP_SIMPLE
    g.flags = flags
    g.endPtsOfContours = list(ends)
    g.program = ttProgram.Program()
    g.program.fromBytecode(b"")
    g.recalcBounds(glyf)
    glyf[name] = g
    hmtx[name] = (hmtx[name][0], g.xMin)
    out = []
    for k in range(1, len(src.supports)):
        tv = tvs[k]
        phantom = [c if c is not None else (0, 0) for c in tv.coordinates[old_n:]] if tv else [(0, 0)] * 4
        coords = [(int(x), int(y)) for x, y in d[k]] + list(phantom)
        if any(v for p in coords for v in p):
            out.append(TupleVariation(dict(tv.axes) if tv else dict(src.supports[k]), coords))
    tt["gvar"].variations[name] = out


def font_bytes(tt) -> dict:
    """glyf, gvar, TTF and WOFF2 bytes of a font (compiled afresh)."""
    from fontTools.ttLib import TTFont

    b = io.BytesIO()
    tt.flavor = None
    tt.recalcTimestamp = False  # head.modified as it is: equal fonts, equal bytes
    tt.save(b)
    data = b.getvalue()
    f = TTFont(io.BytesIO(data))
    out = {"ttf": len(data), "glyf": len(f.getTableData("glyf")), "gvar": len(f.getTableData("gvar"))}
    # without this the save stamps head.modified with the time, and brotli's
    # output moves by some hundred bytes from one save to the next
    f.recalcTimestamp = False
    f.flavor = "woff2"
    w = io.BytesIO()
    f.save(w)
    out["woff2"] = len(w.getvalue())
    return out


def glyph_gvar_bytes(tt) -> dict[str, int]:
    """Each glyph's gvar data in bytes, as gvar.compile packs it."""
    from fontTools.ttLib.tables import TupleVariation as tvmod
    from fontTools.ttLib.tables._g_v_a_r import compileGlyph_

    gvar = tt["gvar"]
    tags = [a.axisTag for a in tt["fvar"].axes]
    shared = tvmod.compileSharedTuples(tags, [v for vs in gvar.variations.values() for v in vs])
    idx = {c: i for i, c in enumerate(shared)}
    return {
        n: len(compileGlyph_(gvar.gid_size, gvar.variations.get(n, []), 0, tags, idx))
        if gvar.variations.get(n)
        else 0
        for n in tt.getGlyphOrder()
    }


def glyph_glyf_bytes(tt) -> dict[str, int]:
    glyf = tt["glyf"]
    out = {}
    for n in tt.getGlyphOrder():
        data = glyf[n].compile(glyf, recalcBBoxes=False)
        out[n] = len(data) + (len(data) % 4 and 4 - len(data) % 4)
    return out


def counts(tt, name: str) -> tuple[int, int]:
    """(on-curve, off-curve) points of a glyph in the font."""
    g = tt["glyf"][name]
    if g.numberOfContours <= 0:
        return 0, 0
    on = sum(1 for f in g.flags if f & 1)
    return on, len(g.flags) - on


def _flags_ends(tt, name):
    g = tt["glyf"][name]
    return [bool(f & 1) for f in g.flags], list(g.endPtsOfContours)


def _save(tt, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tt.flavor = None
    tt.recalcTimestamp = False
    tt.save(path)
    return path


def _load(path):
    """A font with its gvar decompiled whole: gvar reads each glyph's point
    count from glyf when it decompiles it, so it must before glyf changes."""
    from fontTools.ttLib import TTFont

    tt = TTFont(str(path))
    if "gvar" in tt:
        tt["gvar"].ensureDecompiled()
    return tt


def _write(name: str, data) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / f"{name}.json").write_text(json.dumps(data, indent=1, default=float))


def _read(name: str):
    return json.loads((WORK / f"{name}.json").read_text())


# --- measuring at the anchors ----------------------------------------------------


def anchors(ttf: Path, workers: int) -> dict:
    """measure_points at the 21 anchors: per anchor the glyphs' tight
    distances and the failures (every check_glyph check, the advances)."""
    from tools.space.axes import ANCHORS
    from tools.space.measure import measure_points

    res = measure_points(ttf, [(loc, a) for a, loc in ANCHORS.items()], workers)
    return {r.anchor: {"distances": r.distances, "failures": r.failures} for r in res}


def anchor_summary(m: dict, glyphs) -> dict:
    """Per glyph: the worst tight distance over the anchors, and its failures."""
    out = {}
    for g in glyphs:
        worst = max(r["distances"].get(g, 0.0) for r in m.values())
        fails = [f"{a}: {f}" for a, r in m.items() for f in r["failures"] if f.split(":")[0] == g]
        out[g] = {"worst_tight": worst, "failures": fails}
    return out


def woff2_share_job(ttf: str, name: str) -> int:
    """The WOFF2 bytes of the font with `name` emptied (no contours, no gvar)."""
    from fontTools.ttLib.tables._g_l_y_f import Glyph

    tt = _load(ttf)
    tt["glyf"][name] = Glyph()
    tt["gvar"].variations.pop(name, None)
    return font_bytes(tt)["woff2"]


def _pool(jobs, workers):
    from tools.space.pool import run_parallel

    res = run_parallel(jobs, workers, quiet=True)
    bad = [r.error for r in res if not r.ok]
    if bad:
        raise RuntimeError(bad[0])
    return [r.value for r in res]


# --- stage: baseline -----------------------------------------------------------


def stage_baseline(src: Source, workers: int) -> None:
    tt = _load(src.ttf)
    sizes = font_bytes(tt)
    gv, gl = glyph_gvar_bytes(tt), glyph_glyf_bytes(tt)
    per = {}
    for n in tt.getGlyphOrder():
        on, off = counts(tt, n)
        per[n] = {"on": on, "off": off, "glyf": gl[n], "gvar": gv[n]}
    shares = _pool([(woff2_share_job, (str(src.ttf), n), {}) for n in SAMPLE], workers)
    for n, w in zip(SAMPLE, shares):
        per[n]["woff2_share"] = sizes["woff2"] - w
    m = anchors(src.ttf, workers)
    _write("baseline", {"sizes": sizes, "glyphs": per, "anchors": m, "tuples": len(src.supports) - 1})


# --- stage: budget ------------------------------------------------------------------


def budget_job(src_dir: str, master: int, anchor: str) -> dict:
    """At an anchor that is a master: each glyph's engine outline (the UFO's
    cubics; the branch the font's rule draws there) against the anchor's
    paint, by measure's own tight distance (the paint's edge from the
    baseline's measure cache, painted here where it is not there)."""
    import ufoLib2

    from tools.build.glyphs import alternate_name, glyph_identity
    from tools.build.quantize import glyph_polygons
    from tools.build.rounding import Drawn
    from tools.check.compare import TIGHT_RES
    from tools.space.axes import ANCHORS
    from tools.space.branches import BRANCHES, DEFAULT_SIDE, rule_side
    from tools.space.generate import chars_at
    from tools.space.measure import PointCache, edge_distance, out_edge, point_key, ref_edge

    src = Source(Path(src_dir))
    loc = ANCHORS[anchor]
    ufo = ufoLib2.Font.open(src.ufos[master], lazy=True)
    refs = PointCache(point_key(loc, anchor)).refs()
    out = {}
    for code, ch in sorted(chars_at(loc).items()):
        name = glyph_identity(ch.name)[0]
        if name not in ufo:
            continue
        srcname = name
        if name in BRANCHES and rule_side(name, loc) != DEFAULT_SIDE[name]:
            srcname = alternate_name(name)
        edge = refs[name].tight_edge if name in refs else ref_edge(ch)
        out[name] = edge_distance(edge, out_edge(ch, Drawn(name, glyph_polygons(ufo[srcname]))), TIGHT_RES)
    return out


def stage_budget(src: Source, workers: int) -> None:
    am = src.anchor_masters()
    res = _pool([(budget_job, (str(src.dir), i, a), {}) for i, a in am.items()], workers)
    base = _read("baseline")["anchors"]
    out = {a: {"E": r, "T": base[a]["distances"]} for (i, a), r in zip(am.items(), res)}
    _write("budget", out)


# --- stage: lossless (ideas 1-3) -------------------------------------------------


def _contour_ranges(ends):
    start = 0
    for last in ends:
        yield list(range(start, last + 1))
        start = last + 1


def _on_line(A: np.ndarray, i: int, p: int, q: int) -> bool:
    """Point i lies on the segment p-q at one parameter t in [0, 1] in the
    default and in every tuple (A: (P, n, 2) with the default as row 0):
    exactly, so at every master and between."""
    ab, ap = A[:, q] - A[:, p], A[:, i] - A[:, p]
    d = ab[0]
    if not d.any():
        return False
    ax = 0 if d[0] else 1
    t = Fraction(int(ap[0][ax]), int(d[ax]))
    if not 0 <= t <= 1:
        return False
    return all(Fraction(int(ap[j][c])) == t * int(ab[j][c]) for j in range(len(A)) for c in (0, 1))


def lossless_drops(A: np.ndarray, on: list[bool], ends: list[int], ideas: set[str]) -> dict[int, str]:
    """Point index -> why it can go: 'implied' (idea 1: an on-curve point at
    the midpoint of two off-curve neighbours), 'collinear' (an on-curve
    point inside a straight run of on-curve points), 'coincident' (a point
    at its successor's place: two on-curve points, or an off-curve point on
    an on-curve one). All in the default and every tuple; one pass,
    no two neighbours dropped together."""
    drop: dict[int, str] = {}
    for idx in _contour_ranges(ends):
        m = len(idx)
        if m < 4:
            continue
        for k, i in enumerate(idx):
            p, q = idx[k - 1], idx[(k + 1) % m]
            if p in drop or q in drop or len(idx) - sum(j in drop for j in idx) <= 3:
                continue
            if "1" in ideas and on[i] and not on[p] and not on[q]:
                if np.all(2 * A[:, i] == A[:, p] + A[:, q]):
                    drop[i] = "implied"
                    continue
            if "2" in ideas:
                if on[i] and on[p] and on[q] and _on_line(A, i, p, q):
                    drop[i] = "collinear"
                elif np.all(A[:, i] == A[:, q]) and (on[i] == on[q] or not on[i]) and (on[i] or on[q]):
                    # two on-curve points at one place, or an off-curve point on
                    # the on-curve point it leads to (a quadratic with its control
                    # at an end is a line)
                    if not (not on[i] and not on[p]):  # keep implied points as they are
                        drop[i] = "coincident"
                elif np.all(A[:, i] == A[:, p]) and not on[i] and on[p] and on[q]:
                    drop[i] = "coincident"
    return drop


def apply_drops(tt, name: str, drop: dict[int, str], src: Source) -> None:
    """Remove points from a glyph and its tuples, in place."""
    if not drop:
        return
    g = tt["glyf"][name]
    n = len(g.coordinates)
    keep = [i for i in range(n) if i not in drop]
    on, ends = _flags_ends(tt, name)
    new_ends, c = [], 0
    for idx in _contour_ranges(ends):
        c += sum(i not in drop for i in idx)
        new_ends.append(c - 1)
    g.coordinates = type(g.coordinates)([g.coordinates[i] for i in keep])
    flags = array("B", [1 if on[i] else 0 for i in keep])
    flags[0] |= OVERLAP_SIMPLE
    g.flags = flags
    g.endPtsOfContours = new_ends
    g.recalcBounds(tt["glyf"])
    for tv in tt["gvar"].variations.get(name, []):
        tv.coordinates = [tv.coordinates[i] for i in keep] + list(tv.coordinates[n:])


def iup_exact(tt, names=None) -> tuple[int, int]:
    """Idea 3, in place: each tuple's deltas IUP gives back exactly
    (tolerance 0, checked by rebuilding them) left out, where the tuple then
    packs smaller. Returns (deltas left out, deltas in all)."""
    from fontTools.varLib.iup import iup_delta, iup_delta_optimize

    glyf, gvar = tt["glyf"], tt["gvar"]
    left = total = 0
    for name in names or tt.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours <= 0:
            continue
        n = len(g.coordinates)
        orig, control = glyf._getCoordinatesAndControls(name, tt["hmtx"].metrics)
        ends = control.endPts
        for tv in gvar.variations.get(name, []):
            d = [c if c is not None else (0, 0) for c in tv.coordinates]
            opt = iup_delta_optimize(d, orig, ends, tolerance=0)
            back = iup_delta(list(opt), orig, ends)
            if any(a[0] != b[0] or a[1] != b[1] for a, b in zip(back, d)):
                raise ValueError(f"{name}: IUP does not give the deltas back")
            total += n
            if None not in opt:
                continue
            tags = sorted(tv.axes)
            before = sum(len(x) for x in tv.compile(tags))
            trial = type(tv)(tv.axes, opt)
            if sum(len(x) for x in trial.compile(tags)) < before:
                tv.coordinates = opt
                left += sum(1 for x in opt[:n] if x is None)
    return left, total


def masters_job(base: str, new: str, loc: dict, keep: dict) -> dict:
    """At one master (fontTools' instancer, unrounded), per glyph of `keep`
    (name -> the indices of the base glyph's points the new glyph keeps):
    the largest of the kept points' moves and, where points went, the
    distance between the two outlines (each sampled, to the other's
    nearest point, refined on its segment): 0 for a lossless change."""
    from fontTools.varLib.instancer import instantiateVariableFont

    a = instantiateVariableFont(_load(base), loc)
    b = instantiateVariableFont(_load(new), loc)
    out = {}
    for name, kept in keep.items():
        ga, gb = a["glyf"][name], b["glyf"][name]
        pa = np.array(ga.coordinates, dtype=float).reshape(-1, 2)
        pb = np.array(gb.coordinates, dtype=float).reshape(-1, 2)
        d = float(np.abs(pa[kept] - pb).max()) if len(kept) == len(pb) else math.inf
        if len(kept) < len(pa) and d < math.inf:
            sa = _segments(pa, [bool(f & 1) for f in ga.flags], list(ga.endPtsOfContours))
            sb = _segments(pb, [bool(f & 1) for f in gb.flags], list(gb.endPtsOfContours))
            d = max(d, _outline_distance(sa, sb), _outline_distance(sb, sa))
        out[name] = d
    return out


def _seg_point(s, t):
    t = np.asarray(t, dtype=float)[..., None]
    if s[0] == "l":
        return s[1] + t * (s[2] - s[1])
    return (1 - t) ** 2 * s[1] + 2 * (1 - t) * t * s[2] + t**2 * s[3]


def _outline_distance(sa, sb) -> float:
    """The largest distance from samples of outline `sa` to outline `sb`
    (segments as _segments makes them): nearest of a dense sampling, then
    refined by Newton's method on that segment."""
    from scipy.spatial import cKDTree

    ts = np.linspace(0, 1, 9)
    qa = np.vstack([_seg_point(s, ts) for s in sa])
    dense_t = np.linspace(0, 1, 257)
    pts = np.vstack([_seg_point(s, dense_t) for s in sb])
    owner = np.repeat(np.arange(len(sb)), len(dense_t))
    tpar = np.tile(dense_t, len(sb))
    _, k = cKDTree(pts).query(qa)
    worst = 0.0
    for q, kk in zip(qa, k):
        s, t = sb[owner[kk]], float(tpar[kk])
        if s[0] == "l":
            ab = s[2] - s[1]
            L = float(ab @ ab)
            t = 0.0 if L == 0 else min(1.0, max(0.0, float((q - s[1]) @ ab) / L))
        else:
            p0, c, p2 = s[1], s[2], s[3]
            for _ in range(8):
                pt = _seg_point(s, t)
                d1 = 2 * (1 - t) * (c - p0) + 2 * t * (p2 - c)
                d2 = 2 * (p2 - 2 * c + p0)
                den = float(d1 @ d1 + (pt - q) @ d2)
                if abs(den) < 1e-12:
                    break
                t = min(1.0, max(0.0, t - float((pt - q) @ d1) / den))
        worst = max(worst, float(np.hypot(*(_seg_point(s, t) - q))))
    return worst


def _segments(pts, on, ends):
    """A TrueType outline as line and quadratic segments (implied points made)."""
    segs = []
    for idx in _contour_ranges(ends):
        P = [pts[i] for i in idx]
        F = [on[i] for i in idx]
        m = len(P)
        k0 = next((k for k in range(m) if F[k]), None)
        if k0 is None:
            start = (P[-1] + P[0]) / 2
            seq = list(range(m))
        else:
            start = P[k0]
            seq = [(k0 + 1 + j) % m for j in range(m)]
        cur, offs = start, []
        for k in seq:
            if F[k]:
                if offs:
                    for j, c in enumerate(offs[:-1]):
                        nxt = (c + offs[j + 1]) / 2
                        segs.append(("q", cur, c, nxt))
                        cur = nxt
                    segs.append(("q", cur, offs[-1], P[k]))
                else:
                    segs.append(("l", cur, P[k]))
                cur, offs = P[k], []
            else:
                offs.append(P[k])
        if offs:
            for j, c in enumerate(offs):
                nxt = (c + offs[j + 1]) / 2 if j + 1 < len(offs) else start
                segs.append(("q", cur, c, nxt))
                cur = nxt
        elif not np.array_equal(cur, start):
            segs.append(("l", cur, start))
    return segs


def check_masters(base: Path, new: Path, src: Source, workers: int, keep: dict) -> float:
    """The worst masters_job distance over every master and glyph of `keep`."""
    jobs = [
        (masters_job, (str(base), str(new), {t: getattr(loc, t) for t in TAGS}, keep), {}) for loc in src.locs
    ]
    worst = 0.0
    for r in _pool(jobs, workers):
        worst = max([worst, *r.values()])
    return worst


# label, ideas 1 and 2 by number, idea 3 (IUP)
LOSSLESS = (("1", {"1"}, False), ("2", {"2"}, False), ("3", set(), True), ("1+2", {"1", "2"}, False), ("1+2+3", {"1", "2"}, True))


def stage_lossless(src: Source, workers: int) -> None:
    base = _load(src.ttf)
    names = [n for n in base.getGlyphOrder() if base["glyf"][n].numberOfContours > 0]
    out = {"variants": {}}
    for label, ideas, iup in LOSSLESS:
        tt = _load(src.ttf)
        why: dict[str, int] = {}
        per, keep = {}, {}
        for name in names:
            d0, d = glyph_deltas(tt, name, src.supports)
            A = np.concatenate([d0[None], d[1:]])
            on, ends = _flags_ends(tt, name)
            drop = lossless_drops(A, on, ends, ideas) if ideas else {}
            for v in drop.values():
                why[v] = why.get(v, 0) + 1
            apply_drops(tt, name, drop, src)
            per[name] = len(drop)
            keep[name] = [i for i in range(len(on)) if i not in drop]
        inferred = total = 0
        if iup:
            inferred, total = iup_exact(tt)
        path = _save(tt, WORK / f"lossless-{label}.ttf")
        tt = _load(path)
        sizes = font_bytes(tt)
        gv = glyph_gvar_bytes(tt)
        worst = check_masters(src.ttf, path, src, workers, keep)
        out["variants"][label] = {
            "dropped": why,
            "dropped_by_glyph": {n: per[n] for n in SAMPLE},
            "iup_inferred": inferred,
            "iup_total": total,
            "sizes": sizes,
            "gvar_by_glyph": {n: gv[n] for n in SAMPLE},
            "points": sum(sum(counts(tt, n)) for n in names),
            "master_worst": worst,
        }
        print(label, why, inferred, total, sizes, worst, flush=True)
    out["best"] = min(out["variants"], key=lambda k: out["variants"][k]["sizes"]["woff2"])
    out["anchors"] = anchors(WORK / "lossless-1+2+3.ttf", workers)
    _write("lossless", out)


# --- re-quantizing a glyph (ideas 4-6) ------------------------------------------------


def quantize_job(src_dir: str, name: str, err: float, variant=None) -> dict:
    """quantize_run, kept under WORK/quantize/ by its arguments (a re-run of a
    stage skips the glyphs already done; delete the directory after a change
    to the UFOs or to the build's code)."""
    import hashlib

    key = hashlib.sha256(repr((str(src_dir), name, float(err), variant)).encode()).hexdigest()[:16]
    path = WORK / "quantize" / f"{name}-{err:g}-{key}.pkl"
    if path.exists():
        return pickle.loads(path.read_bytes())
    out = quantize_run(src_dir, name, err, variant)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(out))
    tmp.replace(path)
    return out


def quantize_run(src_dir: str, name: str, err: float, variant=None) -> dict:
    """The glyph from the UFOs as the build makes it (cu2qu within `err`
    over all masters together, then quantize_across against the engine's
    outline and the masters' paint), after `variant`: None, "union"
    (skia-pathops, when the masters' results agree, else None is returned)
    or ("refit", tolerance). Also the tight distance of E (the engine's
    outline), Q (cu2qu's floats) and T (the result) at the anchors that are
    masters."""
    from fontTools.cu2qu.ufo import fonts_to_quadratic

    from tools.build.quantize import PaintInk, _contours, _polys, glyph_polygons, quantize_across
    from tools.build.rounding import Drawn
    from tools.check.compare import TIGHT_RES
    from tools.space.measure import edge_distance, out_edge, ref_edge

    src = Source(Path(src_dir))
    fonts = src.glyph_fonts(name)
    refs = [glyph_polygons(f[name]) for f in fonts]
    info: dict = {}
    if variant == "union":
        ok, why, fonts = union_masters(fonts, name)
        info["union"] = why
        if not ok:
            return {"ok": False, "why": why}
    elif isinstance(variant, (tuple, list)) and variant[0] == "refit":
        fonts, merged = refit_masters(fonts, name, float(variant[1]))
        info["merged_knots"] = merged
    cubic_points = sum(len(c) for c in fonts[0][name].contours)
    chars = src.chars(name)
    start = time.perf_counter()
    fonts_to_quadratic(fonts, max_err=err, reverse_direction=True, remember_curve_type=False)
    floats, on = zip(*(_contours(f[name]) for f in fonts))
    out, left = quantize_across(refs, list(floats), on[0], src.model, 2000, [PaintInk(c) for c in chars])
    seconds = time.perf_counter() - start
    budget = {}
    for i, a in src.anchor_masters().items():
        ch = chars[i]
        ref = ref_edge(ch)  # the paint's boundary, painted once
        budget[a] = {
            k: edge_distance(ref, out_edge(ch, Drawn(name, polys)), TIGHT_RES)
            for k, polys in (("E", refs[i]), ("Q", _polys(floats[i], on[0])), ("T", _polys(out[i], on[0])))
        }
    flat_on = [f for c in on[0] for f in c]
    ends = list(np.cumsum([len(c) for c in on[0]]) - 1)
    coords = [[p for c in m for p in c] for m in out]
    return {
        "ok": True,
        "coords": coords,
        "on": flat_on,
        "ends": [int(e) for e in ends],
        "left": int(sum(left)),
        "seconds": seconds,
        "budget": budget,
        "cubic_points": cubic_points,
        **info,
    }


def _splice_results(base_ttf: Path, results: dict, src: Source, out: Path) -> Path:
    tt = _load(base_ttf)
    for name, r in results.items():
        splice(tt, name, np.array(r["coords"], dtype=float), r["on"], r["ends"], src)
    return _save(tt, out)


def _variant_report(base_ttf: Path, path: Path, names, workers: int) -> dict:
    tt = _load(path)
    sizes = font_bytes(tt)
    gv = glyph_gvar_bytes(tt)
    m = anchors(path, workers)
    return {
        "sizes": sizes,
        "glyphs": {n: {"on": counts(tt, n)[0], "off": counts(tt, n)[1], "gvar": gv[n]} for n in names},
        "anchors": anchor_summary(m, names),
        "all_failures": [f"{a}: {f}" for a, r in m.items() for f in r["failures"]],
    }


def stage_cu2qu(src: Source, workers: int) -> None:
    jobs, keys = [], []
    for err in CU2QU_ERRORS:
        for name in SAMPLE:
            jobs.append((quantize_job, (str(src.dir), name, err), {}))
            keys.append((err, name))
    # the build's own tolerance on two glyphs: the re-run must give the TTF back
    for name in REPRO:
        jobs.append((quantize_job, (str(src.dir), name, 0.25), {}))
        keys.append((0.25, name))
    t = time.time()
    results = dict(zip(keys, _pool(jobs, workers)))
    print(f"quantized {len(jobs)} in {time.time() - t:.0f} s", flush=True)
    pickle.dump(results, open(WORK / "cu2qu-results.pkl", "wb"))
    out = {"budget": {}, "variants": {}, "seconds": {}}
    for (err, name), r in results.items():
        out["budget"].setdefault(str(err), {})[name] = r["budget"]
        out["seconds"].setdefault(str(err), {})[name] = r["seconds"]
    # the 0.25 re-run is the build's: check it gives the TTF's coordinates back
    tt = _load(src.ttf)
    repro = 0.0
    for name in REPRO:
        d0, d = glyph_deltas(tt, name, src.supports)
        ref = master_coords(d0, d, src.model)
        repro = max(repro, float(np.abs(np.array(results[(0.25, name)]["coords"]) - ref).max()))
    out["reproduces_build"] = repro
    for err in CU2QU_ERRORS:
        path = _splice_results(src.ttf, {n: results[(err, n)] for n in SAMPLE}, src, WORK / f"cu2qu-{err:g}.ttf")
        out["variants"][str(err)] = _variant_report(src.ttf, path, SAMPLE, workers)
        out["variants"][str(err)]["left"] = {n: results[(err, n)]["left"] for n in SAMPLE}
        print(err, out["variants"][str(err)]["sizes"], flush=True)
    _write("cu2qu", out)


# --- idea 4: overlap removal -------------------------------------------------------


def _cubic_segments(glyph) -> list[list[np.ndarray]]:
    """A cubic glyph's closed contours as segments, (4, 2) cubics and (2, 2)
    lines, read from its points (so that a closing line of no length in one
    master is still a segment there, as in the others); quadratic pieces
    (pathops writes some) raised to cubics exactly."""
    from fontTools.pens.basePen import decomposeQuadraticSegment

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


def _draw_segments(glyph, contours) -> None:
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


def _point_on(p: np.ndarray, segs: list[list[np.ndarray]], tol: float) -> tuple:
    """The (contour, segment) pairs whose curve passes within `tol` of `p`."""
    t = np.linspace(0, 1, 65)
    hits = []
    for ci, c in enumerate(segs):
        for si, s in enumerate(c):
            if np.any(p < s.min(axis=0) - tol - 1) or np.any(p > s.max(axis=0) + tol + 1):
                continue
            if len(s) == 2:
                ab = s[1] - s[0]
                L = float(ab @ ab)
                u = 0.0 if L == 0 else min(1.0, max(0.0, float((p - s[0]) @ ab) / L))
                d = float(np.hypot(*(p - s[0] - u * ab)))
            else:
                lo, hi = 0.0, 1.0
                for _ in range(3):
                    tt_ = np.linspace(lo, hi, 65)[:, None]
                    q = (1 - tt_) ** 3 * s[0] + 3 * (1 - tt_) ** 2 * tt_ * s[1] + 3 * (1 - tt_) * tt_**2 * s[2] + tt_**3 * s[3]
                    k = int(np.hypot(*(q - p).T).argmin())
                    step = (hi - lo) / 64
                    lo, hi = max(0.0, float(tt_[k, 0]) - step), min(1.0, float(tt_[k, 0]) + step)
                d = float(np.hypot(*(q[k] - p)))
            if d <= tol:
                hits.append((ci, si))
    return tuple(hits)


def _union_signature(glyph, orig_segs) -> list[tuple]:
    """Per contour of a union's result: the sequence of (segment kind,
    original segments its end point lies on)."""
    sig = []
    for c in _cubic_segments(glyph):
        sig.append(tuple((len(s), _point_on(s[-1], orig_segs, LABEL_TOL)) for s in c))
    return sig


def union_masters(fonts, name: str):
    """skia-pathops' union of the glyph in every master, in place, and
    whether the results have one structure: (ok, reason, fonts). The
    contours are put in the order of their signatures and each started at
    its first labelled point in a fixed rule, so that the structure is
    compared without pathops' own contour order and start points; the
    reason says whether pathops' raw output already agreed."""
    import pathops

    sigs, raws, outs = [], [], []
    for m, f in enumerate(fonts):
        g = f[name]
        orig = _cubic_segments(g)
        path = pathops.Path()
        g.draw(path.getPen())
        try:
            path.simplify(fix_winding=True, keep_starting_points=True, clockwise=False)
        except pathops.PathOpsError:
            return False, f"pathops fails at master {m}", fonts
        import ufoLib2

        tmp = ufoLib2.Font()
        out = tmp.newGlyph(name)
        path.draw(out.getPen())
        _draw_segments(out, _cubic_segments(out))
        out.width = g.width
        sig = _union_signature(out, orig)
        raws.append(sig)
        outs.append((out, sig))
    raw_ok = all(s == raws[0] for s in raws)
    # the weaker structure alone: contour count and each contour's segment kinds
    kinds = {tuple(tuple(k for k, _ in c) for c in sig) for sig in raws}
    # canonical: contours sorted by their signature (rotated to its least label)
    canon = []
    for out, sig in outs:
        order = sorted(range(len(sig)), key=lambda k: min(sig[k]) if sig[k] else ())
        canon.append(([sig[k] for k in order], order))
    canon_ok = all(len(c[0]) == len(canon[0][0]) for c in canon) and all(
        sorted(c[0]) == sorted(canon[0][0]) for c in canon
    )
    if not raw_ok:
        n_contours = sorted({len(s) for s in raws})
        return False, f"masters disagree (contours {n_contours}; {len(kinds)} point structures; same up to order/start: {canon_ok})", fonts
    for f, (out, _) in zip(fonts, outs):
        g = f[name]
        g.clearContours()
        out.draw(g.getPen())
    return True, "pathops' output agrees in every master", fonts


def union_job(src_dir: str, name: str) -> dict:
    """Whole-font count: whether the glyph's union agrees in every master,
    and the default's cubic points before and after."""
    import pathops
    import ufoLib2

    src = Source(Path(src_dir))
    fonts = src.glyph_fonts(name)
    before = sum(len(c) for c in fonts[0][name].contours)
    nc_before = len(fonts[0][name].contours)
    if not before:
        return {"empty": True}
    ok, why, fonts = union_masters(fonts, name)
    after = sum(len(c) for c in fonts[0][name].contours) if ok else None
    if not ok:
        f = ufoLib2.Font()
        g = f.newGlyph(name)
        path = pathops.Path()
        src.glyph_fonts(name)[0][name].draw(path.getPen())
        try:
            path.simplify(fix_winding=True, keep_starting_points=True, clockwise=False)
            path.draw(g.getPen())
            _draw_segments(g, _cubic_segments(g))
            after_default = sum(len(c) for c in g.contours)
        except pathops.PathOpsError:
            after_default = before
    else:
        after_default = after
    return {
        "ok": ok,
        "why": why,
        "cubic_before": before,
        "cubic_after_default": after_default,
        "contours_before": nc_before,
        "contours_after": len(fonts[0][name].contours) if ok else None,
    }


def stage_union(src: Source, workers: int) -> None:
    tt = _load(src.ttf)
    names = [n for n in tt.getGlyphOrder() if tt["glyf"][n].numberOfContours > 0 and n != ".notdef"]
    whole = dict(zip(names, _pool([(union_job, (str(src.dir), n), {}) for n in names], workers)))
    q = [n for n in SAMPLE if whole[n].get("ok")]
    results = dict(zip(q, _pool([(quantize_job, (str(src.dir), n, 0.25, "union"), {}) for n in q], workers)))
    pickle.dump(results, open(WORK / "union-results.pkl", "wb"))
    out = {"whole": whole, "sample_qualifies": q}
    if q:
        path = _splice_results(src.ttf, results, src, WORK / "union.ttf")
        out["variant"] = _variant_report(src.ttf, path, q, workers)
        out["variant"]["left"] = {n: results[n]["left"] for n in q}
        out["budget"] = {n: results[n]["budget"] for n in q}
    _write("union", out)


# --- idea 6: refitting runs of cubics ---------------------------------------------------


def _bez(s, u):
    u = u[:, None]
    return (1 - u) ** 3 * s[0] + 3 * (1 - u) ** 2 * u * s[1] + 3 * (1 - u) * u**2 * s[2] + u**3 * s[3]


def _unit(v):
    n = float(np.hypot(*v))
    return v / n if n > 1e-9 else None


def fit_run(run: list[np.ndarray]) -> tuple[np.ndarray, float] | None:
    """One cubic for a run of cubics: its ends and end tangents kept, the
    two handle lengths by least squares (Schneider's, with Newton
    reparametrization), and the distance between the two (sampled both
    ways), or None where an end has no tangent."""
    p0, p3 = run[0][0], run[-1][3]
    t0 = _unit(run[0][1] - p0)
    if t0 is None:
        t0 = _unit(run[0][2] - p0)
    t1 = _unit(run[-1][2] - p3)
    if t1 is None:
        t1 = _unit(run[-1][1] - p3)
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
    from scipy.spatial import cKDTree

    dense = _bez(s, np.linspace(0, 1, 2049))
    d_a = cKDTree(dense).query(q)[0].max()
    qd = np.vstack([_bez(seg, np.linspace(0, 1, 513)) for seg in run])
    d_b = cKDTree(qd).query(_bez(s, np.linspace(0, 1, 257)))[0].max()
    return s, float(max(d_a, d_b))


def refit_masters(fonts, name: str, tol: float):
    """Merge runs of consecutive cubics into one cubic wherever fit_run
    holds within `tol` in every master (greedy, from each contour's start);
    the masters stay compatible. In place; returns (fonts, knots merged)."""
    segs = [_cubic_segments(f[name]) for f in fonts]
    merged = 0
    new = [[] for _ in fonts]
    for ci in range(len(segs[0])):
        n = len(segs[0][ci])
        out = [[] for _ in fonts]
        i = 0
        while i < n:
            if len(segs[0][ci][i]) != 4:
                for m in range(len(fonts)):
                    out[m].append(segs[m][ci][i])
                i += 1
                continue
            j, best = i, None
            while j + 1 < n and len(segs[0][ci][j + 1]) == 4:
                fits = [fit_run(segs[m][ci][i : j + 2]) for m in range(len(fonts))]
                if any(f is None or f[1] > tol for f in fits):
                    break
                best, j = [f[0] for f in fits], j + 1
            if best is None:
                for m in range(len(fonts)):
                    out[m].append(segs[m][ci][i])
                i += 1
            else:
                for m in range(len(fonts)):
                    out[m].append(best[m])
                merged += j - i
                i = j + 1
        for m in range(len(fonts)):
            new[m].append(out[m])
    for f, contours in zip(fonts, new):
        _draw_segments(f[name], contours)
    return fonts, merged


def stage_refit(src: Source, workers: int) -> None:
    jobs, keys = [], []
    for tol in REFIT_ERRORS:
        for name in REFIT:
            jobs.append((quantize_job, (str(src.dir), name, 0.25, ("refit", tol)), {}))
            keys.append((tol, name))
    results = dict(zip(keys, _pool(jobs, workers)))
    pickle.dump(results, open(WORK / "refit-results.pkl", "wb"))
    out = {"variants": {}}
    for tol in REFIT_ERRORS:
        rs = {n: results[(tol, n)] for n in REFIT}
        path = _splice_results(src.ttf, rs, src, WORK / f"refit-{tol:g}.ttf")
        v = _variant_report(src.ttf, path, REFIT, workers)
        v["merged_knots"] = {n: rs[n]["merged_knots"] for n in REFIT}
        v["cubic_points"] = {n: rs[n]["cubic_points"] for n in REFIT}
        v["left"] = {n: rs[n]["left"] for n in REFIT}
        v["budget"] = {n: rs[n]["budget"] for n in REFIT}
        out["variants"][str(tol)] = v
    _write("refit", out)


# --- proxies: whole-font rebuilds without the repair ---------------------------------

# name -> (cu2qu tolerance, refit tolerance or None)
PROXIES = {
    "p0.25": (0.25, None),
    "p0.5": (0.5, None),
    "p1": (1.0, None),
    "p2": (2.0, None),
    "r0.25": (0.25, 0.25),
    "r0.5": (0.25, 0.5),
    "r0.25+p0.5": (0.5, 0.25),
    "r0.25+p1": (1.0, 0.25),
    "r0.25+p2": (2.0, 0.25),
}


def proxy_job(src_dir: str, name: str, err: float, refit: float | None) -> dict:
    """The glyph from the UFOs: refit (if given), cu2qu within `err` over all
    masters, then onto quantize_across's lattice (whole deltas; plain
    otRound, no repair)."""
    from fontTools.cu2qu.ufo import fonts_to_quadratic

    from tools.build.quantize import _contours, quantize_across

    src = Source(Path(src_dir))
    fonts = src.glyph_fonts(name)
    merged = 0
    if refit is not None:
        fonts, merged = refit_masters(fonts, name, refit)
    fonts_to_quadratic(fonts, max_err=err, reverse_direction=True, remember_curve_type=False)
    floats, on = zip(*(_contours(f[name]) for f in fonts))
    out, _ = quantize_across([[] for _ in fonts], list(floats), on[0], src.model, 2000, None)
    ends = list(np.cumsum([len(c) for c in on[0]]) - 1)
    return {
        "coords": [[p for c in m for p in c] for m in out],
        "on": [f for c in on[0] for f in c],
        "ends": [int(e) for e in ends],
        "merged_knots": merged,
    }


def stage_proxy(src: Source, workers: int) -> None:
    tt = _load(src.ttf)
    names = [n for n in tt.getGlyphOrder() if tt["glyf"][n].numberOfContours > 0 and n != ".notdef"]
    jobs, keys = [], []
    for v, (err, refit) in PROXIES.items():
        for n in names:
            jobs.append((proxy_job, (str(src.dir), n, err, refit), {}))
            keys.append((v, n))
    from tools.space.pool import run_parallel

    t = time.time()
    done = run_parallel(jobs, workers, quiet=True)
    results = {k: r.value for k, r in zip(keys, done) if r.ok}
    errors = {f"{v} {n}": r.error for (v, n), r in zip(keys, done) if not r.ok}
    print(f"proxies: {len(jobs)} glyph builds in {time.time() - t:.0f} s, {len(errors)} failed", flush=True)
    out = {"variants": {}, "errors": errors}
    for v in PROXIES:
        rs = {n: results[(v, n)] for n in names if (v, n) in results}
        path = _splice_results(src.ttf, rs, src, WORK / f"proxy-{v}.ttf")
        f = _load(path)
        m = anchors(path, workers)
        out["variants"][v] = {
            "sizes": font_bytes(f),
            "points": sum(sum(counts(f, n)) for n in names),
            "glyphs": {n: {"on": counts(f, n)[0], "off": counts(f, n)[1]} for n in names},
            "anchors": anchor_summary(m, names),
            "merged_knots": sum(r["merged_knots"] for r in rs.values()),
        }
        print(v, out["variants"][v]["sizes"], out["variants"][v]["points"], flush=True)
    # adaptive: per glyph the loosest tolerance whose proxy passes where the
    # proxy at 0.25 passes (a glyph whose proxy fails at 0.25 keeps the build's)
    base_ok = {n: not out["variants"]["p0.25"]["anchors"][n]["failures"] for n in names}
    for label, family in (("adaptive", ("p0.5", "p1", "p2")), ("adaptive+refit", ("r0.25", "r0.25+p0.5", "r0.25+p1", "r0.25+p2"))):
        pick = {}
        for n in names:
            ok = [v for v in family if not out["variants"][v]["anchors"][n]["failures"]]
            pick[n] = ok[-1] if ok and base_ok[n] else None
        tt2 = _load(src.ttf)
        for n, v in pick.items():
            if v is not None and (v, n) in results:
                r = results[(v, n)]
                splice(tt2, n, np.array(r["coords"], dtype=float), r["on"], r["ends"], src)
        path = _save(tt2, WORK / f"proxy-{label}.ttf")
        f = _load(path)
        out["variants"][label] = {
            "sizes": font_bytes(f),
            "points": sum(sum(counts(f, n)) for n in names),
            "pick": pick,
        }
        print(label, out["variants"][label]["sizes"], out["variants"][label]["points"], flush=True)
    out["base_ok"] = base_ok
    _write("proxy", out)


# --- idea 7: shared components ----------------------------------------------------------


def _match(a: np.ndarray, fa: tuple, b: np.ndarray, fb: tuple, tol: float) -> bool:
    """Whether contour b is contour a up to a translation per row, from some
    start point: a and b (R, n, 2), their on-curve flags."""
    n = a.shape[1]
    ra = a - a[:, :1]
    fa_ = np.array(fa)
    fb_ = np.array(fb)
    for r in range(n):
        if not np.array_equal(np.roll(fb_, -r), fa_):
            continue
        rb = np.roll(b[0], -r, axis=0)
        if np.abs((rb - rb[:1]) - ra[0]).max() > tol:
            continue
        rbs = np.roll(b, -r, axis=1)
        if np.abs((rbs - rbs[:, :1]) - ra).max() <= tol:
            return True
    return False


def _groups(contours, tol, transforms):
    """Classes of contours that are one shape in every row up to a
    translation (that may differ by row): contour B is in A's class under a
    transform T (a 2x2 matrix applied to every row; a mirror also reverses
    the point order, so that the winding is kept) when T(A) less B is the
    same vector at every point of each row, within `tol`, from some start
    point. contours: (glyph, contour index, rows (R, n, 2), on-curve flags).
    Returns transform name -> classes (lists of (glyph, contour), 2 or
    more), and "pairs" -> every matching pair (for _merge_classes)."""
    index: dict = {}
    for i, (g, ci, rows, flags) in enumerate(contours):
        index.setdefault((rows.shape, sum(flags)), []).append(i)
    out, every = {}, []
    for tname, M, mirror in transforms:
        pairs = []
        for i, (g, ci, rows, flags) in enumerate(contours):
            r, f = rows @ np.array(M, dtype=float).T, flags
            if mirror:
                r, f = r[:, ::-1], tuple(reversed(flags))
            size = np.ptp(r[0], axis=0)
            for j in index.get((rows.shape, sum(flags)), []):
                if j == i or (tname == "translation" and j < i):
                    continue
                other = contours[j][2]
                if np.abs(np.ptp(other[0], axis=0) - size).max() > tol + 1e-9:
                    continue
                if _match(r, f, other, contours[j][3], tol):
                    pairs.append((i, j))
        every += pairs
        out[tname] = _classes(pairs, contours)
    out["any"] = _classes(every, contours)
    return out


def _classes(pairs, contours) -> list[list]:
    """Union-find over index pairs: the classes, as (glyph, contour) lists."""
    parent: dict = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in pairs:
        parent[root(i)] = root(j)
    groups: dict = {}
    for x in list(parent):
        groups.setdefault(root(x), []).append(x)
    return [[contours[k][:2] for k in sorted(g)] for g in groups.values() if len(g) > 1]


TRANSFORMS = (
    ("translation", ((1, 0), (0, 1)), False),
    ("half-turn", ((-1, 0), (0, -1)), False),
    ("mirror x", ((-1, 0), (0, 1)), True),
    ("mirror y", ((1, 0), (0, -1)), True),
)


def stage_components(src: Source, workers: int) -> None:
    import ufoLib2

    tt = _load(src.ttf)
    names = [n for n in tt.getGlyphOrder() if tt["glyf"][n].numberOfContours > 0 and n != ".notdef"]
    base = _read("baseline")
    # (a) the font: exact, in delta space (default and every tuple)
    font_contours, npts = [], {}
    for name in names:
        d0, d = glyph_deltas(tt, name, src.supports)
        A = np.concatenate([d0[None], d[1:]]).astype(float)
        on, ends = _flags_ends(tt, name)
        for ci, idx in enumerate(_contour_ranges(ends)):
            font_contours.append((name, ci, A[:, idx], tuple(on[i] for i in idx)))
            npts[(name, ci)] = len(idx)
    found_font = _groups(font_contours, 0.0, TRANSFORMS)
    # (b) the engine's floats, every master's coordinates (cubic, before cu2qu)
    ufos = [ufoLib2.Font.open(p, lazy=True) for p in src.ufos]
    eng_contours, eng_pts = [], {}
    for name in names:
        gs = [u[name] for u in ufos]
        for ci in range(len(gs[0].contours)):
            rows = np.array([[(p.x, p.y) for p in g.contours[ci].points] for g in gs], dtype=float)
            flags = tuple(p.type is not None for p in gs[0].contours[ci].points)
            eng_contours.append((name, ci, rows, flags))
            eng_pts[(name, ci)] = rows.shape[1]
    found_eng = _groups(eng_contours, COMPONENT_TOL, TRANSFORMS)
    total_pts = sum(npts.values())
    tuples = base["tuples"]
    per_point = base["sizes"]["gvar"] / (total_pts * tuples)  # gvar bytes per point and tuple

    def summary(found, pts, quad_pts=None):
        res = {}
        for tname, classes in found.items():
            covered = sum(len(c) for c in classes)
            saved = sum((len(c) - 1) * pts[c[0]] for c in classes)
            glyphs = sorted({g for c in classes for g, _ in c})
            res[tname] = {
                "classes": len(classes),
                "contours": covered,
                "points_saved": saved,
                "glyphs": len(glyphs),
                "largest": sorted((len(c) for c in classes), reverse=True)[:8],
                "examples": [c[:6] for c in sorted(classes, key=len, reverse=True)[:5]],
            }
        return res

    # the engine's classes measured in the font's points (each contour's TT count)
    out = {
        "font_exact": summary(found_font, npts),
        "engine_floats": summary(found_eng, npts),
        "contours": len(font_contours),
        "points": total_pts,
        "gvar_bytes_per_point_tuple": per_point,
    }
    # estimate: a glyph with a shared contour becomes composite: each contour
    # moved to a component costs one gvar point (its offset) per tuple and a
    # glyf record; a glyph's left-over contours go to a helper glyph (its own
    # gvar header and tuple headers, glyf header, loca, hmtx)
    for label, found in (("font_exact", found_font), ("engine_floats", found_eng)):
        for tname in ("translation", "any"):
            classes = found[tname]
            shared = {m for c in classes for m in c}
            comp_glyphs = sorted({g for g, _ in shared})
            n_components = sum(
                1 for g in comp_glyphs for ci in range(tt["glyf"][g].numberOfContours) if (g, ci) in shared
            )
            helpers = sum(
                1 for g in comp_glyphs if any((g, ci) not in shared for ci in range(tt["glyf"][g].numberOfContours))
            )
            saved_pts = out[label][tname]["points_saved"]
            new_comp = n_components + helpers
            gvar_saved = saved_pts * tuples * per_point - new_comp * tuples * per_point - helpers * (tuples * 4 + 4)
            glyf_saved = saved_pts * (base["sizes"]["glyf"] / total_pts) - new_comp * 8 - helpers * 16
            out[label][tname]["estimate"] = {
                "composite_glyphs": len(comp_glyphs),
                "component_records": new_comp,
                "helper_glyphs": helpers,
                "gvar_bytes_saved": gvar_saved,
                "glyf_bytes_saved": glyf_saved,
                "share_of_gvar": gvar_saved / base["sizes"]["gvar"],
            }
    # what brotli already makes of the copies: the font with every class's
    # copies but the first taken out (their points and deltas), in WOFF2. The
    # components that would replace them cost more again (their offsets, one
    # gvar point per tuple, and the helper glyphs); this is the most they save
    for label, found in (("font_exact", found_font), ("engine_floats", found_eng)):
        drop: dict[str, set] = {}
        for c in found["any"]:
            for g, ci in c[1:]:
                drop.setdefault(g, set()).add(ci)
        f = _load(src.ttf)
        for g, cis in drop.items():
            delete_contours(f, g, cis)
        out[label]["any"]["copies_removed"] = font_bytes(f)
    _write("components", out)


def delete_contours(tt, name: str, cis: set) -> None:
    """Take contours (by index) out of a glyph and its tuples, in place."""
    g = tt["glyf"][name]
    n = len(g.coordinates)
    on, ends = _flags_ends(tt, name)
    keep, new_ends = [], []
    for ci, idx in enumerate(_contour_ranges(ends)):
        if ci in cis:
            continue
        keep += idx
        new_ends.append(len(keep) - 1)
    g.coordinates = type(g.coordinates)([g.coordinates[i] for i in keep])
    flags = array("B", [1 if on[i] else 0 for i in keep])
    if len(flags):
        flags[0] |= OVERLAP_SIMPLE
    g.flags = flags
    g.endPtsOfContours = new_ends
    g.numberOfContours = len(new_ends)
    g.recalcBounds(tt["glyf"])
    for tv in tt["gvar"].variations.get(name, []):
        tv.coordinates = [tv.coordinates[i] for i in keep] + list(tv.coordinates[n:])


# --- idea 8: CFF2 -----------------------------------------------------------------------


class CubicOutline:
    """An instance glyph drawn from CFF2, duck-typing InstanceOutline for
    anchor_check: closed polylines, 64 chords per cubic."""

    def __init__(self, name, advance, contours):
        self.name, self.code, self.advance, self.contours, self.unresolved = name, -1, advance, contours, []

    def polygons(self, steps: int = 64):
        t = np.linspace(0, 1, steps, endpoint=False)[:, None]
        out = []
        for c in self.contours:
            pts = []
            for s in c:
                if len(s) == 2:
                    pts.append(s[:1])
                else:
                    pts.append((1 - t) ** 3 * s[0] + 3 * (1 - t) ** 2 * t * s[1] + 3 * (1 - t) * t**2 * s[2] + t**3 * s[3])
            pts.append(c[-1][-1:])
            out.append(np.vstack(pts))
        return out


def cff2_instance(otf: str, loc) -> dict:
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.varLib.instancer import instantiateVariableFont

    from tools.space.measure import _substitutions, fvar_location

    at = fvar_location(loc)
    f = instantiateVariableFont(_load(otf), {t: getattr(at, t) for t in TAGS}, updateFontNames=False)
    gs = f.getGlyphSet()
    subs = _substitutions(f)
    drawn = {}
    for name in f.getGlyphOrder():
        pen = DecomposingRecordingPen(gs)
        gs[name].draw(pen)
        cs, cur, start = [], None, None
        for op, args in pen.value:
            if op == "moveTo":
                cs.append([])
                cur = start = np.array(args[0], dtype=float)
            elif op == "lineTo":
                p = np.array(args[0], dtype=float)
                cs[-1].append(np.array([cur, p]))
                cur = p
            elif op == "curveTo":
                pts = [np.array(a, dtype=float) for a in args]
                cs[-1].append(np.array([cur, *pts]))
                cur = pts[-1]
            elif op in ("closePath", "endPath"):
                if cur is not None and not np.allclose(cur, start):
                    cs[-1].append(np.array([cur, start]))
        drawn[name] = [c for c in cs if c]
    hmtx = f["hmtx"]
    return {n: CubicOutline(n, hmtx[subs.get(n, n)][0], drawn[subs.get(n, n)]) for n in f.getGlyphOrder()}


def cff2_anchor_job(otf: str, anchor: str) -> dict:
    """Every glyph of the CFF2 font at an anchor, through measure's own
    anchor check (the references from its cache when there)."""
    from tools.build.glyphs import glyph_identity
    from tools.space.axes import ANCHORS
    from tools.space.generate import chars_at, reference_at
    from tools.space.measure import PointCache, _anchor_job, point_key

    loc = ANCHORS[anchor]
    glyphs = cff2_instance(otf, loc)
    chars = chars_at(loc)
    gf, widths = reference_at(loc)
    refs = PointCache(point_key(loc, anchor)).refs()
    out = {"distances": {}, "failures": []}
    for code in sorted(chars):
        ch = chars[code]
        name = glyph_identity(ch.name)[0]
        if name not in glyphs:
            continue
        d, f, _ = _anchor_job(ch, glyphs[name], gf.chars.get(code), widths.get(code), refs.get(name))
        out["distances"][name] = d
        out["failures"] += f
    return out


def build_cff2(src: Source, out: Path, optimize: str) -> Path:
    import ufo2ft
    import ufoLib2
    from fontTools.designspaceLib import DesignSpaceDocument
    from ufo2ft.constants import CFFOptimization

    from tools.build.variable import head_created

    doc = DesignSpaceDocument.fromfile(src.designspace)
    for s in doc.sources:
        s.font = ufoLib2.Font.open(s.path)
        s.font.info.openTypeHeadCreated = head_created()
    opt = {"specialize": CFFOptimization.SPECIALIZE, "subroutinize": CFFOptimization.SUBROUTINIZE}[optimize]
    vf = ufo2ft.compileVariableCFF2(doc, optimizeCFF=opt)
    vf.recalcTimestamp = False
    vf["head"].modified = vf["head"].created
    out.parent.mkdir(parents=True, exist_ok=True)
    vf.save(out)
    return out


def _cff2_build_job(src_dir: str, out: str, optimize: str) -> dict:
    src = Source(Path(src_dir))
    t = time.perf_counter()
    path = build_cff2(src, Path(out), optimize)
    sec = time.perf_counter() - t
    f = _load(path)
    sizes = {"otf": path.stat().st_size, "CFF2": len(f.getTableData("CFF2"))}
    f.recalcTimestamp = False
    f.flavor = "woff2"
    b = io.BytesIO()
    f.save(b)
    sizes["woff2"] = len(b.getvalue())
    return {"sizes": sizes, "seconds": sec}


def stage_cff2(src: Source, workers: int) -> None:
    from tools.space.axes import ANCHORS

    jobs = [(_cff2_build_job, (str(src.dir), str(WORK / f"cff2-{o}.otf"), o), {}) for o in ("specialize", "subroutinize")]
    built = dict(zip(("specialize", "subroutinize"), _pool(jobs, 2)))
    import ufoLib2

    u = ufoLib2.Font.open(src.ufos[0], lazy=True)
    cubic = {}
    for g in u:
        on = sum(1 for c in g.contours for p in c.points if p.type is not None)
        cubic[g.name] = (on, sum(len(c) for c in g.contours) - on)
    otf = WORK / "cff2-subroutinize.otf"
    res = dict(zip(ANCHORS, _pool([(cff2_anchor_job, (str(otf), a), {}) for a in ANCHORS], workers)))
    _write(
        "cff2",
        {
            "built": built,
            "cubic_points": cubic,
            "anchors_summary": anchor_summary(res, list(cubic)),
            "all_failures": [f"{a}: {f}" for a, r in res.items() for f in r["failures"]],
            "worst": max(max(r["distances"].values()) for r in res.values()),
        },
    )


# --- idea 10: the combination ---------------------------------------------------------


def stage_combo(src: Source, workers: int) -> None:
    """The best lossless variant (whole font), then for each sample glyph:
    the union where it qualifies (re-quantized), else idea 5's own run at
    the largest cu2qu tolerance that passed the anchors (0.25: the build's
    glyph), then ideas 1 and 2 again over the spliced glyphs."""
    cu = _read("cu2qu")
    # the sizes again, as font_bytes now makes them (no timestamp in the save)
    for e in CU2QU_ERRORS:
        cu["variants"][str(e)]["sizes"] = font_bytes(_load(WORK / f"cu2qu-{e:g}.ttf"))
    _write("cu2qu", cu)
    un = _read("union")
    runs = pickle.load(open(WORK / "cu2qu-results.pkl", "rb"))
    best = {}
    for name in SAMPLE:
        ok = [e for e in CU2QU_ERRORS if not cu["variants"][str(e)]["anchors"][name]["failures"]]
        best[name] = max(ok) if ok else 0.25
    q = set(un["sample_qualifies"])
    results = {}
    if q:
        jobs = [(quantize_job, (str(src.dir), n, best[n], "union"), {}) for n in sorted(q)]
        results = dict(zip(sorted(q), _pool(jobs, workers)))
    for name in SAMPLE:
        if name not in q and best[name] > 0.25:
            results[name] = runs[(best[name], name)]
    best_ll = _read("lossless")["best"]
    path = _splice_results(WORK / f"lossless-{best_ll}.ttf", results, src, WORK / "combo-step.ttf")
    tt = _load(path)
    for name in results:
        d0, d = glyph_deltas(tt, name, src.supports)
        A = np.concatenate([d0[None], d[1:]])
        on, ends = _flags_ends(tt, name)
        apply_drops(tt, name, lossless_drops(A, on, ends, {"1", "2"}), src)
    if "3" in best_ll:
        iup_exact(tt, list(results))
    path = _save(tt, WORK / "combo.ttf")
    v = _variant_report(src.ttf, path, SAMPLE, workers)
    v["tolerance"] = best
    v["lossless"] = best_ll
    v["union"] = sorted(q)
    # the whole font: the adaptive refit proxy (each glyph refit and at the
    # loosest cu2qu tolerance that passes), then ideas 1 and 2 over every glyph
    whole = {}
    for label in ("adaptive", "adaptive+refit"):
        src_font = WORK / f"proxy-{label}.ttf"
        if not src_font.exists():
            continue
        tt = _load(src_font)
        names = [n for n in tt.getGlyphOrder() if tt["glyf"][n].numberOfContours > 0]
        dropped = 0
        for name in names:
            d0, d = glyph_deltas(tt, name, src.supports)
            A = np.concatenate([d0[None], d[1:]])
            on, ends = _flags_ends(tt, name)
            drop = lossless_drops(A, on, ends, {"1", "2"})
            dropped += len(drop)
            apply_drops(tt, name, drop, src)
        path = _save(tt, WORK / f"combo-whole-{label}.ttf")
        f = _load(path)
        m = anchors(path, workers)
        whole[label] = {
            "sizes": font_bytes(f),
            "points": sum(sum(counts(f, n)) for n in names),
            "dropped": dropped,
            "glyphs_failing": sorted({x.split(":")[0] for r in m.values() for x in r["failures"]}),
        }
        print(label, whole[label], flush=True)
    v["whole"] = whole
    _write("combo", v)


# --- report -----------------------------------------------------------------------------


def _pct(a, b) -> str:
    return f"{100 * (a - b) / b:+.1f}%" if b else "n/a"


def stage_report(src: Source, workers: int) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    base = _read("baseline")
    lines = [
        "# Point reduction: measurements",
        "",
        f"Generated by `{COMMAND}` from the 73-master placement's UFOs and TTF (tools/check/point_reduction.py). "
        "Every variant is built beside the baseline from the same UFOs with the build's own functions; "
        "no product module is changed. Anchors: `measure_points` at the 21 anchors (every `check_glyph` "
        "check and the advances); `worst tight` is the largest tight distance over the 21.",
        "",
    ]
    bs, bg = base["sizes"], base["glyphs"]
    total_pts = sum(g["on"] + g["off"] for g in bg.values())
    lines += [
        "## Baseline",
        "",
        f"{len(bg)} glyphs, {total_pts} points ({sum(g['on'] for g in bg.values())} on-curve, "
        f"{sum(g['off'] for g in bg.values())} off-curve), {base['tuples']} gvar tuples.",
        "",
        "| | bytes |",
        "|---|---:|",
        *(f"| {k} | {v} |" for k, v in bs.items()),
        "",
        "| glyph | on | off | glyf B | gvar B | WOFF2 share B | share of WOFF2 | worst tight |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    bsum = anchor_summary(base["anchors"], SAMPLE)
    for n in SAMPLE:
        g = bg[n]
        lines.append(
            f"| {n} | {g['on']} | {g['off']} | {g['glyf']} | {g['gvar']} | {g['woff2_share']} | "
            f"{100 * g['woff2_share'] / bs['woff2']:.2f}% | {bsum[n]['worst_tight']:.2f} |"
        )
    s_pts = sum(bg[n]["on"] + bg[n]["off"] for n in SAMPLE)
    s_share = sum(bg[n]["woff2_share"] for n in SAMPLE)
    lines += [
        f"| sample | {sum(bg[n]['on'] for n in SAMPLE)} | {sum(bg[n]['off'] for n in SAMPLE)} | "
        f"{sum(bg[n]['glyf'] for n in SAMPLE)} | {sum(bg[n]['gvar'] for n in SAMPLE)} | {s_share} | "
        f"{100 * s_share / bs['woff2']:.1f}% | |",
        "",
        f"The sample holds {100 * s_pts / total_pts:.1f}% of the points. Failures at the anchors (baseline): "
        f"{sum(len(r['failures']) for r in base['anchors'].values())}.",
        "",
        f"WOFF2 per point: {bs['woff2'] / total_pts:.1f} B (whole font); gvar per point and tuple: "
        f"{bs['gvar'] / ((total_pts + 4 * len(bg)) * base['tuples']):.2f} B uncompressed.",
        "",
    ]
    # budget
    try:
        bu = _read("budget")
        tw = {n: max(r["distances"].get(n, 0.0) for r in base["anchors"].values()) for n in bg}
        ew = {n: max(b["E"].get(n, 0.0) for b in bu.values()) for n in bg}
        dt = [b["T"][n] - b["E"][n] for b in bu.values() for n in b["E"] if n in b["T"]]
        named = [n for n in bg if n in ew and ew[n] > 0]
        lines += [
            "## The tight budget: engine, cu2qu and rounding (whole font)",
            "",
            f"At the {len(bu)} anchors that are masters, every glyph: E is the engine's own cubic outline, T the built "
            "font (cu2qu within 0.25, rounded and repaired). Distances are on the check's half-unit pixel grid.",
            "",
            "| | worst | median | 90th percentile |",
            "|---|---:|---:|---:|",
            f"| E, worst over the anchors, per glyph | {max(ew[n] for n in named):.2f} | {np.median([ew[n] for n in named]):.2f} | {np.percentile([ew[n] for n in named], 90):.2f} |",
            f"| T at all 21 anchors, per glyph | {max(tw[n] for n in named):.2f} | {np.median([tw[n] for n in named]):.2f} | {np.percentile([tw[n] for n in named], 90):.2f} |",
            f"| T - E, per (glyph, master anchor) | {max(dt):+.2f} | {np.median(dt):+.2f} | {np.percentile(dt, 90):+.2f} |",
            "",
            "Headroom per glyph, 2 - (worst T over the 21 anchors): the room a looser cu2qu could take, "
            "less what cu2qu at 0.25 already uses (at most 0.25):",
            "",
            "| headroom | glyphs |",
            "|---|---:|",
        ]
        for lo, hi in ((0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.01)):
            k = sum(lo <= 2 - tw[n] < hi for n in named)
            lines.append(f"| {lo:g} to {min(hi, 2):g} | {k} |")
        lines.append("")
        worst_e = sorted(named, key=lambda n: -ew[n])[:8]
        lines += ["Glyphs whose engine outline is nearest the tolerance (worst E; worst T): " + ", ".join(f"{n} ({ew[n]:.2f}; {tw[n]:.2f})" for n in worst_e) + ".", ""]
    except FileNotFoundError:
        pass
    # lossless
    try:
        ll = _read("lossless")
        lines += [
            "## Ideas 1-3: lossless (whole font)",
            "",
            "| variant | points dropped | IUP deltas left out | gvar B | WOFF2 B | WOFF2 change | worst master distance |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
        for label, v in ll["variants"].items():
            dropped = ", ".join(f"{k} {c}" for k, c in v["dropped"].items()) or "0"
            lines.append(
                f"| {label} | {dropped} | {v['iup_inferred']} of {v['iup_total']} | {v['sizes']['gvar']} | "
                f"{v['sizes']['woff2']} | {_pct(v['sizes']['woff2'], bs['woff2'])} | {v['master_worst']:.2g} |"
            )
        fails = sum(len(r["failures"]) for r in ll["anchors"].values())
        lines += ["", f"Anchors with 1+2+3: {fails} failures (baseline {sum(len(r['failures']) for r in base['anchors'].values())}).", ""]
    except FileNotFoundError:
        pass
    # cu2qu
    try:
        cu = _read("cu2qu")
        lines += [
            "## Idea 5: cu2qu tolerance (sample, spliced into the baseline)",
            "",
            f"The 0.25 re-run gives the TTF's own coordinates back to within {cu['reproduces_build']:.2g} units.",
            "",
            "| tolerance | sample points | change | sample gvar B | font WOFF2 B | WOFF2 change | sample glyphs failing at an anchor |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        s_gvar = sum(bg[n]["gvar"] for n in SAMPLE)
        lines.append(f"| 0.25 (build) | {s_pts} | | {s_gvar} | {bs['woff2']} | | none |")
        for e, v in cu["variants"].items():
            pts = sum(g["on"] + g["off"] for g in v["glyphs"].values())
            gv = sum(g["gvar"] for g in v["glyphs"].values())
            failing = [f"{n} ({v['anchors'][n]['worst_tight']:.2f})" for n in SAMPLE if v["anchors"][n]["failures"]]
            lines.append(
                f"| {e} | {pts} | {_pct(pts, s_pts)} | {gv} | {v['sizes']['woff2']} | "
                f"{_pct(v['sizes']['woff2'], bs['woff2'])} | {', '.join(failing) or 'none'} |"
            )
        lines += ["", "Per glyph: points (worst tight at the anchors) by tolerance:", ""]
        lines += ["| glyph | 0.25 | " + " | ".join(cu["variants"]) + " |", "|---|---:|" + "---:|" * len(cu["variants"])]
        for n in SAMPLE:
            row = [f"{bg[n]['on'] + bg[n]['off']} ({bsum[n]['worst_tight']:.2f})"]
            for e, v in cu["variants"].items():
                g = v["glyphs"][n]
                mark = "" if not v["anchors"][n]["failures"] else " FAIL"
                row.append(f"{g['on'] + g['off']} ({v['anchors'][n]['worst_tight']:.2f}{mark})")
            lines.append(f"| {n} | " + " | ".join(row) + " |")
        # budget
        lines += [
            "",
            "### The tight budget at the anchors that are masters",
            "",
            "E: the engine's cubic outline; Q: cu2qu's floats; T: rounded (quantize_across). "
            "Worst over the sample glyphs (0.25: H and o only, the re-run that reproduces the build) and the 21 anchors, all of them masters.",
            "",
            "| tolerance | worst E | worst Q | worst T | worst Q - E | worst T - Q |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for e, by in sorted(cu["budget"].items(), key=lambda kv: float(kv[0])):
            E = max(b["E"] for g in by.values() for b in g.values())
            Q = max(b["Q"] for g in by.values() for b in g.values())
            T = max(b["T"] for g in by.values() for b in g.values())
            dq = max(b["Q"] - b["E"] for g in by.values() for b in g.values())
            dt = max(b["T"] - b["Q"] for g in by.values() for b in g.values())
            lines.append(f"| {e} | {E:.2f} | {Q:.2f} | {T:.2f} | {dq:+.2f} | {dt:+.2f} |")
        lines.append("")
    except FileNotFoundError:
        pass
    # union
    try:
        un = _read("union")
        w = {n: r for n, r in un["whole"].items() if not r.get("empty")}
        ok = [n for n, r in w.items() if r["ok"]]
        cb = sum(r["cubic_before"] for r in w.values())
        ca = sum(r["cubic_after_default"] for r in w.values())
        cb_ok = sum(w[n]["cubic_before"] for n in ok)
        ca_ok = sum(w[n]["cubic_after_default"] for n in ok)
        lines += [
            "## Idea 4: overlap removal (skia-pathops union)",
            "",
            f"Whole font: {len(ok)} of {len(w)} glyphs have one structure in all 73 masters. Cubic points "
            f"in the default: {cb} before, {ca} after union of every glyph ({_pct(ca, cb)}); over the "
            f"qualifying glyphs {cb_ok} -> {ca_ok} ({_pct(ca_ok, cb_ok)}).",
            "",
            f"Sample: {len(un['sample_qualifies'])} of {len(SAMPLE)} qualify: {', '.join(un['sample_qualifies']) or 'none'}.",
            "",
            "| glyph | qualifies | contours | cubic points (default) | TT points before -> after | worst tight | why not |",
            "|---|---|---|---|---|---:|---|",
        ]
        for n in SAMPLE:
            r = w[n]
            if r["ok"] and "variant" in un:
                g = un["variant"]["glyphs"][n]
                tt_ = f"{bg[n]['on'] + bg[n]['off']} -> {g['on'] + g['off']}"
                wt = f"{un['variant']['anchors'][n]['worst_tight']:.2f}" + (" FAIL" if un["variant"]["anchors"][n]["failures"] else "")
            else:
                tt_, wt = "", ""
            lines.append(
                f"| {n} | {'yes' if r['ok'] else 'no'} | {r['contours_before']} -> {r['contours_after'] or ''} | "
                f"{r['cubic_before']} -> {r['cubic_after_default']} | {tt_} | {wt} | {'' if r['ok'] else r['why']} |"
            )
        if "variant" in un:
            v = un["variant"]
            lines += ["", f"Font with the qualifying sample glyphs united: WOFF2 {v['sizes']['woff2']} B ({_pct(v['sizes']['woff2'], bs['woff2'])}).", ""]
    except FileNotFoundError:
        pass
    # refit
    try:
        rf = _read("refit")
        lines += [
            "## Idea 6: refitting runs of cubics (rough, 3 glyphs)",
            "",
            "| tolerance | glyph | knots merged | cubic points | TT points before -> after | worst tight |",
            "|---|---|---:|---|---|---:|",
        ]
        ub = {}
        for p in src.ufos[:1]:
            import ufoLib2

            u = ufoLib2.Font.open(p, lazy=True)
            ub = {n: sum(len(c) for c in u[n].contours) for n in REFIT}
        for tol, v in rf["variants"].items():
            for n in REFIT:
                g = v["glyphs"][n]
                fail = " FAIL" if v["anchors"][n]["failures"] else ""
                lines.append(
                    f"| {tol} | {n} | {v['merged_knots'][n]} | {ub[n]} -> {v['cubic_points'][n]} | "
                    f"{bg[n]['on'] + bg[n]['off']} -> {g['on'] + g['off']} | {v['anchors'][n]['worst_tight']:.2f}{fail} |"
                )
        lines.append("")
    except FileNotFoundError:
        pass
    # components
    try:
        co = _read("components")
        lines += [
            "## Idea 7: shared components",
            "",
            f"{co['contours']} contours, {co['points']} points. A class: contours of one shape in every master, up to "
            "a translation that may vary by master (after a half-turn or a mirror where named). "
            "`font exact`: equal in the font's own integers (default and every tuple's deltas), lossless as components; "
            f"`engine floats`: equal in the UFOs' floats within {COMPONENT_TOL:g} units (quantizing them once would make them so).",
            "",
            "| source | transform | classes | contours in them | glyphs | points saved | largest classes |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
        for src_label in ("font_exact", "engine_floats"):
            for tname, r in co[src_label].items():
                lines.append(
                    f"| {src_label.replace('_', ' ')} | {tname} | {r['classes']} | {r['contours']} | {r['glyphs']} | "
                    f"{r['points_saved']} | {r['largest']} |"
                )
        lines += ["", "Estimate (translation only, and any transform):", "", "| source | transform | composite glyphs | component records | helper glyphs | gvar B saved | share of gvar |", "|---|---|---:|---:|---:|---:|---:|"]
        for src_label in ("font_exact", "engine_floats"):
            for tname in ("translation", "any"):
                e = co[src_label][tname]["estimate"]
                lines.append(
                    f"| {src_label.replace('_', ' ')} | {tname} | {e['composite_glyphs']} | {e['component_records']} | "
                    f"{e['helper_glyphs']} | {e['gvar_bytes_saved']:.0f} | {100 * e['share_of_gvar']:.1f}% |"
                )
        lines += ["", "Largest classes (engine floats, any transform):", ""]
        for c in co["engine_floats"]["any"]["examples"]:
            lines.append(f"- {', '.join(f'{g}#{i}' for g, i in c)}{' ...' if len(c) == 6 else ''}")
        lines.append("")
    except FileNotFoundError:
        pass
    # cff2
    try:
        cf = _read("cff2")
        cub_on = sum(v[0] for v in cf["cubic_points"].values())
        cub_off = sum(v[1] for v in cf["cubic_points"].values())
        lines += [
            "## Idea 8: CFF2 from the same masters",
            "",
            f"Points (default, cubic): {cub_on + cub_off} ({cub_on} on-curve, {cub_off} off-curve), against "
            f"{total_pts} in the TrueType build ({_pct(cub_on + cub_off, total_pts)}).",
            "",
            "| build | outline table B | WOFF2 B | WOFF2 change |",
            "|---|---:|---:|---:|",
            f"| TrueType (glyf + gvar) | {bs['glyf'] + bs['gvar']} | {bs['woff2']} | |",
        ]
        for k, v in cf["built"].items():
            lines.append(f"| CFF2, {k} | {v['sizes']['CFF2']} | {v['sizes']['woff2']} | {_pct(v['sizes']['woff2'], bs['woff2'])} |")
        lines += [
            "",
            f"Anchors (subroutinized CFF2, every glyph): worst tight {cf['worst']:.2f}; failures: {len(cf['all_failures'])}.",
            "",
        ]
        if cf["all_failures"]:
            lines += [f"- {f}" for f in cf["all_failures"][:40]] + [""]
        lines += ["| glyph | cubic points | TT points | worst tight (CFF2) |", "|---|---:|---:|---:|"]
        for n in SAMPLE:
            on, off = cf["cubic_points"][n]
            lines.append(f"| {n} | {on + off} | {bg[n]['on'] + bg[n]['off']} | {cf['anchors_summary'][n]['worst_tight']:.2f} |")
        lines.append("")
    except FileNotFoundError:
        pass
    # combo
    try:
        cm = _read("combo")
        ll = _read("lossless")["variants"][cm["lossless"]]
        pts = sum(g["on"] + g["off"] for g in cm["glyphs"].values())
        lines += [
            "## Idea 10: the combination",
            "",
            "| variant | sample points | font WOFF2 B | WOFF2 change | sample anchor failures |",
            "|---|---:|---:|---:|---|",
            f"| baseline | {s_pts} | {bs['woff2']} | | none |",
            f"| lossless {cm['lossless']} (whole font) | {s_pts - sum(ll['dropped_by_glyph'].values())} | {ll['sizes']['woff2']} | {_pct(ll['sizes']['woff2'], bs['woff2'])} | none |",
            f"| + union + cu2qu (sample) | {pts} | {cm['sizes']['woff2']} | {_pct(cm['sizes']['woff2'], bs['woff2'])} | "
            f"{', '.join(n for n in SAMPLE if cm['anchors'][n]['failures']) or 'none'} |",
            *(
                f"| whole font: proxy {k}, then 1+2 | | {w['sizes']['woff2']} | {_pct(w['sizes']['woff2'], bs['woff2'])} | "
                f"glyphs failing at an anchor: {len(w['glyphs_failing'])} ({', '.join(w['glyphs_failing'][:10])}) |"
                for k, w in cm.get("whole", {}).items()
            ),
            "",
            "The sample rows splice 12 glyphs into the baseline: their WOFF2 is not the whole font's (see the proxies). "
            "The whole-font rows keep the build's glyph wherever even the 0.25 proxy fails (the repair would let those go looser too).",
            "",
            "Per glyph: tolerance used, union, points, worst tight:",
            "",
            "| glyph | tolerance | union | points before -> after | worst tight |",
            "|---|---:|---|---|---:|",
        ]
        for n in SAMPLE:
            g = cm["glyphs"][n]
            lines.append(
                f"| {n} | {cm['tolerance'][n]:g} | {'yes' if n in cm['union'] else ''} | "
                f"{bg[n]['on'] + bg[n]['off']} -> {g['on'] + g['off']} | {cm['anchors'][n]['worst_tight']:.2f} |"
            )
        lines.append("")
    except FileNotFoundError:
        pass
    # proxies
    try:
        px = _read("proxy")
        ref = px["variants"]["p0.25"]
        lines += [
            "## Whole-font proxies (ideas 5, 6 and their combination)",
            "",
            "Every glyph rebuilt from the UFOs as the build does, onto quantize_across's lattice but without its "
            f"repair. At 0.25 the proxy's WOFF2 is {ref['sizes']['woff2']} B against the build's {bs['woff2']} "
            f"({_pct(ref['sizes']['woff2'], bs['woff2'])}). Changes below are against the proxy at 0.25. "
            "Anchors: glyphs with any failure at the 21 anchors; the repair would close some of them "
            "(compare the 0.25 row).",
            "",
            "| proxy | cu2qu | refit | knots merged | points | change | WOFF2 B | change | glyphs failing |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for k, v in px["variants"].items():
            if k not in PROXIES:
                continue
            err, rf = PROXIES[k]
            fails = sorted(n for n, a in v["anchors"].items() if a["failures"])
            lines.append(
                f"| {k} | {err:g} | {rf if rf is not None else ''} | {v['merged_knots']} | {v['points']} | "
                f"{_pct(v['points'], ref['points'])} | {v['sizes']['woff2']} | {_pct(v['sizes']['woff2'], ref['sizes']['woff2'])} | "
                f"{len(fails)}: {', '.join(fails[:12])}{' ...' if len(fails) > 12 else ''} |"
            )
        for k in ("adaptive", "adaptive+refit"):
            if k in px["variants"]:
                v = px["variants"][k]
                from collections import Counter

                c = Counter(x or "build (0.25)" for x in v["pick"].values())
                lines += [
                    "",
                    f"**{k}**: each glyph takes the loosest proxy that passes the anchors (and keeps the build's glyph where "
                    f"even the 0.25 proxy fails): {', '.join(f'{a} {b}' for a, b in sorted(c.items()))}. Points {v['points']} "
                    f"({_pct(v['points'], ref['points'])}), WOFF2 {v['sizes']['woff2']} B "
                    f"({_pct(v['sizes']['woff2'], ref['sizes']['woff2'])} against the proxy at 0.25, "
                    f"{_pct(v['sizes']['woff2'], bs['woff2'])} against the build).",
                ]
        if px.get("errors"):
            lines += ["", f"Proxy builds that failed: {px['errors']}"]
        lines.append("")
    except FileNotFoundError:
        pass
    # every whole-font variant
    rows = whole_font_rows()
    lines += [
        "## Every whole-font variant",
        "",
        "| variant | points | WOFF2 B | change vs the build | per glyph | anchors |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for label, pts, w, note in rows:
        lines.append(
            f"| {label} | {pts if pts is not None else ''} | {w} | {_pct(w, bs['woff2'])} | {w / len(bg):.0f} | {note} |"
        )
    lines.append("")
    (EVIDENCE / "tables.md").write_text("\n".join(lines) + "\n")
    figures(src)


def _draw_points(ax, tt, name, title):
    g = tt["glyf"][name]
    pts = np.array(g.coordinates, dtype=float).reshape(-1, 2)
    on, ends = _flags_ends(tt, name)
    for kind, *seg in _segments(pts, on, ends):
        if kind == "l":
            a, b = seg
            ax.plot([a[0], b[0]], [a[1], b[1]], color="#333", lw=0.6)
        else:
            a, c, b = seg
            t = np.linspace(0, 1, 24)[:, None]
            q = (1 - t) ** 2 * a + 2 * (1 - t) * t * c + t**2 * b
            ax.plot(q[:, 0], q[:, 1], color="#333", lw=0.6)
    on = np.array(on)
    ax.scatter(pts[on, 0], pts[on, 1], s=7, color="#1f5fbf", zorder=3, label="on-curve")
    ax.scatter(pts[~on, 0], pts[~on, 1], s=7, facecolors="none", edgecolors="#d0542c", lw=0.6, zorder=3, label="off-curve")
    ax.set_title(f"{title}: {int(on.sum())} on + {int((~on).sum())} off = {len(on)}", fontsize=8)
    ax.set_aspect("equal")
    ax.axis("off")


def whole_font_rows() -> list[tuple[str, int, int, str]]:
    """(label, points, WOFF2 bytes, anchors) of every whole-font variant,
    against which reference ("build" or "proxy 0.25")."""
    base = _read("baseline")
    rows = [("baseline (the build)", sum(g["on"] + g["off"] for g in base["glyphs"].values()), base["sizes"]["woff2"], "exact")]
    try:
        ll = _read("lossless")
        for k, v in ll["variants"].items():
            rows.append((f"lossless {k}", v["points"], v["sizes"]["woff2"], "exact"))
    except FileNotFoundError:
        pass
    try:
        px = _read("proxy")
        for k, v in px["variants"].items():
            if "anchors" in v:
                fails = sum(bool(a["failures"]) for a in v["anchors"].values())
                base_fails = sum(bool(a["failures"]) for a in px["variants"]["p0.25"]["anchors"].values())
                note = f"{fails} glyphs fail ({base_fails} at proxy 0.25)"
            else:
                note = "per glyph, passing"
            rows.append((f"proxy {k}", v["points"], v["sizes"]["woff2"], note))
    except FileNotFoundError:
        pass
    try:
        co = _read("components")
        for k in ("font_exact", "engine_floats"):
            r = co[k]["any"]
            rows.append((f"copies removed ({k.replace('_', ' ')})", None, r["copies_removed"]["woff2"], "upper bound"))
    except FileNotFoundError:
        pass
    try:
        cf = _read("cff2")
        pts = sum(a + b for a, b in cf["cubic_points"].values())
        for k, v in cf["built"].items():
            rows.append((f"CFF2 {k}", pts, v["sizes"]["woff2"], f"{len(cf['all_failures'])} failures"))
    except FileNotFoundError:
        pass
    return rows


def savings_figure(plt) -> None:
    rows = whole_font_rows()
    base = rows[0][2]
    px = next((r[2] for r in rows if r[0] == "proxy p0.25"), base)
    labels, vals, colors = [], [], []
    for label, _, w, _ in rows[1:]:
        ref = px if label.startswith("proxy") else base
        labels.append(label)
        vals.append(100 * (w - ref) / ref)
        colors.append("#1f5fbf" if label.startswith(("lossless", "proxy")) else "#7a7a7a")
    fig, ax = plt.subplots(figsize=(7, 0.32 * len(labels) + 1))
    y = np.arange(len(labels))[::-1]
    ax.barh(y, vals, color=colors)
    ax.set_yticks(y, labels, fontsize=7)
    ax.axvline(0, color="#333", lw=0.6)
    ax.set_xlabel("WOFF2 change, whole font (%; proxies against proxy p0.25)", fontsize=8)
    for yy, v in zip(y, vals):
        ax.text(v + (0.3 if v >= 0 else -0.3), yy, f"{v:+.1f}%", va="center", ha="left" if v >= 0 else "right", fontsize=6)
    ax.set_xlim(min(vals + [0]) * 1.25 - 2, max(vals + [0]) * 1.25 + 2)
    fig.tight_layout()
    fig.savefig(EVIDENCE / "woff2-by-idea.png", dpi=170)
    plt.close(fig)


def figures(src: Source) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    base = _load(src.ttf)
    best = WORK / "combo-whole-adaptive+refit.ttf"
    if best.exists():
        combo = _load(best)
        glyphs = ("H", "o", "g", "s")
        fig, axes = plt.subplots(2, len(glyphs), figsize=(3.2 * len(glyphs), 7.4))
        for k, n in enumerate(glyphs):
            _draw_points(axes[0, k], base, n, f"{n} build")
            _draw_points(axes[1, k], combo, n, f"{n} best combination")
        handles, labels = axes[0, 0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=8, frameon=False)
        fig.suptitle(
            "Default master (cmr10): the build against the best combination "
            "(refit 0.25, cu2qu per glyph, then ideas 1 and 2)",
            fontsize=10,
        )
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(EVIDENCE / "before-after.png", dpi=170)
        plt.close(fig)
    try:
        savings_figure(plt)
    except FileNotFoundError:
        pass
    try:
        cu = _read("cu2qu")
        bg = _read("baseline")
        bsum = anchor_summary(bg["anchors"], SAMPLE)
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        errs = [0.25] + [float(e) for e in cu["variants"]]
        for n in SAMPLE:
            pts = [bg["glyphs"][n]["on"] + bg["glyphs"][n]["off"]] + [
                cu["variants"][e]["glyphs"][n]["on"] + cu["variants"][e]["glyphs"][n]["off"] for e in cu["variants"]
            ]
            wt = [bsum[n]["worst_tight"]] + [cu["variants"][e]["anchors"][n]["worst_tight"] for e in cu["variants"]]
            ax[0].plot(errs, [p / pts[0] for p in pts], marker="o", lw=0.8, ms=3, label=n)
            ax[1].plot(errs, wt, marker="o", lw=0.8, ms=3, label=n)
        ax[0].set_xscale("log", base=2)
        ax[1].set_xscale("log", base=2)
        ax[0].set_xlabel("cu2qu tolerance (units)")
        ax[1].set_xlabel("cu2qu tolerance (units)")
        ax[0].set_ylabel("points, relative to the build (0.25)")
        ax[1].set_ylabel("worst tight distance at the 21 anchors (units)")
        ax[1].axhline(2.0, color="#b00", lw=0.8, ls="--")
        ax[1].text(0.26, 2.03, "tight tolerance", color="#b00", fontsize=7)
        ax[0].legend(fontsize=6, ncol=2, frameon=False)
        fig.tight_layout()
        fig.savefig(EVIDENCE / "cu2qu-tolerance.png", dpi=170)
        plt.close(fig)
    except FileNotFoundError:
        pass


# --- main -------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", type=Path, default=ROOT / "build" / "place" / "current")
    ap.add_argument("--stage", nargs="+", choices=STAGES, default=list(STAGES))
    ap.add_argument("--workers", type=int, default=WORKERS)
    args = ap.parse_args(argv)
    src = Source(args.src)
    WORK.mkdir(parents=True, exist_ok=True)
    for stage in STAGES:
        if stage in args.stage:
            t = time.time()
            globals()[f"stage_{stage}"](src, args.workers)
            print(f"{stage}: {time.time() - t:.0f} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
