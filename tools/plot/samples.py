"""Five sample charts in the drafting style, on the project's own numbers.

    PYTHONPATH=. python -m tools.plot.samples

Writes notes/evidence/plot-style/sample-*.png. The inputs are the fewer-points
spike's evidence files and the point-reduction build's font, read from their
worktrees; nothing is fitted or built here.
"""

from __future__ import annotations

import re
import statistics
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.path import Path as Outline

from tools.plot.style import d, plt

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notes" / "evidence" / "plot-style"
TREES = ROOT / ".claude" / "worktrees"
SPIKE = TREES / "fewer-points" / "notes" / "evidence" / "phase3" / "fewer-points"
SIZES = SPIKE / "size-estimates.md"
LADDER = SPIKE / "tolerance-ladder.md"
FONT = TREES / "point-reduction" / "build" / "place" / "current" / "ComputerPostmodern[wght,wdth,opsz,slnt].ttf"
SHEETS = 5
ARCH = 2  # which of the n's contours is the arch


def table(path: Path, heading: str) -> list[list[str]]:
    """The rows under a markdown heading's first table, without its header."""
    rows: list[list[str]] = []
    for line in path.read_text().split(heading, 1)[1].splitlines():
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip("|").split("|")])
        elif rows:
            break
    return rows[2:]


def number(cell: str) -> int:
    return int(re.match(r"[\d,]+", cell).group().replace(",", ""))


def sheet(width: float, height: float, left: float, right: float, top: float, bottom: float):
    """A figure with its margins in inches."""
    fig, ax = plt.subplots(figsize=(width, height))
    fig.subplots_adjust(left=left / width, right=1 - right / width, top=1 - top / height, bottom=bottom / height)
    return fig, ax


def finish(fig, name: str, number_: int, title: str, fields: dict[str, str]) -> Path:
    """The title block (the same size in inches on every sheet), border and file."""
    w, h = fig.get_size_inches()
    block_w, block_h, edge = 2.62, 0.6, 0.16
    d.title_block(fig, title, {**fields, "SHEET": f"{number_}/{SHEETS}"},
                  rect=(1 - (edge + block_w) / w, edge / h, block_w / w, block_h / h))
    d.border(fig)
    path = OUT / name
    fig.savefig(path)
    plt.close(fig)
    return path


def key(fig, ax, lines: list[str], y: float = 0.62) -> None:
    """The balloons' key, lower left, level with the title block. y is in inches."""
    w, h = fig.get_size_inches()
    for i, line in enumerate(lines):
        fig.text(ax.get_position().x0, (y - 0.16 * i) / h, f"{i + 1}  {line}", size=6, color=d.RED, va="center")


def legend(ax) -> None:
    """A legend with no frame, on bare paper so that the grid doesn't cross its text."""
    ax.legend(loc="upper right", frameon=True, fancybox=False, facecolor=d.PAPER, edgecolor="none", framealpha=1)


def bars() -> Path:
    # (variant, rounding) as size-estimates.md names them, and the label here.
    # Tolerances are in today's units, 2,000 to the em.
    wanted = [
        (("today", ""), "TODAY"),
        (("IUP 1", "corrected"), "IUP 1"),
        (("1,000 grid", "corrected"), "1,000 GRID"),
        (("deltas in steps of 2", "corrected"), "DELTA STEPS OF 2"),
        (("deltas in steps of 4", "corrected"), "DELTA STEPS OF 4"),
        (("IUP 2", "corrected"), "IUP 2"),
        (("IUP 5", "corrected"), "IUP 5"),
        (("1,000 grid, IUP 2.5 (= 5 of today's units)", "corrected"), "1,000 GRID + IUP 5"),
        (("1,000 grid, IUP 5 (= 10 of today's units)", "corrected"), "1,000 GRID + IUP 10"),
    ]
    rows = {(r[0], r[1]): number(r[8]) for r in table(SIZES, "## Part 1")}
    sizes = [rows[k] / 1000 for k, _ in wanted]
    at = range(len(sizes))

    fig, ax = sheet(6.4, 4.9, 1.6, 0.35, 0.5, 1.4)
    ax.barh(at, sizes, height=0.62, fc=d.PAPER, ec=d.INK, hatch="////")
    for i, size in zip(at, sizes):
        ax.text(12, i, f"{size:.0f}", size=6.5, va="center", bbox=dict(fc=d.PAPER, ec="none", pad=1.5))
    ax.set_yticks(at, [label for _, label in wanted])
    ax.tick_params(axis="y", which="both", length=0)
    ax.grid(False, axis="y", which="both")
    ax.invert_yaxis()
    ax.set_xlim(0, 900)
    ax.set_xlabel("WOFF2 SIZE [kB]")
    ax.set_title("FIG. 2  ESTIMATED FILE SIZE BY OPTION")

    best = min(at, key=lambda i: sizes[i])
    ax.plot([sizes[0]] * 2, [0.31, best + 0.35], color=d.RED, lw=0.5, ls="-")
    d.dimension(ax, sizes[best], sizes[0], best, f"-{1 - sizes[best] / sizes[0]:.0%}")
    for i, note in enumerate(("IUP N: LEAVES OUT DELTAS THAT", "INTERPOLATION GIVES BACK WITHIN N")):
        fig.text(0.16 / 6.4 + 0.03, (0.62 - 0.16 * i) / 4.9, note, size=6, va="center")
    return finish(fig, "sample-bars.png", 1, "ESTIMATED FILE SIZE", {"GLYPHS": "135", "N IN": "1/2000 EM"})


