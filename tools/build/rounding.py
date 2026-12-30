"""Where the font's integer coordinates break it at its masters, and why.

    python -m tools.build.rounding [--dir DIR] [--anchors cmr10 cmb10]

    python -m tools.build.rounding --sweep [--anchors ...]

The first builds the variable font from masters at the anchors
(tools.build.variable, into DIR) and, at each master, runs every check of
tools.check.compare.check_glyph (the logged paint and METAFONT's GF) on
each glyph as each stage of the build leaves it:

- E: the engine's outline (the UFO's cubics, floats);
- Q1: cu2qu within 1 unit (Task 10's conversion), floats;
- P1: Q1 plainly rounded (otRound): Task 10's master glyf;
- T1: Task 10's font (ufo2ft's conversion within 1 unit and its rounding),
  its instance at the master;
- Q: cu2qu within CUBIC_ERROR_UNITS (the build's), floats;
- P: Q plainly rounded (otRound), before quantize's repair;
- T: the built font (tools.build.quantize), its instance at the master.

A glyph is listed if it fails at any stage after E, with each failure's
mechanism, read off the outlines: a speck hole (and the cusp beside it), a
slit where two contours meet, gvar's IUP (the master's own rounded outline
passes), or the error budget (engine, cu2qu and rounding together over the
tight tolerance). Writes EVIDENCE (the table)
and FIGURE (a close-up of each of T1's failures: paint, E, T1 and T).

The second builds, for each anchor (default all), a font with masters at
cmr10 and that anchor, and Task 10's compilation of the same UFOs, measures
both at the anchor (tools.space.measure.measure_point) and writes SWEEP.
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import ufoLib2
from fontTools.cu2qu.ufo import fonts_to_quadratic
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.misc.roundTools import otRound
from scipy.ndimage import label

from tools.build.glyphs import alternate_name, glyph_identity
from tools.build.quantize import _contours, _polys, defects, glyph_polygons
from tools.build.variable import (
    CUBIC_ERROR_UNITS,
    ROOT,
    build_variable,
    head_created,
    set_overlap_flags,
)
from tools.check.compare import (
    LOOSE_RES,
    LOOSE_UNITS,
    TIGHT_RES,
    TIGHT_UNITS,
    _boundary,
    _cover_box,
    _tight_images,
    check_glyph,
)
from tools.check.raster import UPM, glyph_box, paint, winding
from tools.space.axes import ANCHORS, Location
from tools.space.branches import BRANCHES, DEFAULT_SIDE, rule_side
from tools.space.generate import chars_at, reference_at
from tools.space.measure import instance
from tools.space.pool import run_parallel

EVIDENCE = ROOT / "notes" / "evidence" / "phase2" / "rounding.md"
FIGURE = EVIDENCE.with_suffix(".png")
COMMAND = "python -m tools.build.rounding"
TASK10_ERROR = 1.0  # units: Task 10's cu2qu tolerance
STAGES = ("E", "Q1", "P1", "T1", "Q", "P", "T")
CUSP_DEG = 170.0  # an on-curve point where the outline turns by more is a cusp
NEAR = 3.0  # units: a cusp or contour this close to a defect is at it
ZOOM = 14.0  # units: half the side of a close-up


@dataclass
class Drawn:
    """An outline as check_glyph takes it: closed polylines."""

    name: str
    polys: list
    unresolved: tuple = ()

    def polygons(self):
        return self.polys


def _quadratic(ufo_paths: list[Path], err: float) -> list[ufoLib2.Font]:
    fonts = [ufoLib2.Font.open(p) for p in ufo_paths]
    fonts_to_quadratic(fonts, max_err=err, reverse_direction=True, remember_curve_type=False)
    return fonts


def _drawn_quadratic(glyph, rounded: bool) -> Drawn:
    floats, on = _contours(glyph)
    if rounded:
        floats = [[(otRound(x), otRound(y)) for x, y in pts] for pts in floats]
    return Drawn(glyph.name, _polys(floats, on))


def _task10_ttf(designspace: Path, out: Path) -> Path:
    """The font as Task 10 compiled it: ufo2ft's own conversion (1 unit) and rounding."""
    import ufo2ft

    doc = DesignSpaceDocument.fromfile(designspace)
    for s in doc.sources:
        s.font = ufoLib2.Font.open(s.path)
        s.font.info.openTypeHeadCreated = head_created()
    vf = ufo2ft.compileVariableTTF(doc, cubicConversionError=TASK10_ERROR / UPM)
    set_overlap_flags(vf)
    vf.recalcTimestamp = False
    vf["head"].modified = vf["head"].created
    out.parent.mkdir(parents=True, exist_ok=True)
    vf.save(out)
    vf.flavor = "woff2"
    vf.save(out.with_suffix(".woff2"))
    return out


