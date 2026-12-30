"""Figures for the decisions open after the 2026-12-27/28 overnight run, one
per item of notes/overnight-2026-12-27.md's "For Jon" list.

python -m tools.space.review_figures [warm | overshoot|watch|space|metrics|size|gaps|corners|upm|
                                      overshoot_weights|apex_weights ...]
    ->  notes/evidence/phase2/decisions/review-*.png (apex_weights also
        review-apex-others.png)

Glyphs are the engine's outlines of directly generated characters
(tools.space.generate.chars_at), the paint is MetaPost's logged paint
(tools.check.raster.paint), METAFONT's pixels come from reference_at. The size
and UPM charts read their numbers from the committed evidence files they name.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

from tools.check.raster import UPM, glyph_box, paint, winding  # noqa: E402
from tools.geom.engine import build_outline  # noqa: E402
from tools.space.axes import (  # noqa: E402
    ANCHORS,
    APEX_FLOOR,
    AXES,
    DEFAULT,
    OVERSHOOT_FLOOR,
    OVERSHOOT_FLOOR_UNITS,
    PARAM_DEVIATIONS,
    Location,
    params_at,
)
from tools.space.generate import chars_at, reference_at  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notes" / "evidence" / "phase2" / "decisions"
EVID = ROOT / "notes" / "evidence" / "phase2"
KNUTH = frozenset(PARAM_DEVIATIONS)  # params_at with no floors: Knuth's extrapolation
HEAVY = Location(800, 125, 24, 0)  # where o# goes below zero
GREY, BLUE, RED = "#9a9a9a", "#1f4e9c", "#c0392b"
W = np.linspace(*AXES["wght"], 51)
S = np.linspace(*AXES["opsz"], 39)


# --- drawing helpers ---------------------------------------------------------


def _patch(polys, x0=0.0, y0=0.0, **kw):
    verts, codes = [], []
    for p in polys:
        p = np.asarray(p) + [x0, y0]
        verts += [*p, p[0]]
        codes += [MPath.MOVETO] + [MPath.LINETO] * (len(p) - 1) + [MPath.CLOSEPOLY]
    return PathPatch(MPath(verts, codes), **kw)


def _text(ax, chars, text, x=0.0, space=None, colour="black"):
    """Set `text` from `chars` (by code) on one baseline; returns the end x."""
    for c in text:
        if c == " ":
            x += space
            continue
        out = build_outline(chars[ord(c)])
        ax.add_patch(_patch(out.polygons(24), x, fc=colour, ec="none"))
        x += out.advance
    return x


def _paint_image(ax, ch, res=4.0, colour=GREY):
    box = glyph_box(ch, res)
    ink = paint(ch, res, box).ink
    rgba = np.zeros((*ink.shape, 4))
    rgba[ink] = matplotlib.colors.to_rgba(colour, 0.55)
    ax.imshow(rgba, extent=(box[0] / res, box[2] / res, box[1] / res, box[3] / res),
              origin="upper", interpolation="nearest")  # fmt: skip


def _outline(ax, out, colour, lw=1.4, label=None):
    first = True
    for p in out.polygons(64):
        q = np.vstack([p, p[:1]])
        ax.plot(q[:, 0], q[:, 1], color=colour, lw=lw, label=label if first else None)
        first = False


def _diff_box(a, b, res=2.0, pad=12.0, pick="largest"):
    """Units box around where outlines `a` and `b` ink differently (the
    largest blob, or with pick="top" the highest), padded; None if they
    agree."""
    pa, pb = a.polygons(64), b.polygons(64)
    allp = np.vstack(pa + pb)
    x0, y0 = np.floor(allp.min(0) * res).astype(int) - 2
    x1, y1 = np.ceil(allp.max(0) * res).astype(int) + 2
    box = (int(x0), int(y0), int(x1), int(y1))
    d = (winding(pa, res, box) != 0) ^ (winding(pb, res, box) != 0)
    if not d.any():
        return None
    from scipy.ndimage import label

    lab, n = label(d)
    sizes = np.bincount(lab.ravel())[1:]
    if pick == "top":
        tops = [np.nonzero(lab == k)[0].min() for k in range(1, n + 1)]
        j, i = np.nonzero(lab == 1 + int(np.argmin(tops)))
    else:
        j, i = np.nonzero(lab == 1 + int(sizes.argmax()))
    xs = (box[0] + i) / res
    ys = (box[3] - j) / res
    cx, cy = xs.mean(), ys.mean()
    half = max(np.ptp(xs), np.ptp(ys)) / 2 + pad
    return cx - half, cx + half, cy - half, cy + half


def tight(a, b, res=2.0) -> float:
    """Boundary distance in units between two outlines."""
    from tools.check.compare import boundary_distance

    pa, pb = a.polygons(64), b.polygons(64)
    allp = np.vstack(pa + pb)
    x0, y0 = np.floor(allp.min(0) * res).astype(int) - 2
    x1, y1 = np.ceil(allp.max(0) * res).astype(int) + 2
    box = (int(x0), int(y0), int(x1), int(y1))
    return boundary_distance(winding(pa, res, box) != 0, winding(pb, res, box) != 0, res)


def _grid(key, omit=KNUTH, wdth=100):
    return np.array([[params_at(Location(w, wdth, s, 0), omit).values[key] * UPM for w in W] for s in S])


def _heat(ax, z, title, levels=(0.0,), cmap="RdBu", fmt="%g"):
    lim = max(abs(z.min()), abs(z.max()))
    im = ax.pcolormesh(W, S, z, cmap=cmap, vmin=-lim, vmax=lim, shading="auto")
    cs = ax.contour(W, S, z, levels=list(levels), colors="k", linewidths=1.2)
    ax.clabel(cs, fmt=fmt, fontsize=8)
    for name, loc in ANCHORS.items():
        if loc.slnt == 0:
            ax.plot(loc.wght, loc.opsz, "o", ms=3, color="k")
    ax.set_xlabel("wght")
    ax.set_ylabel("opsz")
    ax.set_title(title, fontsize=10)
    plt.colorbar(im, ax=ax, label="units (UPM 2000)")


def _save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return path


# --- 1. overshoot floor ------------------------------------------------------


def overshoot() -> Path:
    fig = plt.figure(figsize=(14, 5.4), layout="constrained")
    ax = fig.add_subplot(1, 3, 1)
    _heat(ax, _grid("o#"), "o# (overshoot), Knuth's extrapolation\nwdth 100; dots: Knuth's fonts",
          levels=(0.0, OVERSHOOT_FLOOR_UNITS))  # fmt: skip
    floored = chars_at(HEAVY)
    knuth = chars_at(HEAVY, omit=frozenset({OVERSHOOT_FLOOR}))
    default = chars_at(DEFAULT)
    o = ord("o")
    # what overshoot is: the o at the default against baseline and x-height
    ax = fig.add_subplot(1, 3, 2)
    out = build_outline(default[o])
    ax.add_patch(_patch(out.polygons(), fc="#222", ec="none"))
    h = params_at(DEFAULT).values["x_height#"] * UPM
    for y in (0, h):
        ax.axhline(y, color=RED, lw=0.8)
    ax.set_xlim(-40, out.advance + 40)
    ax.set_ylim(-120, h + 120)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_title("o at the default: o# = 44 u past\nbaseline and x-height (red)", fontsize=10)
    # the heavy corner's o at the baseline, Knuth's against the floor
    ax = fig.add_subplot(1, 3, 3)
    a, b = build_outline(floored[o]), build_outline(knuth[o])
    _outline(ax, b, RED, label="Knuth: o# = −4.7 u (o sits above the line)")
    _outline(ax, a, BLUE, label=f"floor: o# = {OVERSHOOT_FLOOR_UNITS:g} u")
    ax.axhline(0, color="k", lw=0.8)
    cx = a.advance / 2
    ax.set_xlim(cx - 60, cx + 60)
    ax.set_ylim(-25, 30)
    ax.set_aspect("equal")
    ax.legend(fontsize=8, loc="upper left")
    ax.set_title("o at wght 800 opsz 24: bottom of the bowl\n(black: baseline)", fontsize=10)
    fig.suptitle(f"Overshoot floor: o# held ≥ {OVERSHOOT_FLOOR_UNITS:g} unit; below 0, the d, u, fi and ffi serifs "
                 "lose a paint step\n(a change of under 3 u in shape, but the masters no longer share a structure)")  # fmt: skip
    return _save(fig, "review-overshoot.png")


# --- 2. watch list -----------------------------------------------------------

WATCH = {
    "apex_o#": "apex_o#: overshoot of pointed apexes (A, V, W)",
    "apex_corr#": "apex_corr#: flat width at A/V/W apexes",
    "width_adj#": "width_adj#: extra width of some capitals",
    "stem_corr#": "stem_corr#: small stem refinement",
}


def watch() -> Path:
    fig = plt.figure(figsize=(18, 9.5), layout="constrained")
    for k, key in enumerate(WATCH):
        ax = fig.add_subplot(2, 4, 1 + k)
        z = _grid(key)
        _heat(ax, z, f"{WATCH[key]}\nwdth 100; min {z.min():.1f}, max {z.max():.1f} u")
    rows = [
        (ANCHORS["cmr5"], "apex_corr#", "cmr5 (Knuth)"),
        (Location(300, 90, 5, 0), "apex_corr#", "wght 300 wdth 90 opsz 5"),
        (ANCHORS["cmr10"], "apex_o#", "cmr10 (Knuth)"),
        (HEAVY, "apex_o#", "wght 800 wdth 125 opsz 24"),
    ]
    for k, (loc, key, where) in enumerate(rows):
        ax = fig.add_subplot(2, 4, 5 + k)
        out = build_outline(chars_at(loc)[ord("A")])
        ax.add_patch(_patch(out.polygons(), fc="#222", ec="none"))
        pts = np.vstack(out.polygons())
        tx, ty = pts[pts[:, 1].argmax()]
        cap = params_at(loc).values["cap_height#"] * UPM
        ax.axhline(cap, color=RED, lw=1)
        ax.set_xlim(tx - 120, tx + 120)
        ax.set_ylim(cap - 200, cap + 100)
        ax.set_aspect("equal")
        ax.set_title(f"A's apex, {where}\n{key} {params_at(loc).values[key] * UPM:.1f} u; red: cap height",
                     fontsize=10)  # fmt: skip
    fig.suptitle("Parameters that go negative inside the axis box (not changed). Dots: Knuth's fonts")
    return _save(fig, "review-watch.png")


# --- 3. space ----------------------------------------------------------------


def knuth_space(loc: Location) -> float:
    """font_normal_space = 6u# + 2letter_fit# (roman.mf), in units."""
    v = params_at(loc).values
    return (6 * v["u#"] + 2 * v["letter_fit#"]) * UPM