def lines() -> Path:
    rows = table(LADDER, "## Points at each N")
    n = [number(r[0]) for r in rows]
    series = {
        "TANGENT SPLINES": [number(r[5]) for r in rows],
        "TODAY'S METHOD, BOTH STEPS LOOSENED": [number(r[3]) for r in rows],
        "TODAY'S METHOD, LAST STEP LOOSENED": [number(r[1]) for r in rows],
    }
    splines, both, last = series.values()

    fig, ax = sheet(6.4, 4.6, 0.72, 0.35, 0.5, 1.4)
    for label, values in series.items():
        ax.plot(n, values, marker="o", ms=2.5, label=label)
    ax.set_xscale("log")
    ax.set_xticks(n, [str(v) for v in n])
    ax.set_xlim(0.75, 130)
    ax.set_ylim(1000, 2400)
    ax.set_xlabel("TOLERANCE [UNITS]")
    ax.set_ylabel("POINTS [COUNT]")
    ax.set_title("FIG. 3  POINTS LEFT BY THREE METHODS")
    legend(ax)

    wide = max(range(len(n)), key=lambda i: last[i] - splines[i])
    d.dimension(ax, splines[wide], last[wide], n[wide] * 0.87, f"{last[wide] - splines[wide]}", axis="y")
    cross = next(i for i in range(len(n)) if both[i] < splines[i])
    d.balloon(ax, (n[cross], both[cross]), "1", offset=(-24, -32))
    until = max(i for i in range(len(n)) if both[i] < splines[i])
    key(fig, ax, [f"LOOSENING BOTH STEPS LEADS FROM {n[cross]} TO {n[until]} UNITS"])
    return finish(fig, "sample-lines.png", 2, "POINTS AGAINST TOLERANCE", {"GLYPHS": "12 SAMPLE", "GRID": "2000"})


def contours(font: TTFont, name: str):
    """Each contour's points, on-curve flags, and outline as a matplotlib path."""
    coords, ends, flags = font["glyf"][name].getCoordinates(font["glyf"])
    start = 0
    for end in ends:
        pts = np.array(coords[start:end + 1], float)
        on = np.array([bool(f & 1) for f in flags[start:end + 1]])
        start = end + 1
        assert on[0]
        verts, codes = [pts[0]], [Outline.MOVETO]
        for i in range(1, len(pts) + 1):
            p, here = pts[i % len(pts)], on[i % len(pts)]
            before = on[i - 1]
            if here:
                verts.append(p)
                codes.append(Outline.LINETO if before else Outline.CURVE3)
            else:
                if not before:  # the implied on-curve point between two off-curve ones
                    verts.append((pts[i - 1] + p) / 2)
                    codes.append(Outline.CURVE3)
                verts.append(p)
                codes.append(Outline.CURVE3)
        yield pts, on, Outline(verts, codes)


def flatten(outline: Outline, step: float = 2.0) -> np.ndarray:
    """The outline as a polyline with a point at least every `step` units."""
    poly = [outline.vertices[0]]
    for verts, code in outline.iter_segments(curves=True, simplify=False):
        a = poly[-1]
        if code == Outline.LINETO:
            t = np.linspace(0, 1, max(2, int(np.hypot(*(verts - a)) / step) + 1))[1:, None]
            poly.extend(a + (verts - a) * t)
        elif code == Outline.CURVE3:
            b, c = verts[:2], verts[2:]
            t = np.linspace(0, 1, 17)[1:, None]
            poly.extend((1 - t) ** 2 * a + 2 * t * (1 - t) * b + t**2 * c)
    return np.array(poly)