def _check_job(ch, out, gf) -> tuple:
    c = check_glyph(ch, out, gf)
    return (float(c.tight), float(c.loose), float(c.ref_loose), bool(c.topo_ok), list(c.vanished), bool(c.ok))


def _failures(r: tuple) -> list[str]:
    tight, loose, ref_loose, topo, gone, _ = r
    out = []
    if not tight <= TIGHT_UNITS:
        out.append(f"tight {tight:.2f}")
    if not (loose <= LOOSE_UNITS and ref_loose <= LOOSE_UNITS):
        out.append(f"loose {loose:.2f} (ref {ref_loose:.2f})")
    if not topo:
        out.append("topology")
    if gone:
        out.append(f"vanished {gone}")
    return out


def _cusps(glyph) -> list[np.ndarray]:
    """On-curve points of a (cubic) UFO glyph where the outline turns back."""
    out = []
    for c in glyph.contours:
        pts = np.array([(p.x, p.y) for p in c.points])
        n = len(pts)
        for i, p in enumerate(c.points):
            if p.type is None:
                continue
            a = next((pts[(i - k) % n] for k in range(1, n) if np.hypot(*(pts[(i - k) % n] - pts[i])) > 1e-6), None)
            b = next((pts[(i + k) % n] for k in range(1, n) if np.hypot(*(pts[(i + k) % n] - pts[i])) > 1e-6), None)
            if a is None or b is None:
                continue
            u, v = pts[i] - a, b - pts[i]
            cos = float(u @ v / (np.hypot(*u) * np.hypot(*v)))
            if cos < math.cos(math.radians(CUSP_DEG)):
                out.append(pts[i])
    return out


def _speck(ch, out) -> np.ndarray | None:
    """The centre (units) of the largest hole in `out` at TIGHT_RES smaller
    than the topology check's speck that the paint does not have, or None."""
    ref, img = _tight_images(ch, out, TIGHT_RES)
    box = _cover_box(glyph_box(ch, TIGHT_RES), out.polygons(), TIGHT_RES)
    lab, n = label(~img)
    border = set(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist())
    best = None
    for k in range(1, n + 1):
        if k in border:
            continue
        m = lab == k
        if ref[m].all() and (best is None or m.sum() > best[0]):
            js, iis = np.nonzero(m)
            best = (m.sum(), np.array([box[0] + iis.mean() + 0.5, box[3] - js.mean() - 0.5]) / TIGHT_RES)
    return None if best is None else best[1]


def _worst_spot(ch, out) -> np.ndarray:
    """Where the outline's boundary is farthest from the paint's (units)."""
    from scipy.ndimage import distance_transform_edt

    ref, img = _tight_images(ch, out, TIGHT_RES)
    box = _cover_box(glyph_box(ch, TIGHT_RES), out.polygons(), TIGHT_RES)
    best = (-1.0, 0, 0)
    for e, other in ((_boundary(img), _boundary(ref)), (_boundary(ref), _boundary(img))):
        d = np.where(e, distance_transform_edt(~other), 0)
        j, i = np.unravel_index(int(d.argmax()), d.shape)
        if d[j, i] > best[0]:
            best = (float(d[j, i]), j, i)
    return np.array([box[0] + best[2] + 0.5, box[3] - best[1] - 0.5]) / TIGHT_RES


def _contours_near(polys: list[np.ndarray], spot: np.ndarray, r: float) -> int:
    return sum(bool((np.hypot(*(p - spot).T) <= r).any()) for p in polys)


