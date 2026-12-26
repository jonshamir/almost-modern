"""Figures for two Phase 2 decisions (2026-12-26): the light end of the
weight axis, where Knuth's programs stop with "bad pos", and the y's bulb,
whose source path loses a knot in small bold sizes.

python -m tools.space.decision_figures  ->  notes/evidence/phase2/decisions/
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

from tools.geom.bezier import knots_to_segs  # noqa: E402
from tools.geom.engine import build_outline, units_per_px  # noqa: E402
from tools.mfrun.run import run_mp  # noqa: E402
from tools.space.axes import Location, params_at  # noqa: E402
from tools.space.generate import GenerationError, chars_at  # noqa: E402
from tools.space.params import driver_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notes" / "evidence" / "phase2" / "decisions"
TEXT = "JUMP Hamburg 1234"
WEIGHTS = [300, 325, 350, 400]
SIZES = [5, 6, 8, 10, 24]
Y_SIZES = [5, 5.5, 6, 6.5, 7, 8, 10]


def _fill(ax, outlines, x0=0.0, colour="black"):
    verts, codes = [], []
    for o in outlines:
        for poly in o:
            p = np.asarray(poly) + [x0, 0]
            verts += [*p, p[0]]
            codes += [MPath.MOVETO] + [MPath.LINETO] * (len(p) - 1) + [MPath.CLOSEPOLY]
    if verts:
        ax.add_patch(PathPatch(MPath(verts, codes), fc=colour, ec="none"))


def failing_glyphs(loc: Location) -> list[str]:
    """Characters whose program stops with "bad pos" at `loc`, and the line."""
    d = Path(tempfile.mkdtemp())
    (d / "almprobe.mf").write_text(driver_text(params_at(loc), "overlay"))
    run_mp("almprobe", d, search=[d])
    log = (d / "almprobe.log").read_text(errors="replace")
    found, last = [], None
    for tok in re.finditer(r"\[(\d+)\]|! bad pos\.|^l\.\d+ (.*)$", log, re.M):
        if tok.group(1):
            last = int(tok.group(1))
        elif tok.group(0).startswith("!"):
            code = (last or 0) + 1
            found.append(code)
    return sorted({chr(c) if 32 < c < 127 else f"#{c}" for c in found})


def light_end() -> Path:
    fig, axes = plt.subplots(
        len(WEIGHTS), len(SIZES), figsize=(4.2 * len(SIZES), 1.5 * len(WEIGHTS) + 1)
    )
    for i, w in enumerate(WEIGHTS):
        for j, s in enumerate(SIZES):
            ax = axes[i][j]
            ax.set_axis_off()
            ax.set_aspect("equal")
            loc = Location(w, 100, s, 0)
            title = f"wght {w}, opsz {s}"
            try:
                chars = chars_at(loc)
            except GenerationError:
                bad = failing_glyphs(loc)
                ax.text(0.5, 0.5, f"{title}\nMetaPost stops: bad pos\nin {' '.join(bad)}",
                        ha="center", va="center", color="#c0392b", fontsize=11,
                        transform=ax.transAxes)  # fmt: skip
                continue
            x = 0.0
            space = 6 * params_at(loc).values["u#"] * 2000
            for c in TEXT:
                if c == " ":
                    x += space
                    continue
                out = build_outline(chars[ord(c)])
                _fill(ax, [out.polygons(24)], x)
                x += out.advance
            ax.set_xlim(-50, x + 50)
            ax.set_ylim(-500, 1600)
            ax.set_title(title, fontsize=11, color="#555")
    fig.suptitle(
        "Light end: every size drawn at the same em. Red = Knuth's own check stops the program "
        "(a stroke narrower than the pen drawing it)",
        fontsize=13,
    )
    fig.tight_layout()
    path = OUT / "light-end.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def _item_knots(ch):
    scale = units_per_px(ch)
    return [
        (it, knots_to_segs(it.knots, it.cyclic, scale)) for it in ch.items if it.knots
    ]


def y_bulb() -> Path:
    locs = [Location(700, 100, s, 0) for s in Y_SIZES]
    chars = [chars_at(loc)[ord("y")] for loc in locs]
    counts = [[len(it.knots) for it in ch.items] for ch in chars]
    ref = counts[-1]
    # the item whose knot count changes between sizes
    changing = {
        k for c in counts for k, (a, b) in enumerate(zip(c, ref)) if a != b
    } if all(len(c) == len(ref) for c in counts) else set()
    fig, axes = plt.subplots(2, len(locs), figsize=(3.0 * len(locs), 7.5))
    for j, (loc, ch) in enumerate(zip(locs, chars)):
        out = build_outline(ch)
        items = _item_knots(ch)
        for row, zoom in ((0, False), (1, True)):
            ax = axes[row][j]
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            _fill(ax, [out.polygons(48)], colour="#d0d0d0")
            for k, (it, segs) in enumerate(items):
                hot = k in changing
                pts = [s[0] for s in segs] + ([segs[-1][3]] if len(segs) else [])
                for s in segs:
                    t = np.linspace(0, 1, 30)[:, None]
                    b = ((1 - t) ** 3 * s[0] + 3 * (1 - t) ** 2 * t * s[1]
                         + 3 * (1 - t) * t ** 2 * s[2] + t ** 3 * s[3])  # fmt: skip
                    ax.plot(b[:, 0], b[:, 1], color="#c0392b" if hot else "#7f8c8d",
                            lw=1.6 if hot else 0.6)  # fmt: skip
                if hot:
                    p = np.array(pts)
                    ax.plot(p[:, 0], p[:, 1], "o", color="#c0392b", ms=5)
                    if zoom:
                        cx, cy = p.mean(axis=0)
                        r = max(60.0, np.ptp(p, axis=0).max() * 0.9)
                        ax.set_xlim(cx - r, cx + r)
                        ax.set_ylim(cy - r, cy + r)
                        ax.set_title(f"{len(it.knots)} knots", fontsize=12,
                                     color="#c0392b")  # fmt: skip
            if not zoom:
                ax.set_title(f"opsz {loc.opsz:g}", fontsize=12)
                ax.set_xlim(-50, out.advance + 50)
                ax.set_ylim(-600, 1100)
    fig.suptitle(
        "The y at wght 700 (bold, not extended): red = the bulb's source path, with its knots. "
        "Below about 6.5 pt Knuth's path has one knot fewer, so the outlines can't blend",
        fontsize=12,
    )
    fig.tight_layout()
    path = OUT / "y-bulb.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for f in (light_end, y_bulb):
        print(f())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
