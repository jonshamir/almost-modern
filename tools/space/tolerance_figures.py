"""What a boundary distance looks like: a variable font against Knuth.

    python -m tools.space.tolerance_figures FONT.ttf [--workers N] [--out DIR]
        -> DIR/tolerance-glyphs.png   one glyph per distance (5 to 150 units),
                                      large and at text size
        -> DIR/tolerance-text.png     a line of text at points whose median
                                      glyph distance is about 10, 25 and 70

Distances are measure.py's (the instance's boundary against direct
generation's paint, units at UPM 2000) at the non-anchor test points of
tools.space.place.test_points. Grey is Knuth (direct generation), red the
variable font's outline.
"""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path

import numpy as np

from tools.check.raster import glyph_box, paint, winding
from tools.space.glyph_failures import gather
from tools.space.measure import chars_at, forced_for, glyph_identity, instance

OUT = Path("notes/evidence/phase2/decisions")
TARGETS = (5, 10, 20, 40, 70, 150)
LETTERS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
WORD = "Hamburgefonstiv"
UPM = 2000


def _where(loc) -> str:
    return f"wght {loc.wght:.0f} wdth {loc.wdth:.0f}\nopsz {loc.opsz:.1f} slnt {loc.slnt:.1f}"


def pick(per: dict, targets=TARGETS) -> list[tuple[float, str, object]]:
    """For each target, the letter whose distance is nearest it (log scale),
    each glyph used once."""
    used, out = set(), []
    for t in targets:
        best = None
        for g, v in per.items():
            if g not in LETTERS or g in used:
                continue
            for d, loc in v:
                if d <= 0:
                    continue
                score = abs(np.log(d / t))
                if best is None or score < best[0]:
                    best = (score, d, g, loc)
        if best:
            used.add(best[2])
            out.append(best[1:])
    return out


def _char(loc, name):
    for ch in chars_at(loc, forced=forced_for(loc)).values():
        if glyph_identity(ch.name)[0] == name:
            return ch
    raise KeyError(name)


def _images(ch, polys, res):
    box = glyph_box(ch, res)
    xs = np.concatenate([p[:, 0] for p in polys]) if polys else np.array([0.0])
    ys = np.concatenate([p[:, 1] for p in polys]) if polys else np.array([0.0])
    box = (
        min(box[0], int(np.floor(xs.min() * res)) - 2),
        min(box[1], int(np.floor(ys.min() * res)) - 2),
        max(box[2], int(np.ceil(xs.max() * res)) + 2),
        max(box[3], int(np.ceil(ys.max() * res)) + 2),
    )
    ref = paint(ch, res, box).ink > 0
    out = winding(polys, res, box) != 0
    return box, ref, out