def mechanism(
    ch, e: Drawn, t: Drawn, cubic_glyph, fails: list[str], plain_ok: bool
) -> tuple[str, np.ndarray]:
    """(a description, the spot in units) of why `t` fails where `e` does
    not. `plain_ok`: whether the master's own rounded outline passes."""
    speck = _speck(ch, t)
    if speck is not None:
        cusps = [c for c in _cusps(cubic_glyph) if np.hypot(*(c - speck)) <= NEAR]
        where = f"({speck[0]:.1f}, {speck[1]:.1f})"
        if cusps:
            c = cusps[0]
            return (
                f"pinhole at {where}: rounding beside the cusp at ({c[0]:.1f}, {c[1]:.1f}), "
                "where the outline turns back tangent to itself (an inner join)",
                speck,
            )
        return f"pinhole at {where}", speck
    if any(f.startswith("loose") for f in fails):
        found = defects(e.polys, t.polys)
        spots = []
        for res, mask, box in found:
            js, iis = np.nonzero(mask)
            spots += [((box[0] + i + 0.5) / res, (box[3] - j - 0.5) / res) for j, i in zip(js, iis)]
        spot = np.array(spots).mean(axis=0) if spots else _worst_spot(ch, t)
        meet = _contours_near(e.polys, spot, NEAR)
        what = "two contours meet at a shallow angle (a crotch)" if meet >= 2 else "an edge"
        return (
            f"slit at ({spot[0]:.1f}, {spot[1]:.1f}): {what}; the integer edges widen a "
            "sliver under a unit thick to a whole row of METAFONT's pixels",
            spot,
        )
    spot = _worst_spot(ch, t)
    if plain_ok:
        return (
            f"gvar's IUP at ({spot[0]:.1f}, {spot[1]:.1f}): the master's own rounded outline passes, "
            "but the font infers some of its deltas within half a unit, and the instance moves",
            spot,
        )
    return (
        f"error budget at ({spot[0]:.1f}, {spot[1]:.1f}): the engine's own error, cu2qu's and "
        "rounding's together pass the tight tolerance",
        spot,
    )


def _outlines(ufos, q1, q, p_fonts, ttf1, ttf, m: int, loc: Location) -> dict[str, dict[str, Drawn]]:
    """Per stage, glyph name -> outline, with the rule's branch: where the
    a's (the 7's) other branch is the font's at `loc`, its glyph is drawn."""
    t1, t = instance(ttf1, loc), instance(ttf, loc)
    alt = {g for g in BRANCHES if rule_side(g, loc) != DEFAULT_SIDE[g]}
    out: dict[str, dict[str, Drawn]] = {s: {} for s in STAGES}
    for g in ufos[m]:
        name = g.name
        src = alternate_name(name) if name in alt else name
        out["E"][name] = Drawn(name, glyph_polygons(ufos[m][src]))
        out["Q1"][name] = _drawn_quadratic(q1[m][src], False)
        out["P1"][name] = _drawn_quadratic(q1[m][src], True)
        out["Q"][name] = _drawn_quadratic(q[m][src], False)
        out["P"][name] = _drawn_quadratic(p_fonts[m][src], True)
        out["T1"][name] = Drawn(name, t1[name].polygons())
        out["T"][name] = Drawn(name, t[name].polygons())
    return out


@dataclass
class Row:
    anchor: str
    glyph: str
    stages: dict  # stage -> check tuple
    mechanism: str = ""
    spot: np.ndarray | None = None


PROBE = ("cmb10", "Sigma", 1000, 0.5)  # Task 13's: UPM 1000, cu2qu within 0.5 of its units


