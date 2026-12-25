"""Figures for notes/phase2-pixel-constants.md, from a kept pixel_variants run.

    python -m tools.check.pixel_variants cmr5 cmr10 --keep RUNS
    python -m tools.check.pixel_figures RUNS cmr5 cmr10

Writes PNGs to notes/evidence/pixel-constants/.
"""

from __future__ import annotations

import argparse
import pickle
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from scipy.ndimage import binary_erosion, distance_transform_edt  # noqa: E402

from tools.check.compare import _cover_box  # noqa: E402
from tools.check.pixel_variants import EVIDENCE  # noqa: E402
from tools.check.raster import winding  # noqa: E402

RED, BLUE, GREY, GREEN = "#d1372b", "#2f6fd6", "#c4c4c4", "#2e9e5b"
plt.rcParams.update({"font.size": 10, "axes.titlesize": 10.5, "font.family": "DejaVu Sans"})


class _Unpickler(pickle.Unpickler):
    # pixel_variants run as a script pickles its rows as __main__.Row
    def find_class(self, module, name):
        if module in ("__main__", "__mp_main__"):
            module = "tools.check.pixel_variants"
        return super().find_class(module, name)


def load(runs: Path, font: str):
    with open(runs / font / "study.pkl", "rb") as fh:
        return _Unpickler(fh).load()


def draw_gf(ax, g):
    h, w = g.bitmap.shape
    img = np.zeros((h, w, 4))
    img[g.bitmap] = matplotlib.colors.to_rgba(GREY)
    ax.imshow(img, extent=(g.min_m, g.min_m + w, g.max_n + 1 - h, g.max_n + 1),
              interpolation="nearest", zorder=1)  # fmt: skip


def draw(ax, out, color, lw=1.0, z=3, fill=False):
    for p in out.polygons():
        q = np.vstack([p, p[:1]])
        if fill:
            ax.fill(q[:, 0], q[:, 1], color=color, lw=0, zorder=z)
        else:
            ax.plot(q[:, 0], q[:, 1], color=color, lw=lw, zorder=z)


def clean(ax, box=None):
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#cccccc")
    if box:
        ax.set_xlim(box[0], box[1])
        ax.set_ylim(box[2], box[3])


def worst_spot(a, b, res: float = 1.0) -> tuple[float, float, float]:
    """(distance, x, y): the boundary point of either outline furthest from
    the other's boundary."""
    pa, pb = a.polygons(), b.polygons()
    box = _cover_box(_cover_box((0, 0, 1, 1), pa, res), pb, res)
    ia, ib = winding(pa, res, box) != 0, winding(pb, res, box) != 0
    ea, eb = ia & ~binary_erosion(ia), ib & ~binary_erosion(ib)
    best = (0.0, 0.0, 0.0)
    for e, other in ((ea, eb), (eb, ea)):
        if not e.any() or not other.any():
            continue
        d = np.where(e, distance_transform_edt(~other), 0)
        j, i = np.unravel_index(int(d.argmax()), d.shape)
        if d[j, i] / res > best[0]:
            best = (d[j, i] / res, (box[0] + i + 0.5) / res, (box[3] - j - 0.5) / res)
    return best


def save(fig, name: str):
    fig.savefig(EVIDENCE / name, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", EVIDENCE / name)


def legend(fig):
    handles = [
        plt.Line2D([], [], color=RED, lw=2, label="Phase 1 (constants as Knuth wrote them, in MetaPost pixels)"),
        plt.Line2D([], [], color=BLUE, lw=2, label="constants removed (zero)"),
        Rectangle((0, 0), 1, 1, color=GREY, label="METAFONT at 2000 px/em"),
    ]  # fmt: skip
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False,
               bbox_to_anchor=(0.5, -0.04), fontsize=9)  # fmt: skip