def glyph() -> Path:
    font = TTFont(FONT)  # the default location: Regular, 10 pt
    parts = list(contours(font, "n"))
    polys = [flatten(o) for _, _, o in parts]
    solids = [Outline(p) for p in polys]

    def inside(p: np.ndarray) -> np.ndarray:
        return np.any([s.contains_points(p) for s in solids], axis=0)

    fig, ax = sheet(5.35 * 1330 / 1320 + 1.07, 7.3, 0.72, 0.35, 0.5, 1.45)  # the limits' aspect
    drawn = np.empty((0, 2))  # an edge that two contours share is drawn once
    leaves = []  # where the arch's edge comes out of the stem
    for k, poly in enumerate(polys):
        poly = poly[np.r_[True, np.hypot(*np.diff(poly, axis=0).T) > 1e-6]]
        step = np.diff(poly, axis=0)
        normal = np.c_[-step[:, 1], step[:, 0]] / np.hypot(*step.T)[:, None]
        mid = (poly[1:] + poly[:-1]) / 2
        hidden = inside(mid + normal) & inside(mid - normal)  # ink on both sides
        if k == ARCH:
            leaves = [poly[i + 1] for i in np.flatnonzero(hidden[:-1] != hidden[1:])]
        fresh = np.array([not np.any(np.hypot(*(drawn - m).T) < 1.5) for m in mid])
        drawn = np.concatenate([drawn, mid])
        for seen, style in ((~hidden & fresh, dict(color=d.INK, lw=1.3, ls="-", zorder=3)),
                            (hidden & fresh, dict(color=d.GRAY, lw=0.8, ls=(0, (4, 2.5)), zorder=2.5))):
            for run in np.split(np.arange(len(seen)), np.flatnonzero(np.diff(seen.astype(int))) + 1):
                if seen[run[0]]:
                    ax.plot(*poly[run[0]:run[-1] + 2].T, **style)
    on = np.concatenate([p[f] for p, f, _ in parts])
    off = np.concatenate([p[~f] for p, f, _ in parts])
    ax.plot(*on.T, "o", ms=2.8, mfc=d.INK, mec=d.INK, mew=0.6, zorder=4, label="ON-CURVE POINT")
    ax.plot(*off.T, "o", ms=2.8, mfc=d.PAPER, mec=d.INK, mew=0.6, zorder=4, label="OFF-CURVE POINT")
    ax.plot([], [], color=d.GRAY, lw=0.8, ls=(0, (4, 2.5)), label="HIDDEN EDGE")

    advance, _ = font["hmtx"]["n"]
    x_height = font["OS/2"].sxHeight
    level = 330  # where the stem is measured: clear of the serifs and the arch
    probe = np.arange(0, advance, 0.25)
    ink = inside(np.c_[probe, np.full(len(probe), level)])
    edges = probe[1:][np.diff(ink.astype(int)) != 0]
    stem = round(edges[1]) - round(edges[0])
    assert x_height in on[:, 1]

    ax.axhline(0, color=d.INK, lw=0.6, ls=":")
    for x in (0, advance):
        ax.plot([x, x], [-165, 0], color=d.RED, lw=0.5, ls="-")
    ax.plot([-95, 64], [x_height] * 2, color=d.RED, lw=0.5, ls="-")
    d.dimension(ax, 0, advance, -140, f"{advance}")
    d.dimension(ax, 0, x_height, -70, f"{x_height}", axis="y")
    d.dimension(ax, round(edges[0]), round(edges[1]), level, f"{stem}")

    top = polys[ARCH][polys[ARCH][:, 1].argmax()]
    joint = min((p for p in leaves if p[1] > x_height / 2), key=lambda p: p[0])
    d.balloon(ax, tuple(top), "1", offset=(30, 30))
    d.balloon(ax, tuple(joint), "2", offset=(28, 94))
    key(fig, ax, [f"ARCH OVERSHOOTS THE X-HEIGHT BY {top[1] - x_height:.0f}",
                  f"ARCH LEAVES THE STEM AT Y = {joint[1]:.0f}"])

    ax.set_aspect("equal")
    ax.set_xlim(-150, 1180)
    ax.set_ylim(-200, 1120)
    ax.set_xlabel("X [UNITS]")
    ax.set_ylabel("Y [UNITS]")
    ax.set_title("FIG. 4  LOWERCASE N, REGULAR 10 PT")
    legend(ax)
    return finish(fig, "sample-glyph.png", 3, "LOWERCASE N",
                  {"UNITS/EM": str(font["head"].unitsPerEm), "POINTS": str(len(on) + len(off))})