def upm_probe(cubic_glyph, ch, gf, upm: int, err: float) -> dict:
    """A glyph at another UPM (scaled down from UPM's, cu2qu within `err`
    of its units): its tight and loose checks, plainly rounded and
    quantized (tools.build.quantize at UPM's settings and at `upm`'s, which
    scale its pixels to the font unit), drawn back at UPM; the specks plain
    rounding leaves, each with the nearest cusp and its depth in the ink."""
    from scipy.ndimage import distance_transform_edt

    from tools.build.quantize import quantize_glyph

    k = UPM / upm
    font = ufoLib2.Font()
    g = font.newGlyph(cubic_glyph.name)
    cubic_glyph.draw(g.getPen())
    for c in g.contours:
        for p in c.points:
            p.x, p.y = p.x / k, p.y / k
    ref = glyph_polygons(g)
    cusps = _cusps(g)
    fonts_to_quadratic([font], max_err=err, reverse_direction=True, remember_curve_type=False)
    floats, on = _contours(font[g.name])
    plain = [[(otRound(x), otRound(y)) for x, y in pts] for pts in floats]

    def back(cs) -> Drawn:
        return Drawn(g.name, [p * k for p in _polys(cs, on)])

    out = {"plain": _check_job(ch, back(plain), gf)}
    for label_, u in ((f"quantized with UPM {UPM}'s settings", UPM), (f"quantized with UPM {upm}'s", upm)):
        q, _ = quantize_glyph(ref, floats, on, upm=u)
        out[label_] = _check_job(ch, back(q), gf)
    e = Drawn(g.name, [p * k for p in ref])
    box = _cover_box(glyph_box(ch, TIGHT_RES), e.polys, TIGHT_RES)
    ink = winding(e.polys, TIGHT_RES, box) != 0
    hole = winding(back(plain).polys, TIGHT_RES, box) == 0
    lab, n = label(hole)
    border = set(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist())
    depth = distance_transform_edt(ink)
    specks = []
    for j in range(1, n + 1):
        m = lab == j
        if j in border or not ink[m].all():
            continue
        jj, ii = np.nonzero(m)
        c = np.array([box[0] + ii.mean() + 0.5, box[3] - jj.mean() - 0.5]) / TIGHT_RES
        near = min(
            ((float(np.hypot(*(c - x * k))), x * k) for x in cusps),
            default=(math.inf, None),
            key=lambda t: t[0],
        )
        # how near each contour of the engine's outline comes
        reach = sorted(float(np.hypot(*(p * k - c).T).min()) for p in ref)
        specks.append((c, near[0], near[1], float(depth[m].max()) / TIGHT_RES, reach))
    out["specks"] = specks
    return out


def survey(out_dir: Path, anchors: list[str]) -> tuple[list[Row], dict, dict]:
    """Build, check every stage at every master; (rows of glyphs failing
    after E, sizes, the drawn outlines of those rows' glyphs by (anchor,
    glyph, stage), the characters)."""
    from tools.space.masters import masters_at

    rep = build_variable(masters_at([ANCHORS[a] for a in anchors]), out_dir)
    ds = out_dir / "ComputerPostmodern.designspace"
    doc = DesignSpaceDocument.fromfile(ds)
    paths = [Path(s.path) for s in doc.sources]
    ufos = [ufoLib2.Font.open(p) for p in paths]
    q1 = _quadratic(paths, TASK10_ERROR)
    q = _quadratic(paths, CUBIC_ERROR_UNITS)
    ttf1 = _task10_ttf(ds, out_dir / "task10" / "ComputerPostmodern-task10.ttf")
    sizes = {"T1": ttf1.with_suffix(".woff2").stat().st_size, "T": rep.woff2_bytes}

    keys, jobs, drawn, chars_by, gfs = [], [], {}, {}, {}
    for m, a in enumerate(anchors):
        loc = ANCHORS[a]
        chars = chars_at(loc)
        gf, _ = reference_at(loc)
        gfs[a] = gf
        stages = _outlines(ufos, q1, q, q, ttf1, rep.ttf, m, loc)
        for code, ch in sorted(chars.items()):
            name = glyph_identity(ch.name)[0]
            chars_by[(a, name)] = ch
            for s in STAGES:
                drawn[(a, name, s)] = stages[s][name]
                keys.append((a, name, s))
                jobs.append((_check_job, (ch, stages[s][name], gf.chars.get(code)), {}))
    results = {}
    for k, r in zip(keys, run_parallel(jobs, quiet=True)):
        if not r.ok:
            raise RuntimeError(f"{k}: {r.error}")
        results[k] = r.value
    rows = []
    for a in anchors:
        names = sorted({n for (aa, n, _) in keys if aa == a})
        for n in names:
            st = {s: results[(a, n, s)] for s in STAGES}
            if any(_failures(st[s]) for s in STAGES[1:]):
                rows.append(Row(a, n, st))
    for r in rows:
        if _failures(r.stages["T1"]):
            src = r.glyph
            m = anchors.index(r.anchor)
            if r.glyph in BRANCHES and rule_side(r.glyph, ANCHORS[r.anchor]) != DEFAULT_SIDE[r.glyph]:
                src = alternate_name(r.glyph)
            r.mechanism, r.spot = mechanism(
                chars_by[(r.anchor, r.glyph)],
                drawn[(r.anchor, r.glyph, "E")],
                drawn[(r.anchor, r.glyph, "T1")],
                ufos[m][src],
                _failures(r.stages["T1"]),
                not _failures(r.stages["P1"]),
            )
    probe = None
    a, name, upm, err = PROBE
    if a in anchors and (a, name) in chars_by:
        ch = chars_by[(a, name)]
        probe = upm_probe(ufos[anchors.index(a)][name], ch, gfs[a].chars.get(ch.code), upm, err)
    return rows, sizes, {"drawn": drawn, "chars": chars_by, "probe": probe}


