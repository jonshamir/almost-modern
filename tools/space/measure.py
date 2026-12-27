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
- elsewhere, against the branch the font's rule picks (forced_for(loc)):
  the boundary distance to the logged paint (tight_distance, computed by
  interior_distance) may be no more than INTERP_UNITS.

`worst` is the largest of those boundary distances (also at an anchor),
`worst_glyph` the glyph it is on. The comparisons run in the pool
(tools.space.pool), one glyph per job; with workers=1 they run in this
process, so that a caller can run points in its own pool (measure_points
does either, by the number of points).

    python -m tools.space.measure [--ttf F] [--anchors cmr10 cmb10]

builds the font from masters at the anchors (or takes --ttf), measures it at
the anchors and at INTERIOR, and writes the table to EVIDENCE and a figure
of the worst glyphs at FIGURE_AT beside it.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from scipy.spatial import cKDTree

from tools.build.glyphs import glyph_identity
from tools.build.variable import ROOT, location_text
from tools.check.compare import (
    TIGHT_RES,
    TIGHT_UNITS,
    GlyphCheck,
    _boundary,
    _tight_images,
    check_glyph,
)
from tools.check.gf import GFChar
from tools.mfrun.spy import Char
from tools.space.axes import ANCHORS, Location
from tools.space.branches import forced_for
from tools.space.generate import chars_at, reference_at
from tools.space.pool import default_workers, run_parallel

INTERP_UNITS = 20.0  # font units at UPM 2000, away from the anchors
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


@dataclass
class PointResult:
    loc: Location
    anchor: str | None
    worst: float  # units: the largest boundary distance to direct generation
    worst_glyph: str
    failures: list[str]
    distances: dict[str, float] = field(default_factory=dict)  # per glyph, units


def _check_failures(name: str, c: GlyphCheck) -> list[str]:
    out = []
    if not c.tight <= TIGHT_UNITS:
        out.append(f"{name}: tight {c.tight:.2f} units > {TIGHT_UNITS:g}")
    if not c.loose_ok:
        out.append(f"{name}: loose {c.loose:.2f}, reference {c.ref_loose:.2f} units")
    if not c.topo_ok:
        out.append(f"{name}: topology")
    if c.vanished:
        out.append(f"{name}: vanished {c.vanished}")
    if c.unresolved:
        out.append(f"{name}: unresolved {c.unresolved}")
    if not out and not c.ok:
        out.append(f"{name}: check failed")
    return out


def _anchor_job(ch: Char, out: InstanceOutline, gf: GFChar | None, tfm: float | None) -> tuple[float, list[str]]:
    c = check_glyph(ch, out, gf)
    failures = _check_failures(out.name, c)
    if tfm is None:
        failures.append(f"{out.name}: no TFM width")
    elif round(tfm) != out.advance:
        failures.append(f"{out.name}: advance {out.advance} != {round(tfm)} (TFM {tfm:.3f})")
    return c.tight, failures


def boundary_hausdorff(a: np.ndarray, b: np.ndarray, res: float) -> float:
    """tools.check.compare.boundary_distance by nearest neighbours among the
    boundary pixels (a k-d tree) instead of two distance transforms of the
    whole image: the same number, in about a tenth of the time."""
    ea, eb = np.argwhere(_boundary(a)), np.argwhere(_boundary(b))
    if not len(ea) or not len(eb):
        return 0.0 if len(ea) == len(eb) else float("inf")
    to_b, _ = cKDTree(eb).query(ea)
    to_a, _ = cKDTree(ea).query(eb)
    return float(max(to_b.max(), to_a.max())) / res


def interior_distance(ch: Char, out) -> float:
    """tight_distance(ch, out), by boundary_hausdorff."""
    ref, img = _tight_images(ch, out, TIGHT_RES)
    return boundary_hausdorff(ref, img, TIGHT_RES)


def _interior_job(ch: Char, out: InstanceOutline) -> tuple[float, list[str]]:
    d = interior_distance(ch, out)
    if not d <= INTERP_UNITS:
        return d, [f"{out.name}: {d:.2f} units from direct generation > {INTERP_UNITS:g}"]
    return d, []


def _run(jobs: list, workers: int | None) -> list[tuple[float, list[str]]]:
    if workers == 1:
        return [fn(*args, **kwargs) for fn, args, kwargs in jobs]
    results = run_parallel(jobs, workers, quiet=True)
    return [r.value if r.ok else (float("inf"), [r.error]) for r in results]


def measure_point(
    ttf: Path, loc: Location, anchor: str | None = None, workers: int | None = None
) -> PointResult:
    """The instance at `loc` against direct generation (see the module).

    `anchor` names the Knuth font at `loc` (ValueError if ANCHORS[anchor] is
    not `loc`). `workers`: the pool's size (default all cores but two); 1
    runs every comparison in this process."""
    if anchor is not None and ANCHORS[anchor] != loc:
        raise ValueError(f"{anchor} is at {ANCHORS[anchor]}, not at {loc}")
    glyphs = instance(ttf, loc)
    failures: list[str] = []
    if anchor is not None:
        chars = chars_at(loc)
        gf, widths = reference_at(loc)
    else:
        chars = chars_at(loc, forced=forced_for(loc))
    jobs, names = [], []
    for code in sorted(chars):
        ch = chars[code]
        name = glyph_identity(ch.name)[0]
        if name not in glyphs:
            failures.append(f"{name}: not in the font")
            continue
        names.append(name)
        if anchor is not None:
            jobs.append((_anchor_job, (ch, glyphs[name], gf.chars.get(code), widths.get(code)), {}))
        else:
            jobs.append((_interior_job, (ch, glyphs[name]), {}))
    extra = set(glyphs) - set(names) - {".notdef"} - {n for n in glyphs if n.endswith(".alt")}
    failures += [f"{n}: not generated" for n in sorted(extra)]
    worst, worst_glyph, distances = 0.0, "", {}
    for name, (d, f) in zip(names, _run(jobs, workers)):
        failures += f
        distances[name] = d
        if d > worst or not worst_glyph:
            worst, worst_glyph = d, name
    return PointResult(loc, anchor, worst, worst_glyph, failures, distances)


def measure_points(
    ttf: Path, points: list[tuple[Location, str | None]], workers: int | None = None
) -> list[PointResult]:
    """measure_point at each (loc, anchor), in order. Fewer points than
    workers run one after another, each with the pool; more run in the pool,
    one point per job (workers=1 inside)."""
    n = workers or default_workers()
    if len(points) < n:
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
        "| location | worst (units) | glyph | glyphs over 20 | failures |",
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