def heatmap() -> Path:
    names = {"ampersand": "&", "percent": "%", "f_l": "fl"}
    rows = table(LADDER, "## Points per glyph: A (tangent splines)")
    n = (1, 2, 3, 5, 10, 20, 50, 100)  # the table's columns after "today"
    left = {r[0]: [100 * number(c) / number(r[1]) for c in r[2:]] for r in rows}
    order = sorted(left, key=lambda g: sum(left[g]))
    grid = np.array([left[g] for g in order])

    fig, ax = sheet(6.4, 6.0, 0.72, 0.62, 0.95, 1.4)
    ink = LinearSegmentedColormap.from_list("ink", [d.PAPER, d.INK])
    mesh = ax.pcolormesh(grid, cmap=ink, vmin=0, vmax=100, edgecolors=d.GRAY, linewidth=0.4)
    for (row, col), v in np.ndenumerate(grid):
        ax.text(col + 0.5, row + 0.5, f"{v:.0f}", size=6.5, ha="center", va="center",
                color=d.PAPER if v > 50 else d.INK)
    ax.grid(False, which="both")
    ax.minorticks_off()
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(len(n)) + 0.5, [str(v) for v in n])
    ax.set_yticks(np.arange(len(order)) + 0.5, [names.get(g, g) for g in order])
    ax.invert_yaxis()
    ax.set_xlabel("TOLERANCE [UNITS]")
    ax.set_ylabel("GLYPH")
    ax.set_title("FIG. 5  POINTS LEFT BY GLYPH AND TOLERANCE", pad=32)
    bar = fig.colorbar(mesh, ax=ax, pad=0.03, fraction=0.05)
    bar.set_label("POINTS LEFT [% OF TODAY'S]")
    bar.ax.grid(False, which="both")
    bar.ax.minorticks_off()

    row, col = np.unravel_index(grid.argmin(), grid.shape)
    d.balloon(ax, (col + 0.5, row + 0.3), "1", offset=(-26, 27))
    key(fig, ax, [f"FEWEST LEFT: {names.get(order[row], order[row])} AT {n[col]} UNITS, {grid[row, col]:.0f}%"])
    return finish(fig, "sample-heatmap.png", 4, "POINTS BY GLYPH", {"METHOD": "SPLINES", "GRID": "2000"})


def histogram() -> Path:
    font = TTFont(FONT)
    glyf = font["glyf"]
    counts = {g: len(glyf[g].coordinates) for g in font.getGlyphOrder()
              if glyf[g].numberOfContours > 0}
    most = max(counts, key=counts.get)
    low, _, high = statistics.quantiles(counts.values(), n=4)

    fig, ax = sheet(6.4, 4.6, 0.72, 0.35, 0.5, 1.4)
    bins = np.arange(0, 25 * (counts[most] // 25 + 2), 25)
    tall, _, _ = ax.hist(counts.values(), bins=bins, fc=d.PAPER, ec=d.INK, hatch="////")
    peak = tall.max()
    ax.set_xlim(0, bins[-1] + 25)
    ax.set_ylim(0, peak * 1.3)
    ax.set_xlabel("POINTS PER GLYPH [COUNT]")
    ax.set_ylabel("GLYPHS [COUNT]")
    ax.set_title("FIG. 6  POINTS PER GLYPH IN TODAY'S FONT")

    at = peak * 1.12
    for x in (low, high):
        bar = max(t for t, a, b in zip(tall, bins, bins[1:]) if a <= x <= b)
        ax.plot([x, x], [bar, at * 1.03], color=d.RED, lw=0.5, ls="-")
    d.dimension(ax, low, high, at, f"{low:.0f}-{high:.0f}")
    ax.text(high + 8, at, "MIDDLE HALF OF THE GLYPHS", size=6, color=d.RED, va="center",
            bbox=dict(fc=d.PAPER, ec="none", pad=1.5))
    d.balloon(ax, (counts[most], tall[counts[most] // 25]), "1", offset=(-20, 36))
    key(fig, ax, [f"MOST POINTS: {most.replace('_', '')} LIGATURE, {counts[most]}"])
    return finish(fig, "sample-histogram.png", 5, "POINTS PER GLYPH",
                  {"OUTLINES": str(len(counts)), "POINTS": f"{sum(counts.values()):,}"})


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for draw in (bars, lines, glyph, heatmap, histogram):
        print(draw())


if __name__ == "__main__":
    main()