def _cell(r: tuple) -> str:
    f = _failures(r)
    return "**" + "; ".join(f) + "**" if f else f"ok ({r[0]:.2f})"


def report(
    rows: list[Row], sizes: dict, anchors: list[str], seconds: float, probe: dict | None = None
) -> str:
    lines = [
        "# Integer rounding at the masters",
        "",
        f"Generated by `{COMMAND}`. Font: masters at {', '.join(anchors)} (`tools.build.variable`), UPM {UPM}.",
        "",
        "Every check of `check_glyph` (tight against the logged paint, 2 units; loose against METAFONT's "
        "GF, 6 units; topology; vanished negatives) on each glyph at each master, at each stage of the build:",
        "",
        "- **E**: the engine's outline (the UFO's cubics, floats);",
        f"- **Q1**: cu2qu within {TASK10_ERROR:g} unit (Task 10's), floats;",
        "- **P1**: Q1 plainly rounded (otRound): Task 10's master glyf;",
        "- **T1**: Task 10's font (ufo2ft's conversion within 1 unit and its rounding), instance at the master;",
        f"- **Q**: cu2qu within {CUBIC_ERROR_UNITS:g} units (the build's), floats;",
        "- **P**: Q plainly rounded (otRound), before `quantize`'s repair;",
        "- **T**: the built font (`tools.build.quantize`), instance at the master.",
        "",
        "A cell is `ok (tight)` or the failures, in bold. Listed: every glyph failing at some stage after E.",
        "",
        "| master | glyph | " + " | ".join(STAGES) + " |",
        "|---|---|" + "---|" * len(STAGES),
    ]
    for r in rows:
        lines.append(f"| {r.anchor} | {r.glyph} | " + " | ".join(_cell(r.stages[s]) for s in STAGES) + " |")
    lines += ["", "## Task 10's failures (T1) and their mechanisms", ""]
    for r in rows:
        if r.mechanism:
            lines.append(f"- {r.anchor} {r.glyph}: {'; '.join(_failures(r.stages['T1']))}. {r.mechanism}.")
    if probe is not None:
        a, name, upm, err = PROBE
        lines += [
            "",
            f"## {a}'s {name} at UPM {upm}",
            "",
            f"Task 13's UPM {upm} build (cu2qu within {err} of its units) measured {a}'s {name} far "
            f"off at its master. The glyph scaled to UPM {upm}, converted, rounded, drawn back at UPM {UPM}:",
            "",
        ]
        for k, v in probe.items():
            if k != "specks":
                lines.append(f"- {k}: {_cell(v)}")
        for c, d, cusp, depth, reach in probe["specks"]:
            at = "no cusp" if cusp is None else f"{d:.1f} units from the cusp at ({cusp[0]:.1f}, {cusp[1]:.1f})"
            lines.append(
                f"- speck at ({c[0]:.1f}, {c[1]:.1f}) (UPM {UPM}), {at}, {depth:.1f} units deep in the "
                "engine's ink (the tight distance is the stroke's half width); the contours come within "
                + ", ".join(f"{r:.1f}" for r in reach)
                + " units of it."
            )
        lines += [
            "",
            "The mechanism is the cusp's pinhole, as cmr10's Sigma, on the one contour that passes "
            "there: no near-coincident contours, no sliver. At UPM 1000 a unit is two of the check's, and with "
            "UPM 2000's pixels per font unit the speck is under a pixel: quantize takes the font's UPM "
            "(`upm=`) and scales its pixels.",
        ]
    t_fail = [r for r in rows if _failures(r.stages["T"])]
    lines += [
        "",
        "## The build",
        "",
        f"- Failures in the built font (T): {len(t_fail)}"
        + ("" if not t_fail else ": " + ", ".join(f"{r.anchor} {r.glyph}" for r in t_fail))
        + ".",
        f"- WOFF2: Task 10's {sizes['T1']} bytes, the build's {sizes['T']} bytes "
        f"({100 * (sizes['T'] / sizes['T1'] - 1):+.1f}%).",
        "",
        f"Time: {seconds:.0f} s. Figure: `{FIGURE.name}`, a close-up of each of T1's failures: the "
        "paint (grey), the pixels at the failing check's resolution where T1 inks otherwise than E "
        "(red), E (black) and T (blue).",
    ]
    return "\n".join(lines) + "\n"