def glyph_figure(ttf: Path, examples, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(examples)
    fig, axes = plt.subplots(2, n, figsize=(2.6 * n, 6.2), gridspec_kw={"height_ratios": [4, 1]})
    for i, (d, g, loc) in enumerate(examples):
        ch = _char(loc, g)
        polys = instance(ttf, loc)[g].polygons()
        box, ref, _ = _images(ch, polys, 2.0)
        ax = axes[0, i]
        ext = [box[0] / 2, box[2] / 2, box[1] / 2, box[3] / 2]
        ax.imshow(ref, origin="upper", extent=ext, cmap="Greys", vmin=0, vmax=2.2, interpolation="nearest")
        for p in polys:
            q = np.vstack([p, p[:1]])
            ax.plot(q[:, 0], q[:, 1], color="#c0392b", lw=0.9)
        ax.set_aspect("equal")
        ax.set_xticks([]), ax.set_yticks([])
        ax.set_title(f"{d:.0f} units\n{g}  ({d / UPM * 100:.1f}% of em)", fontsize=10)
        ax.set_xlabel(_where(loc), fontsize=7)
        # text size: 16 px per em, both rendered
        sm = 16 / UPM
        bx, r, o = _images(ch, polys, sm * 4)  # 4x supersample, then average
        r = _down(r, 4)
        o = _down(o, 4)
        gap = np.zeros((r.shape[0], 3))
        ax2 = axes[1, i]
        ax2.imshow(np.hstack([r, gap, o]), origin="upper", cmap="Greys", vmin=0, vmax=1, interpolation="nearest")
        ax2.set_xticks([]), ax2.set_yticks([])
        ax2.set_xlabel("Knuth | font, 16 px/em", fontsize=7)
    fig.suptitle(
        "What a distance looks like: grey = Knuth (direct generation), red = the variable font's outline. "
        "Tolerances: 2 (anchors), 20 (interior).",
        fontsize=10,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def _down(img: np.ndarray, k: int) -> np.ndarray:
    h, w = (img.shape[0] // k) * k, (img.shape[1] // k) * k
    return img[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def _line(ttf, loc, res):
    """The word rendered twice at `res` px/unit: Knuth's paint and the font."""
    glyphs = instance(ttf, loc)
    asc, desc = 1500, -500
    H = int((asc - desc) * res) + 4
    W = int(sum(glyphs[c].advance for c in WORD) * res) + 8
    ref, out = np.zeros((H, W)), np.zeros((H, W))
    x = 0.0
    for c in WORD:
        ch = _char(loc, c)
        polys = [p + [x, 0] for p in glyphs[c].polygons()]
        box = (int(np.floor(x * res)) - 40, int(desc * res), int(np.ceil((x + glyphs[c].advance) * res)) + 40, int(asc * res))
        r = paint(_shifted(ch, x), res, box).ink > 0
        o = winding(polys, res, box) != 0
        x0 = box[0] + 4
        for img, src in ((ref, r), (out, o)):
            sl = img[2 : 2 + src.shape[0], max(x0, 0) : x0 + src.shape[1]]
            sl[:] = np.maximum(sl, src[: sl.shape[0], (max(x0, 0) - x0) : (max(x0, 0) - x0) + sl.shape[1]])
        x += glyphs[c].advance
    return ref, out


def _shifted(ch, dx):
    """`ch` moved right by `dx` font units (its items are in its own pixels;
    pens are relative and stay)."""
    import copy

    c = copy.deepcopy(ch)
    d = dx * ch.px_per_em / UPM
    for it in c.items:
        it.knots = [tuple((x + d, y) for x, y in k) for k in it.knots]
    return c


def text_figure(ttf: Path, results, path: Path, targets=(10, 25, 70)) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    meds = [(statistics.median(r.distances.values()), r) for r in results if r.distances]
    rows = []
    for t in targets:
        m, r = min(meds, key=lambda x: abs(np.log(max(x[0], 0.1) / t)))
        rows.append((m, r))
    fig, axes = plt.subplots(len(rows), 1, figsize=(12, 2.6 * len(rows)))
    for ax, (m, r) in zip(np.atleast_1d(axes), rows):
        res = 0.06
        ref, out = _line(ttf, r.loc, res)
        rgb = np.ones(ref.shape + (3,))
        both = (ref > 0) & (out > 0)
        rgb[both] = (0.15, 0.15, 0.15)
        rgb[(ref > 0) & ~both] = (0.35, 0.55, 0.95)  # Knuth only
        rgb[(out > 0) & ~both] = (0.85, 0.25, 0.2)  # font only
        ax.imshow(rgb, origin="upper", interpolation="nearest")
        ax.set_xticks([]), ax.set_yticks([])
        ax.set_title(
            f"median glyph distance {m:.0f} units, worst {r.worst:.0f} ({r.worst_glyph}) at "
            f"wght {r.loc.wght:.0f} wdth {r.loc.wdth:.0f} opsz {r.loc.opsz:.1f} slnt {r.loc.slnt:.1f}",
            fontsize=9,
        )
    fig.suptitle("Overlay at 120 px/em: black = both, blue = Knuth only, red = font only", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ttf", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    results, per = gather(a.ttf, a.workers)
    a.out.mkdir(parents=True, exist_ok=True)
    glyph_figure(a.ttf, pick(per), a.out / "tolerance-glyphs.png")
    text_figure(a.ttf, results, a.out / "tolerance-text.png")
    print(a.out / "tolerance-glyphs.png", a.out / "tolerance-text.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