def space() -> Path:
    fig = plt.figure(figsize=(16, 6.5))
    ax = fig.add_subplot(1, 3, 1)
    z = np.array([[knuth_space(Location(w, 100, s, 0)) for w in W] for s in S])
    im = ax.pcolormesh(W, S, z, cmap="viridis", shading="auto")
    cs = ax.contour(W, S, z, colors="w", linewidths=0.8)
    ax.clabel(cs, fmt="%.0f", fontsize=8)
    ax.set_xlabel("wght")
    ax.set_ylabel("opsz")
    ax.set_title("Knuth's space, 6u# + 2 letter_fit#\n(units, wdth 100; TeX also stretches/shrinks it)", fontsize=10)
    plt.colorbar(im, ax=ax)
    gs = fig.add_gridspec(4, 3)
    chars = chars_at(DEFAULT)
    k = knuth_space(DEFAULT)
    ends = []
    for r, (w, name) in enumerate([(400, "400 u (1/5 em)"), (500, "500 u (1/4 em, common in digital fonts)"),
                                   (k, f"Knuth's 6u# + 2 letter_fit#: {k:.0f} u (1/3 em)"),
                                   (800, "800 u (2/5 em)")]):  # fmt: skip
        ax = fig.add_subplot(gs[r, 1:])
        x = _text(ax, chars, "the quick brown fox", space=w)
        ends.append((ax, x))
        ax.set_ylim(-500, 1500)
        ax.set_aspect("equal")
        ax.set_axis_off()
        ax.set_title(f"wght 400 opsz 10: {name}", fontsize=10, loc="left")
    for ax, _ in ends:
        ax.set_xlim(-40, max(x for _, x in ends) + 40)
    fig.suptitle("The space glyph: Knuth's fonts have none (TeX makes interword glue from the space parameters)")
    return _save(fig, "review-space.png")