def _zoom(r: Row) -> tuple[float, float]:
    """(half side in units, check resolution) of a close-up."""
    if r.mechanism.startswith("pinhole"):
        return 4.0, TIGHT_RES
    if r.mechanism.startswith("slit"):
        return 10.0, LOOSE_RES
    return ZOOM, TIGHT_RES


def figure(rows: list[Row], extra: dict, path: Path) -> None:
    """A close-up of each of T1's failures: the paint (grey), the pixels at
    the failing check's resolution where T1's ink differs from E's (red), E
    (black) and T (blue)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap

    shown = [r for r in rows if r.mechanism]
    if not shown:
        return
    cols = min(4, len(shown))
    nrows = math.ceil(len(shown) / cols)
    fig, axs = plt.subplots(nrows, cols, figsize=(4.2 * cols, 4.6 * nrows), squeeze=False)
    red = ListedColormap([(0, 0, 0, 0), (0.75, 0.22, 0.17, 0.75)])
    for ax, r in zip(axs.ravel(), shown):
        ch = extra["chars"][(r.anchor, r.glyph)]
        half, res = _zoom(r)
        x, y = r.spot
        x0, y0, x1, y1 = x - half, y - half, x + half, y + half
        fine = 16.0
        box = (int(math.floor(x0 * fine)), int(math.floor(y0 * fine)), int(math.ceil(x1 * fine)), int(math.ceil(y1 * fine)))
        ink = paint(ch, fine, box).ink
        ext = (box[0] / fine, box[2] / fine, box[1] / fine, box[3] / fine)
        ax.imshow(ink, cmap="Greys", vmin=0, vmax=3.5, extent=ext, interpolation="nearest")
        cbox = (int(math.floor(x0 * res)), int(math.floor(y0 * res)), int(math.ceil(x1 * res)), int(math.ceil(y1 * res)))
        e = winding(extra["drawn"][(r.anchor, r.glyph, "E")].polygons(), res, cbox) != 0
        t1 = winding(extra["drawn"][(r.anchor, r.glyph, "T1")].polygons(), res, cbox) != 0
        cext = (cbox[0] / res, cbox[2] / res, cbox[1] / res, cbox[3] / res)
        ax.imshow((e != t1).astype(int), cmap=red, vmin=0, vmax=1, extent=cext, interpolation="nearest")
        for stage, colour, lw in (("E", "black", 0.9), ("T", "#1f4e9c", 1.1)):
            for p in extra["drawn"][(r.anchor, r.glyph, stage)].polygons():
                ax.plot(p[:, 0], p[:, 1], color=colour, lw=lw)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect("equal")
        ax.set_title(
            f"{r.anchor} {r.glyph}: {'; '.join(_failures(r.stages['T1']))}\n"
            f"{r.mechanism.split(':')[0]} ({res:g} px/unit)",
            fontsize=8,
        )
        ax.tick_params(labelsize=7)
    for ax in axs.ravel()[len(shown):]:
        ax.axis("off")
    fig.suptitle(
        "Task 10's failures at the masters: the paint (grey); red, the pixels where Task 10's font (T1) "
        "inks otherwise than the engine (E, black); the build's outline T (blue)",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=120, facecolor="white")
    plt.close(fig)


SWEEP = EVIDENCE.with_name("rounding-anchors.md")


def sweep(out_dir: Path, anchors: list[str]) -> list[dict]:
    """Each anchor as the second master beside cmr10: the font built
    (tools.build.variable) and Task 10's way (T1) from the same UFOs, each
    measured at the anchor (measure_point)."""
    from tools.space.axes import DEFAULT
    from tools.space.masters import masters_at
    from tools.space.measure import measure_point

    rows = []
    for a in anchors:
        if ANCHORS[a] == DEFAULT:
            continue
        d = out_dir / a
        try:
            rep = build_variable(masters_at([DEFAULT, ANCHORS[a]]), d)
        except Exception as e:  # a glyph cmr10 and this anchor cannot share
            rows.append({"anchor": a, "error": f"{type(e).__name__}: {e}"})
            continue
        ttf1 = _task10_ttf(d / "ComputerPostmodern.designspace", d / "task10" / "ComputerPostmodern-task10.ttf")
        t, t1 = (measure_point(f, ANCHORS[a], anchor=a) for f in (rep.ttf, ttf1))
        rows.append(
            {
                "anchor": a,
                "T": t.failures,
                "T1": t1.failures,
                "left": rep.quantize_left,
                "worst": (t.worst, t.worst_glyph),
                "woff2": (ttf1.with_suffix(".woff2").stat().st_size, rep.woff2_bytes),
            }
        )
        print(a, rows[-1]["T"], rows[-1]["T1"], flush=True)
    return rows


def sweep_report(rows: list[dict], seconds: float) -> str:
    lines = [
        "# Every anchor as a master: integer rounding",
        "",
        f"Generated by `{COMMAND} --sweep`. For each anchor, a two-master font (cmr10 and the anchor, "
        "`tools.build.variable`) and the same UFOs compiled as Task 10 did (ufo2ft's cu2qu within 1 unit "
        "and its rounding, gvar's IUP: T1), each measured at the anchor by `measure_point` (every "
        "`check_glyph` check and exact advances). Ring advances at a slanted anchor are exact here: the "
        "anchor is a master.",
        "",
        "| anchor | the build: failures | worst tight (glyph) | T1: failures | WOFF2 T1 → build (bytes) |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['anchor']} | not built: {r['error']} | | | |")
            continue
        fails = "; ".join(r["T"]) or "none"
        if r["left"]:
            fails += f" (defects left: {r['left']})"
        lines.append(
            f"| {r['anchor']} | {fails} | {r['worst'][0]:.2f} ({r['worst'][1]}) | "
            f"{'; '.join(r['T1']) or 'none'} | {r['woff2'][0]} → {r['woff2'][1]} |"
        )
    built = [r for r in rows if "error" not in r]
    lines += [
        "",
        f"Anchors measured: {len(built)}; with failures in the build: "
        f"{sum(bool(r['T']) for r in built)}; in T1: {sum(bool(r['T1']) for r in built)}.",
        "",
        f"Time: {seconds:.0f} s.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", type=Path, default=ROOT / "build" / "rounding")
    ap.add_argument("--anchors", nargs="+", default=["cmr10", "cmb10"])
    ap.add_argument("--out", type=Path, default=EVIDENCE)
    ap.add_argument("--sweep", action="store_true", help="every anchor as cmr10's second master")
    args = ap.parse_args(argv)
    start = time.perf_counter()
    if args.sweep:
        rows = sweep(args.dir / "sweep", args.anchors if args.anchors != ["cmr10", "cmb10"] else list(ANCHORS))
        text = sweep_report(rows, time.perf_counter() - start)
        out = SWEEP if args.out == EVIDENCE else args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(text)
        return 0
    rows, sizes, extra = survey(args.dir, args.anchors)
    text = report(rows, sizes, args.anchors, time.perf_counter() - start, extra.get("probe"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    figure(rows, extra, args.out.with_suffix(".png"))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