def changed_grid(font: str, data, n: int = 12):
    """The n glyphs that move most: whole glyph above, worst spot below."""
    _, chars, outs, gf, rows = data
    top = sorted((r for r in rows if r.shift > 0.5), key=lambda r: -r.shift)[:n]
    cols = 6
    nrow = (len(top) + cols - 1) // cols
    fig, axs = plt.subplots(2 * nrow, cols, figsize=(2.3 * cols, 4.9 * nrow))
    axs = np.atleast_2d(axs)
    for i, r in enumerate(top):
        a, b = outs["base"][r.code], outs["zero"][r.code]
        whole, zoom = axs[2 * (i // cols), i % cols], axs[2 * (i // cols) + 1, i % cols]
        d, x, y = worst_spot(a, b)
        half = max(14, 2.2 * d)
        g = gf.chars.get(r.code)
        for ax, lw in ((whole, 0.7), (zoom, 1.8)):
            if g is not None:
                draw_gf(ax, g)
            draw(ax, a, RED, lw)
            draw(ax, b, BLUE, lw, z=4)
        clean(whole)
        whole.add_patch(Rectangle((x - half, y - half), 2 * half, 2 * half,
                                  fill=False, ec="black", lw=0.8, zorder=6))  # fmt: skip
        whole.set_title(f"{r.code} {r.name[:24]}\nmoves {r.shift:.1f} u")
        clean(zoom, (x - half, x + half, y - half, y + half))
        zoom.set_title(f"vs MF: {r.ref['base']:.1f} → {r.ref['zero']:.1f} u", fontsize=9)
    for ax in axs.flat[len(top) * 2 :]:
        ax.axis("off")
    for k in range(len(top), nrow * cols):
        axs[2 * (k // cols), k % cols].axis("off")
        axs[2 * (k // cols) + 1, k % cols].axis("off")
    legend(fig)
    fig.suptitle(f"{font}: the {len(top)} glyphs that move most when the constants go "
                 "(close-ups: 1 grey square = 1 font unit)", y=1.0)  # fmt: skip
    save(fig, f"{font}-changed.png")


def at_size(fonts: dict, text: str = "Bai!?j[]Bae"):
    """The same word, Phase 1 and zero, filled, at three display sizes."""
    sizes = [(14, "14 px/em (a phone's body text)"), (40, "40 px/em"), (160, "160 px/em")]
    fig, axs = plt.subplots(len(fonts) * 2, len(sizes),
                            figsize=(13, 1.25 * 2 * len(fonts) + 0.6),
                            gridspec_kw={"width_ratios": [1, 1, 1]})  # fmt: skip
    for fi, (font, data) in enumerate(fonts.items()):
        _, chars, outs, _, _ = data
        bycode = {ch.name: code for code, ch in chars["base"].items()}
        codes = [ord(c) if ord(c) in chars["base"] else bycode.get(c) for c in text]
        for vi, (v, label) in enumerate((("base", "Phase 1"), ("zero", "zero"))):
            for si, (px, title) in enumerate(sizes):
                ax = axs[fi * 2 + vi, si]
                fig2, ax2 = plt.subplots(figsize=(len(text) * 0.6, 1.6), dpi=100)
                x = 0.0
                for code in codes:
                    out = outs[v][code]
                    for p in out.polygons():
                        q = np.vstack([p, p[:1]]) + [x, 0]
                        ax2.fill(q[:, 0], q[:, 1], color="black", lw=0)
                    x += chars["base"][code].w * 2000 / chars["base"][code].px_per_em
                ax2.set_xlim(-50, x + 50)
                ax2.set_ylim(-600, 1600)
                ax2.set_aspect("equal")
                ax2.axis("off")
                fig2.subplots_adjust(0, 0, 1, 1)
                # render at px/em, then show enlarged with square pixels
                wpx = max(int(round((x + 100) * px / 2000)), 1)
                hpx = int(round(2200 * px / 2000))
                fig2.set_size_inches(wpx / 100, hpx / 100)
                fig2.canvas.draw()
                img = np.asarray(fig2.canvas.buffer_rgba())[..., :3]
                plt.close(fig2)
                ax.imshow(img, interpolation="nearest")
                ax.axis("off")
                if fi == 0 and vi == 0:
                    ax.set_title(title)
                if si == 0:
                    ax.text(-0.02, 0.5, f"{font}\n{label}", transform=ax.transAxes,
                            ha="right", va="center", fontsize=9)  # fmt: skip
    save(fig, "at-size.png")


def b_figure(data, font: str = "cmr5"):
    """Review item 2: why B's wedge moves so far. Filled shapes, stretched
    vertically so that the thin gap between the lobes shows."""
    _, chars, outs, gf, rows = data
    code, stretch = 66, 4
    a, z, s = (outs[v][code] for v in ("base", "zero", "scale"))
    d, x, y = worst_spot(a, z)
    g = gf.chars[code]
    r = next(r for r in rows if r.code == code)
    box = (x - 110, x + 60, y - 18, y + 18)
    fig = plt.figure(figsize=(15, 8.6))
    gs = fig.add_gridspec(2, 4, height_ratios=[1, 1.05], hspace=0.35)
    ax0 = fig.add_subplot(gs[0, 0])
    draw_gf(ax0, g)
    clean(ax0)
    ax0.add_patch(Rectangle((box[0], box[2]), box[1] - box[0], box[3] - box[2],
                            fill=False, ec=RED, lw=1.2, zorder=6))  # fmt: skip
    ax0.set_title(f"{font} B (METAFONT)\nred box: the close-ups")
    panels = [
        ("METAFONT at 2000 px/em\n(the reference)", None, "#555555"),
        (f"Phase 1: +.5 MetaPost px\n= +4 units of weight; {r.ref['base']:.0f} u off", a, RED),
        (f"zero: no extra weight\n{r.ref['zero']:.0f} u off", z, BLUE),
    ]
    tips = {}
    for i, (title, out, col) in enumerate(panels):
        ax = fig.add_subplot(gs[0, i + 1])
        if out is None:
            h, w = g.bitmap.shape
            ax.imshow(g.bitmap, cmap="Greys", vmin=0, vmax=1.6,
                      extent=(g.min_m, g.min_m + w, g.max_n + 1 - h, g.max_n + 1),
                      interpolation="nearest")  # fmt: skip
        else:
            draw(ax, out, col, fill=True)
        ax.set_xlim(box[0], box[1])
        ax.set_ylim(box[2], box[3])
        ax.set_aspect(stretch)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, color=col if out is not None else "black")
        tips[i] = ax
    # the reference tip on every close-up
    ref_tip = _gap_tip(g.bitmap.astype(bool), g.min_m, g.max_n, y)
    for ax in tips.values():
        ax.axvline(ref_tip, color="black", lw=1, ls="--", zorder=10)
    # the geometry
    ax = fig.add_subplot(gs[1, :2])
    half = np.radians(3.5)
    L, dlt = 40, 2.0
    def wedge(off):
        tip = off / np.sin(half)
        far = L + 10
        return np.array([[tip, 0], [far, (far - tip) * np.tan(half)], [far, -(far - tip) * np.tan(half)]])
    ax.add_patch(Rectangle((-5, -4), 60, 8, color=GREY, lw=0))
    ax.fill(*wedge(0).T, color="#f4c5c0", lw=0)
    ax.fill(*wedge(dlt).T, color="white", lw=0)
    ax.plot(*np.vstack([wedge(0), wedge(0)[:1]]).T, color="black", lw=1)
    t0, t1 = 0.0, dlt / np.sin(half)
    ax.annotate("", xy=(t1, -2.6), xytext=(t0, -2.6), arrowprops=dict(arrowstyle="->", color=RED, lw=1.5))
    ax.text((t0 + t1) / 2, -3.4, f"tip moves δ / sin(θ/2) ≈ {1 / np.sin(half):.0f} δ", ha="center", color=RED)
    ax.text(46, 3.3, "pink: ink added when each edge\nmoves δ into the gap", color=RED, ha="right", va="top")
    ax.text(-1, 0, "θ ≈ 7°", ha="right", va="center")
    ax.set_xlim(-8, 55)
    ax.set_ylim(-4, 4)
    ax.set_aspect(stretch)
    ax.axis("off")
    ax.set_title("why a little weight moves the tip a lot (stretched the same way)")
    ax = fig.add_subplot(gs[1, 2:])
    ax.axis("off")
    ax.text(0, 1, (
        "The gap between B's two lobes, where they meet the stem, closes at\n"
        "an angle of only about 7°. romanu.mf:47 gives the strokes there an\n"
        "extra half pixel of weight (middle_weight = .6vair + .5), so that on a\n"
        "printer the gap fills in cleanly.\n\n"
        "In METAFONT at 2000 px/em half a pixel is 0.5 units. In MetaPost it is\n"
        "4 units at 5 pt, so each edge moves 2 units into the gap and the tip\n"
        f"moves about 16 times that: {r.shift:.0f} units from the zero shape,\n"
        f"{r.ref['base']:.0f} from METAFONT.\n\n"
        f"Zero and scaled differ here by {r.zero_scale:.1f} units, the most of any\n"
        "glyph, for the same reason. Everywhere else they are within 2.3.\n\n"
        "Dashed line: METAFONT's tip."), va="top", fontsize=10.5, family="DejaVu Sans")
    fig.suptitle(f"{font} B: vertical scale ×{stretch} in the close-ups and the sketch", y=0.98)
    save(fig, f"{font}-B.png")


def _gap_tip(bitmap, min_m: int, max_n: int, y: float) -> float:
    """x of the leftmost white pixel of the gap on the row at y, to the right
    of the stem: where the wedge closes in the bitmap."""
    row = int(round(max_n - y))
    line = bitmap[row]
    ink = np.flatnonzero(line)
    # the gap is the white run after the stem that ends at the bowl's edge
    gaps = [i for i in range(ink[0], ink[-1]) if not line[i]]
    return min_m + (gaps[0] if gaps else ink[-1]) + 0.5

def gap_sheet(fonts: dict):
    """The audit's close-ups (notes/phase1-floor-ceiling.md §4), regenerated:
    every glyph whose Phase 1 shape is more than 6 units from METAFONT, an
    80-unit square around the worst spot, with the zero shape over it."""
    from tools.check.compare import reference_gap_spot

    tiles = []
    for font, (_, chars, outs, gf, rows) in fonts.items():
        for r in rows:
            if r.ref["base"] > 6.0 and r.code in gf.chars:
                tiles.append((font, r, chars, outs, gf))
    cols = 8
    nrow = max((len(tiles) + cols - 1) // cols, 1)
    fig, axs = plt.subplots(nrow, cols, figsize=(2.1 * cols, 2.45 * nrow))
    axs = np.atleast_2d(axs)
    for ax in axs.flat:
        ax.axis("off")
    for ax, (font, r, chars, outs, gf) in zip(axs.flat, tiles):
        ch, g = chars["base"][r.code], gf.chars[r.code]
        _, (x, y), _ = reference_gap_spot(ch, outs["base"][r.code], g)
        ax.axis("on")
        draw_gf(ax, g)
        draw(ax, outs["base"][r.code], RED, 1.4)
        draw(ax, outs["zero"][r.code], BLUE, 1.4, z=4)
        ax.add_patch(plt.Circle((x, y), 4, fill=False, ec="black", lw=0.8, zorder=6))
        clean(ax, (x - 40, x + 40, y - 40, y + 40))
        ax.set_title(f"{font} {r.code} {ch.name[11:] if ch.name.startswith('The letter') else ch.name[:16]}\n"
                     f"{r.ref['base']:.1f} → {r.ref['zero']:.1f} u", fontsize=8.5)  # fmt: skip
    legend(fig)
    fig.suptitle("Every Phase 1 glyph more than 6 units from METAFONT, at its worst spot "
                 "(80 × 80 units; circle = worst spot)", y=1.0)  # fmt: skip
    save(fig, "gaps.png")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("fonts", nargs="+")
    args = ap.parse_args(argv)
    data = {f: load(args.runs, f) for f in args.fonts}
    for f, d in data.items():
        changed_grid(f, d)
    at_size({f: data[f] for f in ("cmr5", "cmr10") if f in data} or data)
    gap_sheet(data)
    if "cmr5" in data:
        b_figure(data["cmr5"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