# --- 4. vertical metrics -----------------------------------------------------

# ufo2ft's defaults in the current build (no ascender/descender in the UFO):
# OS/2 typo 1600 / -400 / gap 400, win 2000 / 400, hhea 2000 / -400 / 0,
# read from the two-master build of Task 10b
DEFAULTS = {"typo/hhea ascender": 1600, "hhea/win ascent": 2000, "descender": -400, "x-height (OS/2)": 1000,
            "cap height (OS/2)": 1400}  # fmt: skip


def _spread(ys: list[float], gap: float) -> list[float]:
    """Label heights near `ys` at least `gap` apart (order kept)."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = [0.0] * len(ys)
    last = -1e9
    for i in order:
        last = max(ys[i], last + gap)
        out[i] = last
    return out


def metrics() -> Path:
    v = params_at(DEFAULT).values
    knuth = {
        "body_height#": v["body_height#"] * UPM,
        "asc_height#": v["asc_height#"] * UPM,
        "cap_height#": v["cap_height#"] * UPM,
        "x_height#": v["x_height#"] * UPM,
        "baseline": 0.0,
        "−desc_depth#": -v["desc_depth#"] * UPM,
    }
    chars = chars_at(DEFAULT)
    ys = []
    for ch in chars.values():
        polys = build_outline(ch).polygons(16)
        if polys:
            p = np.vstack(polys)
            ys.append((p[:, 1].min(), p[:, 1].max(), ch.name))
    lo = min(ys)
    hi = max(ys, key=lambda t: t[1])
    fig, ax = plt.subplots(figsize=(16, 8))
    x = _text(ax, chars, "Hxdgjy(fl)", space=650)
    lab = _spread(list(knuth.values()), 190)
    for (name, y), ly in zip(knuth.items(), lab):
        ax.axhline(y, color=BLUE, lw=1)
        ax.text(x + 150, ly, f"Knuth {name} {y:.0f}", color=BLUE, va="center", fontsize=10, bbox={"fc": "w", "ec": "none", "pad": 0.5})
    lab = _spread(list(DEFAULTS.values()), 190)
    for (name, y), ly in zip(DEFAULTS.items(), lab):
        ax.axhline(y, color=RED, lw=1, ls="--")
        ax.text(-150, ly, f"{name} {y}", color=RED, va="center", ha="right", fontsize=10, bbox={"fc": "w", "ec": "none", "pad": 0.5})
    for y, t in ((hi[1], f"tallest glyph ({hi[2]}) {hi[1]:.0f}"), (lo[0], f"deepest glyph ({lo[2]}) {lo[0]:.0f}")):
        ax.axhline(y, color="k", lw=0.7, ls=":")
        ax.text(x / 2, y + (25 if y > 0 else -25), t, fontsize=9, ha="center", va="bottom" if y > 0 else "top")
    ax.set_xlim(-3400, x + 3800)
    ax.set_ylim(-800, 2400)
    ax.set_aspect("equal")
    ax.set_yticks([])
    ax.set_xticks([])
    ax.set_title("Vertical metrics at wght 400 opsz 10. Blue: Knuth's parameters; red dashed: the build's current "
                 "defaults.\nTeX's line distance at 10 pt is 12 pt = 2400 u; hhea 2000 + 400 happens to give the same",
                 fontsize=11)  # fmt: skip
    return _save(fig, "review-metrics.png")


# --- 5. size -----------------------------------------------------------------


def _woff2_per_glyph() -> tuple[float, int, int]:
    """(bytes per glyph, glyphs, masters) of the two-master font, from size.md."""
    text = (EVID / "size.md").read_text()
    per = float(re.search(r"WOFF2, whole font \| (\d+) \| (\d+)", text).group(2))
    glyphs = int(re.search(r"(\d+) glyphs", text).group(1))
    masters = int(re.search(r"(\d+) masters", text).group(1))
    return per, glyphs, masters


ROUNDING = 42360 / 35684  # Task 10b: WOFF2 of the same font before and after (rounding.md)
BUDGET = 2500


def size() -> Path:
    per, glyphs, masters = _woff2_per_glyph()
    per_master = per / masters
    n = np.arange(1, 41)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    ax.plot(n, per_master * n, color=BLUE, label=f"estimate before the rounding fix ({per_master:.0f} B per master)")
    ax.plot(n, per_master * ROUNDING * n, color=RED,
            label=f"estimate with it (×{ROUNDING:.2f}: {per_master * ROUNDING:.0f} B per master)")  # fmt: skip
    ax.axhline(BUDGET, color="k", ls="--", lw=1)
    ax.text(1, BUDGET + 40, f"budget {BUDGET} B/glyph", fontsize=9)
    ax.axvline(21, color="#888", lw=1)
    ax.text(21.3, 300, "21 masters:\none per Knuth font", fontsize=9, color="#555")
    ax.plot([masters], [per], "o", color=BLUE)
    ax.plot([masters], [per * ROUNDING], "o", color=RED)
    ax.annotate(f"measured: {masters} masters, {per:.0f} → {per * ROUNDING:.0f} B/glyph", (masters, per * ROUNDING),
                xytext=(6, 900), arrowprops={"arrowstyle": "->"}, fontsize=9)  # fmt: skip
    for f, c in ((1, BLUE), (ROUNDING, RED)):
        ax.annotate(f"{per_master * f * 21:.0f}", (21, per_master * f * 21), xytext=(23, per_master * f * 21 - 150),
                    fontsize=9, color=c, arrowprops={"arrowstyle": "->", "color": c})  # fmt: skip
    ax.set_xlabel("masters (each a full copy of every glyph's deltas)")
    ax.set_ylabel("WOFF2 bytes per glyph")
    ax.set_xlim(0, 40)
    ax.set_ylim(0, 6000)
    ax.legend(loc="upper left", fontsize=9)
    ax.set_title("File size: linear estimate from the measured two-master font. The placement run gives the real number",
                 fontsize=10)  # fmt: skip
    return _save(fig, "review-size.png")


# --- 6. reference gaps -------------------------------------------------------


def _gap_panel(ax, font, glyph_code, title):
    from tools.check.compare import LOOSE_RES, _loose_images, loose_limit, reference_gap_spot

    loc = ANCHORS[font]
    ch = chars_at(loc)[glyph_code]
    gf, _ = reference_at(loc)
    gfc = gf.chars[glyph_code]
    out = build_outline(ch)
    mf, logged, img = _loose_images(ch, out, gfc)
    ref_loose, (sx, sy), side = reference_gap_spot(ch, out, gfc)
    polys = out.polygons()
    from tools.check.compare import _loose_box

    box = _loose_box(ch, polys, gfc)
    rgba = np.zeros((*mf.shape, 4))
    rgba[mf] = (0.55, 0.55, 0.55, 0.8)
    ext = (box[0] / LOOSE_RES, box[2] / LOOSE_RES, box[1] / LOOSE_RES, box[3] / LOOSE_RES)
    ax.imshow(rgba, extent=ext, origin="upper", interpolation="nearest")
    ax.contour(np.linspace(ext[0] + 0.5, ext[1] - 0.5, logged.shape[1]),
               np.linspace(ext[3] - 0.5, ext[2] + 0.5, logged.shape[0]),
               logged.astype(float), levels=[0.5], colors=[RED], linewidths=1.4)  # fmt: skip
    ax.contour(np.linspace(ext[0] + 0.5, ext[1] - 0.5, img.shape[1]),
               np.linspace(ext[3] - 0.5, ext[2] + 0.5, img.shape[0]),
               img.astype(float), levels=[0.5], colors=[BLUE], linewidths=1.2, linestyles="--")  # fmt: skip
    r = 40
    ax.set_xlim(sx - r, sx + r)
    ax.set_ylim(sy - r, sy + r)
    ax.add_patch(plt.Circle((sx, sy), ref_loose, fill=False, color="#e67e22", lw=1.5))
    ax.set_aspect("equal")
    ax.set_title(f"{title}\nref_loose {ref_loose:.2f} u ({side}); limit {loose_limit(ref_loose):.2f}", fontsize=10)


def gaps() -> Path:
    fig, axes = plt.subplots(1, 3, figsize=(16, 6))
    _gap_panel(axes[0], "cmr12", ord("B"), "cmr12 B")
    _gap_panel(axes[1], "cmbx5", ord("W"), "cmbx5 W")
    _gap_panel(axes[2], "cmbx5", ord("A"), "cmbx5 A")
    from matplotlib.lines import Line2D

    axes[0].legend(handles=[Rectangle((0, 0), 1, 1, fc="#8c8c8c"), Line2D([], [], color=RED),
                            Line2D([], [], color=BLUE, ls="--"), Line2D([], [], color="#e67e22")],  # fmt: skip
                   labels=["METAFONT's pixels (Knuth's GF, 2000 px/em)", "MetaPost's paint (our reference)",
                           "our outline (dashed)", "the gap at its worst spot"], fontsize=8, loc="lower left")  # fmt: skip
    fig.suptitle("Reference gaps: where Knuth's own two renderings disagree by more than 6 units (80 × 80-unit crops)")
    return _save(fig, "review-gaps.png")


# --- 7. cut corners ----------------------------------------------------------

FL = 0o15


def _no_corner_build(ch, plan):
    """ch built with the plan, but every cut keeping no corner sharp: the
    default's own choice in fl (it passes none). The engine itself cannot be
    told that: a planned corner off a master's cut falls back to the master's
    own (negative.apply_cut), so the alternative is made here by giving every
    cut probe no joints."""
    from dataclasses import replace

    import tools.geom.engine as engine

    orig = engine.apply_cut

    def none(piece, probe, cutter, n, enter, leave, stretch, joints):
        return orig(piece, replace(probe, joints=[]), cutter, n, enter, leave, stretch, [])

    engine.apply_cut = none
    try:
        return build_outline(ch, plan=plan)
    finally:
        engine.apply_cut = orig


def corners() -> Path:
    from tools.check.compare import tight_distance
    from tools.geom.plan import make_plan
    from tools.space.branches import forced_for

    best = None
    for wdth in (90, 125):
        slant = Location(300, wdth, 5, -12)
        chs = [chars_at(loc, forced=forced_for(loc))[FL] for loc in (DEFAULT, slant)]
        plan = make_plan(chs)
        majority = build_outline(chs[1], plan=plan)
        dflt = _no_corner_build(chs[1], plan)
        d = tight_distance(chs[1], dflt)
        if best is None or d > best[0]:
            best = (d, slant, chs[1], majority, dflt, tight_distance(chs[1], majority))
    d, slant, ch, majority, dflt, dm = best
    fig, axes = plt.subplots(1, 2, figsize=(13, 6.5))
    for ax, zoom in zip(axes, (False, True)):
        _paint_image(ax, ch)
        _outline(ax, dflt, RED, label=f"the default's corner (none): {d:.1f} u off")
        _outline(ax, majority, BLUE, label=f"majority corner (shipped): {dm:.1f} u off")
        ax.set_aspect("equal")
        if zoom:
            box = _diff_box(majority, dflt, pad=25)
            ax.set_xlim(box[0], box[1])
            ax.set_ylim(box[2], box[3])
            ax.set_title("close-up", fontsize=10)
        else:
            ax.legend(fontsize=9, loc="lower right")
            ax.set_title(f"fl at wght {slant.wght:g} wdth {slant.wdth:g} opsz {slant.opsz:g} slnt {slant.slnt:g}; "
                         "grey: Knuth's paint", fontsize=10)  # fmt: skip
    fig.suptitle("cut_corners: which corner a cut keeps sharp, decided once for all masters")
    return _save(fig, "review-corners.png")


# --- 8. UPM ------------------------------------------------------------------


def upm() -> Path:
    text = (EVID / "upm.md").read_text()

    def row(name):
        m = re.search(rf"\| {re.escape(name)} \| ([^|]+)\| ([^|]+)\| ([^|]+)\|", text)
        return [float(x) for x in m.groups()]

    woff = row("woff2 per glyph (bytes)")
    mean = row("mean distance (2000 units)")
    over = row("glyph comparisons over 2 units")
    labels = ["UPM 2000", "UPM 1000", "UPM 1000,\nfiner conversion"]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))
    for ax, vals, title in zip(axes, (woff, mean, over), ("WOFF2 bytes per glyph", "mean error (units of 2000)",
                                                           "glyph checks over 2 units (of 256)")):  # fmt: skip
        bars = ax.bar(labels, vals, color=[BLUE, RED, "#e67e22"])
        ax.bar_label(bars, fmt="%g")
        ax.set_title(title, fontsize=10)
    fig.suptitle("UPM 1000 vs 2000 on the two-master font (upm.md, measured before the rounding fix)")
    return _save(fig, "review-upm.png")


# --- 1b, 2b. the overshoot and the apex across weights -------------------------

WEIGHTS = (300, 400, 500, 600, 700, 800)
OPSZ = (24, 10)
FIG_WORKERS = 6  # the placement run uses 12 cores


def floored_chars(loc: Location, key: str) -> dict:
    """chars_at(loc) with Knuth's parameter `key` held at least 0, for this
    figure only (not a register deviation): params_at is patched in the
    generator for the one call. A pool worker."""
    import tools.space.generate as gen
    from tools.space.params import Params

    orig = gen.params_at

    def floored(loc, omit=frozenset()):
        p = orig(loc, omit)
        values = dict(p.values)
        values[key] = max(values[key], 0.0)
        return Params(values, p.design_size)

    gen.params_at = floored
    try:
        return gen.chars_at(loc)
    finally:
        gen.params_at = orig


def _locs() -> list[Location]:
    return [Location(w, 100, s, 0) for s in OPSZ for w in WEIGHTS]


def _warm_weights() -> None:
    from tools.space.pool import warm

    jobs = [(chars_at, _locs(), {}), (chars_at, _locs(), {"omit": frozenset({OVERSHOOT_FLOOR})}),
            (chars_at, _locs(), {"omit": frozenset({APEX_FLOOR})}),
            (floored_chars, [APEX_CORR_LOC], {"key": "apex_corr#"}),
            (floored_chars, [WIDTH_ADJ_LOC], {"key": "width_adj#"}),
            (chars_at, [APEX_CORR_LOC, WIDTH_ADJ_LOC], {})]  # fmt: skip
    for fn, locs, kw in jobs:
        for loc, r in warm(fn, locs, FIG_WORKERS, quiet=True, **kw).items():
            if not r.ok:
                print(f"{fn.__name__} {loc} {kw}: {r.error}", file=sys.stderr)


def _extent(out) -> tuple[float, float, float, float]:
    p = np.vstack(out.polygons(64))
    return p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()


def _union(ax, out, colour, xlim, ylim, res=8.0, lw=1.4):
    """The outline's ink boundary (all its pieces as one shape, no seams)
    inside the window, traced on a raster at `res` px per unit."""
    box = (int(np.floor(xlim[0] * res)), int(np.floor(ylim[0] * res)),
           int(np.ceil(xlim[1] * res)), int(np.ceil(ylim[1] * res)))  # fmt: skip
    img = winding(out.polygons(64), res, box) != 0
    xs = (box[0] + np.arange(img.shape[1]) + 0.5) / res
    ys = (box[3] - np.arange(img.shape[0]) - 0.5) / res
    ax.contour(xs, ys, img.astype(float), levels=[0.5], colors=[colour], linewidths=lw)


def _closeup(ax, a, b, x0, y_line, above: bool, width=150, depth=40, ylim=None):
    """Overlay outlines a (blue, with the floor) and b (red, without) around
    (x0, y_line), the line in black."""
    xlim = (x0 - width / 2, x0 + width / 2)
    ylim = ylim or (y_line - (12 if above else depth), y_line + (depth if above else 12))
    _union(ax, b, RED, xlim, ylim, lw=1.8)
    _union(ax, a, BLUE, xlim, ylim, lw=1.1)
    ax.axhline(y_line, color="k", lw=0.8)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.tick_params(labelsize=7)


def _weights_figure(rows, title, name):
    """rows: (label, draw(ax, loc)) per row; columns WEIGHTS; one block of rows
    per opsz."""
    n = len(rows) * len(OPSZ)
    fig, axes = plt.subplots(n, len(WEIGHTS), figsize=(3.1 * len(WEIGHTS), 2.25 * n), layout="constrained")
    for i, s in enumerate(OPSZ):
        for r, (label, draw) in enumerate(rows):
            for j, w in enumerate(WEIGHTS):
                ax = axes[i * len(rows) + r][j]
                draw(ax, Location(w, 100, s, 0))
                if j == 0:
                    ax.set_ylabel(f"opsz {s}\n{label}", fontsize=9)
    fig.suptitle(title, fontsize=12)
    return _save(fig, name)


def overshoot_weights() -> Path:
    """The o and O at each weight, with the 1-unit floor (blue) and without
    (red), at opsz 24 and 10, with the overshoot measured on each outline."""
    _warm_weights()

    def pair(loc):
        return chars_at(loc), chars_at(loc, omit=frozenset({OVERSHOOT_FLOOR}))

    def whole(ax, loc):
        f, _ = pair(loc)
        x = _text(ax, f, "oO", space=0)
        v = params_at(loc).values
        for y in (0, v["x_height#"] * UPM, v["cap_height#"] * UPM):
            ax.axhline(y, color=GREY, lw=0.6)
        ax.set_xlim(-30, x + 30)
        ax.set_ylim(-120, 1520)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        k = params_at(loc, frozenset({OVERSHOOT_FLOOR})).values["o#"] * UPM
        f_ = params_at(loc).values["o#"] * UPM
        ax.set_title(f"wght {loc.wght:g}: o# {k:.1f} u" + (f" → {f_:.1f} with floor" if f_ != k else ""),
                     fontsize=9, color=RED if f_ != k else "k")  # fmt: skip

    def bottom(ax, loc):
        f, k = pair(loc)
        a, b = build_outline(f[ord("o")]), build_outline(k[ord("o")])
        x0, x1, ya, _ = _extent(a)
        yb = _extent(b)[2]
        _closeup(ax, a, b, (x0 + x1) / 2, 0, above=False)
        ax.set_title(f"o below baseline: {-yb:.1f} u" + (f" → {-ya:.1f}" if abs(ya - yb) > 0.05 else ""), fontsize=8)

    def top(ax, loc):
        f, k = pair(loc)
        a, b = build_outline(f[ord("O")]), build_outline(k[ord("O")])
        cap = params_at(loc).values["cap_height#"] * UPM
        x0, x1, _, ya = _extent(a)
        yb = _extent(b)[3]
        _closeup(ax, a, b, (x0 + x1) / 2, cap, above=True)
        ax.set_title(f"O above cap height: {yb - cap:.1f} u" + (f" → {ya - cap:.1f}" if abs(ya - yb) > 0.05 else ""),
                     fontsize=8)  # fmt: skip

    return _weights_figure(
        [("o and O", whole), ("o's bottom", bottom), ("O's top", top)],
        "Overshoot across weights (wdth 100). Red: Knuth's extrapolation (no floor); blue: o# held ≥ 1 unit "
        "(identical, hidden, wherever o# is already above 1).\nTop rows: the shipped glyphs, grey lines at "
        "baseline, x-height and cap height. Close-ups: black line; numbers measured on the outlines, "
        "no floor → with floor",
        "review-overshoot-weights.png",
    )


# least in the box as reviewed (wdth 90-125; 80-135 since Jon, 2026-12-29):
# the figures stay those Jon saw
APEX_CORR_LOC = Location(300, 90, 5, 0)  # apex_corr# least
WIDTH_ADJ_LOC = Location(300, 125, 5, 0)  # width_adj# least


def apex_weights() -> Path:
    """The A's apex and the V's vertex at each weight, with apex_o# as Knuth
    extrapolates it (red) and held at 0 (blue); then apex_corr# and width_adj#
    at their least, against the same held at 0."""
    _warm_weights()

    knuth = frozenset({APEX_FLOOR})

    def pair(loc):
        return chars_at(loc), chars_at(loc, omit=knuth)

    def whole(ax, loc):
        f, _ = pair(loc)
        x = _text(ax, f, "AVW", space=0)
        ax.axhline(0, color=GREY, lw=0.6)
        ax.axhline(params_at(loc).values["cap_height#"] * UPM, color=GREY, lw=0.6)
        ax.set_xlim(-30, x + 30)
        ax.set_ylim(-120, 1520)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        k = params_at(loc, knuth).values["apex_o#"] * UPM
        ax.set_title(f"wght {loc.wght:g}: apex_o# {k:.1f} u" + (" → 0 with floor" if k < 0 else ""),
                     fontsize=9, color=RED if k < 0 else "k")  # fmt: skip

    def apex(ax, loc):
        f, k = pair(loc)
        a, b = build_outline(f[ord("A")]), build_outline(k[ord("A")])
        cap = params_at(loc).values["cap_height#"] * UPM
        pa = np.vstack(a.polygons())
        x0 = pa[pa[:, 1].argmax(), 0]
        ya, yb = _extent(a)[3], _extent(b)[3]
        _closeup(ax, a, b, x0, cap, above=True, width=220, ylim=(cap - 40, cap + 60))
        ax.set_title(f"A's apex vs cap height: {yb - cap:+.1f} u" + (f" → {ya - cap:+.1f}" if abs(ya - yb) > 0.05 else ""),
                     fontsize=8)  # fmt: skip

    def vertex(ax, loc):
        f, k = pair(loc)
        a, b = build_outline(f[ord("V")]), build_outline(k[ord("V")])
        pa = np.vstack(a.polygons())
        x0 = pa[pa[:, 1].argmin(), 0]
        ya, yb = _extent(a)[2], _extent(b)[2]
        _closeup(ax, a, b, x0, 0, above=False, width=220, ylim=(-60, 40))
        ax.set_title(f"V's vertex vs baseline: {yb:+.1f} u" + (f" → {ya:+.1f}" if abs(ya - yb) > 0.05 else ""),
                     fontsize=8)  # fmt: skip

    main = _weights_figure(
        [("A V W", whole), ("A's apex", apex), ("V's vertex", vertex)],
        "Apex overshoot across weights (wdth 100). Red: Knuth's extrapolation; blue: apex_o# held ≥ 0 "
        "(figure only, not in the register).\nTop rows: the glyphs with the floor, grey lines at baseline and cap height. Close-ups: black line; "
        "numbers measured on the outlines, no floor → with floor",
        "review-apex-weights.png",
    )
    # apex_corr# and width_adj# where each is least, against the same held at 0
    fig, axes = plt.subplots(1, 2, figsize=(16, 5), layout="constrained", width_ratios=(1, 2.4))
    ax = axes[0]
    loc = APEX_CORR_LOC
    a, b = build_outline(floored_chars(loc, "apex_corr#")[ord("A")]), build_outline(chars_at(loc)[ord("A")])
    cap = params_at(loc).values["cap_height#"] * UPM
    pa = np.vstack(b.polygons())
    _closeup(ax, a, b, pa[pa[:, 1].argmax(), 0], cap, above=True, width=300, ylim=(cap - 220, cap + 90))
    ax.set_title(f"A at wght 300 wdth 90 opsz 5: apex_corr# "
                 f"{params_at(loc).values['apex_corr#'] * UPM:.1f} u (red) vs 0 (blue)", fontsize=10)  # fmt: skip
    ax = axes[1]
    loc = WIDTH_ADJ_LOC
    text = "EHMNOT"
    rows = ((chars_at(loc), 0, "Knuth: width_adj# {:.1f} u".format(params_at(loc).values["width_adj#"] * UPM), RED),
            (floored_chars(loc, "width_adj#"), -2100, "held at 0", BLUE))  # fmt: skip
    xmax = 0.0
    for chars, y0, label, colour in rows:
        x = 0.0
        for c in text:
            out = build_outline(chars[ord(c)])
            ax.add_patch(_patch(out.polygons(24), x, y0, fc="black", ec="none"))
            ax.plot([x + 8, x + out.advance - 8], [y0 - 120] * 2, color=colour, lw=3, solid_capstyle="butt")
            ax.text(x + out.advance / 2, y0 - 170, f"{out.advance:.0f}", ha="center", va="top", fontsize=9, color=colour)
            x += out.advance
        ax.text(0, y0 + 1500, f"{label}: total {x:.0f}", fontsize=10, color=colour)
        xmax = max(xmax, x)
    ax.set_xlim(-30, xmax + 30)
    ax.set_ylim(-2500, 1700)
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title("width_adj# at wght 300 wdth 125 opsz 5: E F L O Q T get wider, H M N U narrower (advances in units)",
                 fontsize=10)  # fmt: skip
    fig.suptitle("apex_corr# and width_adj# where each is least in the axis box")
    _save(fig, "review-apex-others.png")
    return main


def warm_all(workers: int = 8) -> None:
    """Generate every location the figures read, in parallel (pool.warm)."""
    from tools.space.branches import forced_for
    from tools.space.pool import warm

    jobs = [(chars_at, [DEFAULT, HEAVY, ANCHORS["cmr5"], Location(300, 90, 5, 0), ANCHORS["cmr10"],
                        ANCHORS["cmr12"], ANCHORS["cmbx5"]], {}),
            (chars_at, [HEAVY], {"omit": frozenset({OVERSHOOT_FLOOR})}),
            (reference_at, [ANCHORS["cmr12"], ANCHORS["cmbx5"]], {})]  # fmt: skip
    jobs += [(chars_at, [loc], {"forced": forced_for(loc)})
             for loc in (DEFAULT, Location(300, 90, 5, -12), Location(300, 125, 5, -12))]  # fmt: skip
    for fn, locs, kw in jobs:
        for loc, r in warm(fn, locs, workers, **kw).items():
            if not r.ok:
                print(f"{fn.__name__} {loc}: {r.error}", file=sys.stderr)


FIGURES = {f.__name__: f for f in (overshoot, watch, space, metrics, size, gaps, corners, upm, overshoot_weights,
                                   apex_weights)}


def main() -> int:
    if sys.argv[1:] == ["warm"]:
        warm_all()
        return 0
    names = sys.argv[1:] or list(FIGURES)
    bad = [n for n in names if n not in FIGURES]
    if bad:
        print(f"unknown: {bad}; choose from {list(FIGURES)}", file=sys.stderr)
        return 2
    for n in names:
        print(FIGURES[n]())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
