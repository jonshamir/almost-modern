"""Figures of a placement's designspace, and the size and UPM reports.

    python -m tools.space.figures [--placement SPEC] [--out DIR] [--no-upm]

writes error-map.png, specimen-grid.png, masters.png, size.md and upm.md to
DIR (notes/evidence/phase2/); --no-upm leaves out upm.md, which plans the
masters afresh and builds them twice (CI). SPEC is a pickled placement, or
`module:function` returning one (run it only when that function is cheap).
Loading either runs code: trusted files only.
Without it the placement is a stand-in: the font with masters at cmr10 and
cmb10, measured at stand_in_points(), and every output says so.

A placement is anything with `masters` (list of (Location, reason)),
`results` (list of measure.PointResult) and `report` (BuildReport).
"""

from __future__ import annotations

import argparse
import importlib
import math
import pickle
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import uharfbuzz as hb  # noqa: E402
from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

from tools.build.size_report import size_markdown, upm_comparison  # noqa: E402
from tools.build.specimen import shaped_line  # noqa: E402
from tools.build.variable import ROOT, TAGS, BuildReport, build_variable, location_text  # noqa: E402
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location  # noqa: E402
from tools.space.masters import masters_at  # noqa: E402
from tools.space.measure import INTERP_UNITS, PointResult, measure_point  # noqa: E402
from tools.space.pool import run_parallel  # noqa: E402

OUT = ROOT / "notes" / "evidence" / "phase2"
COMMAND = "python -m tools.space.figures"
STAND_IN = "two-master test font"

INK, MUTED, GRID, FAIL = "#0b0b0b", "#898781", "#e1e0d9", "#d03b3b"
ACCEPTED = "#d99a1e"  # a point Jon accepted past INTERP_UNITS (measure.ACCEPTED_INTERIOR)
# one hue, light to dark: the error in font units (UPM 2000)
BOUNDS = [0, 2, 6, 10, 20, 40, 80, 160, 1e9]
BLUES = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#104281", "#0d366b"]

TEXT = "Hamburgefonstiv 1234"
GRID_WGHT = (300, 400, 550, 700, 800)
GRID_OPSZ = (5, 10, 24)


@dataclass
class StandInPlacement:
    masters: list[tuple[Location, str]]
    results: list[PointResult]
    report: BuildReport


def _plane(loc: Location) -> tuple[float, float]:
    return round(loc.wdth, 2), round(loc.slnt, 2)


def panel_keys(placement) -> list[tuple[float, float]]:
    """The error map's (wdth, slnt) planes: the four ends and every other
    plane that holds a master."""
    ends = [(w, round(s, 2)) for s in AXES["slnt"][::-1] for w in AXES["wdth"]]
    return ends + sorted({_plane(loc) for loc, _ in placement.masters} - set(ends))


def _opsz_axis(ax, which: str = "y") -> None:
    set_scale, set_ticks, set_lim = (
        (ax.set_yscale, ax.set_yticks, ax.set_ylim) if which == "y"
        else (ax.set_xscale, ax.set_xticks, ax.set_xlim)
    )
    set_scale("log")
    ticks = [5, 7, 10, 14, 24]
    set_ticks(ticks, [str(t) for t in ticks])
    ax.minorticks_off()
    lo, hi = AXES["opsz"]
    set_lim(lo / 1.15, hi * 1.15)


def _recede(ax) -> None:
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8, length=0)


def _value(worst: float) -> str:
    if not math.isfinite(worst):
        return "error"
    return f"{worst:.1f}" if worst < 10 else f"{worst:.0f}"


def ring(r: PointResult) -> str | None:
    """The error map's ring for a point: "fail" where it fails (a failure, or
    over INTERP_UNITS and not accepted), "accepted" where it is over but Jon
    accepted it (measure.ACCEPTED_INTERIOR), else None."""
    if r.failures:
        return "fail"
    if r.worst <= INTERP_UNITS:
        return None
    return "accepted" if getattr(r, "accepted", []) else "fail"


RING = {"fail": FAIL, "accepted": ACCEPTED, None: "white"}


def error_map(placement, path: Path, note: str = "") -> None:
    """wght x opsz panels, one per (wdth, slnt) plane of panel_keys: each
    measured point coloured by its worst error, a red ring where it fails, an
    amber one where Jon accepted it past INTERP_UNITS, masters marked with a
    square."""
    keys = panel_keys(placement)
    wdths = sorted({w for w, _ in keys})
    slnts = sorted({s for _, s in keys}, reverse=True)
    fig, axs = plt.subplots(
        len(slnts), len(wdths), figsize=(3.6 * len(wdths) + 1.2, 3.2 * len(slnts) + 1.2),
        squeeze=False, layout="constrained",
    )
    cmap, norm = ListedColormap(BLUES), BoundaryNorm(BOUNDS, len(BLUES))
    for i, s in enumerate(slnts):
        for j, w in enumerate(wdths):
            ax = axs[i][j]
            if (w, s) not in keys:
                ax.axis("off")
                continue
            _recede(ax)
            ax.set_xlim(AXES["wght"][0] - 50, AXES["wght"][1] + 50)
            ax.set_xticks([300, 400, 550, 700, 800])
            _opsz_axis(ax)
            ax.set_title(f"wdth {w:g}, slnt {s:g}", fontsize=10, color=INK)
            ax.set_xlabel("wght", fontsize=8, color=MUTED)
            ax.set_ylabel("opsz", fontsize=8, color=MUTED)
            for loc, _ in placement.masters:
                if _plane(loc) == (w, s):
                    ax.plot(loc.wght, loc.opsz, "s", ms=19, mfc="none", mec=INK, mew=1.8, zorder=4)
            for r in placement.results:
                if _plane(r.loc) != (w, s):
                    continue
                ax.scatter(
                    r.loc.wght, r.loc.opsz, s=110, color=cmap(norm(min(r.worst, BOUNDS[-2]))),
                    edgecolors=RING[ring(r)], linewidths=1.8, zorder=3,
                )
                ax.annotate(
                    _value(r.worst), (r.loc.wght, r.loc.opsz), xytext=(0, -15),
                    textcoords="offset points", ha="center", fontsize=7, color=INK,
                )
    bar = fig.colorbar(
        matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axs, shrink=0.8,
        ticks=BOUNDS[:-1], spacing="uniform",
    )
    bar.set_label("worst glyph's distance to direct generation (units of 2000)", fontsize=8)
    bar.ax.tick_params(labelsize=8)
    off = [r for r in placement.results if _plane(r.loc) not in keys]
    title = f"Error map: {note}" if note else "Error map"
    if off:
        title += f"\n{len(off)} points between these planes not drawn; worst of them {_value(max(r.worst for r in off))}"
    fig.suptitle(title, fontsize=11, color=INK)
    fig.legend(
        handles=[
            Line2D([], [], ls="", marker="s", ms=10, mfc="none", mec=INK, label="master"),
            Line2D([], [], ls="", marker="o", ms=8, mfc="white", mec=FAIL, mew=1.8,
                   label=f"fails (over {INTERP_UNITS:g} units, or a check at an anchor)"),
            Line2D([], [], ls="", marker="o", ms=8, mfc="white", mec=ACCEPTED, mew=1.8,
                   label=f"over {INTERP_UNITS:g} units, accepted by Jon"),
        ],
        loc="outside lower center", ncols=3, fontsize=8, frameon=False,
    )
    fig.savefig(path, dpi=110, facecolor="white")
    plt.close(fig)


def master_rows(masters: list[tuple[Location, str]]) -> list[str]:
    """The master list's lines: number, location, reason, at most 80 wide (cut
    at the end only, so the columns stay)."""
    rows = [f"{n:2d}  {location_text(loc)}  ({why})" for n, (loc, why) in enumerate(masters, 1)]
    return [r if len(r) <= 80 else r[:75] + " ...)" for r in rows]


def master_figure(placement, path: Path, note: str = "") -> None:
    """Where the masters are (wght x opsz, wdth x slnt), over the anchors,
    numbered, with the list of locations and reasons."""
    masters = placement.masters
    rows = master_rows(masters)
    fig = plt.figure(figsize=(11, 4.6 + 0.19 * len(rows)), layout="constrained")
    grid = fig.add_gridspec(2, 2, height_ratios=[4, 0.19 * len(rows) + 0.3])
    panels = [("wght", "opsz"), ("wdth", "slnt")]
    for j, (tx, ty) in enumerate(panels):
        ax = fig.add_subplot(grid[0, j])
        _recede(ax)
        ax.scatter(
            [getattr(a, tx) for a in ANCHORS.values()], [getattr(a, ty) for a in ANCHORS.values()],
            s=18, color=MUTED, zorder=2,
        )
        at: dict[tuple, list[int]] = {}
        for n, (loc, _) in enumerate(masters, 1):
            at.setdefault((getattr(loc, tx), getattr(loc, ty)), []).append(n)
        for (x, y), numbers in at.items():
            ax.plot(x, y, "s", ms=13, mfc="none", mec=INK, mew=1.6, zorder=3)
            label = textwrap.fill(",".join(map(str, numbers)), 18)
            ax.annotate(label, (x, y), xytext=(9, 5), textcoords="offset points", fontsize=8, color=INK)
        if ty == "opsz":
            _opsz_axis(ax)
        else:
            ax.set_ylim(AXES[ty][0] - 1.5, AXES[ty][1] + 2)
        pad = 0.12 * (AXES[tx][1] - AXES[tx][0])
        ax.set_xlim(AXES[tx][0] - pad, AXES[tx][1] + pad)
        ax.set_xlabel(tx, fontsize=9, color=MUTED)
        ax.set_ylabel(ty, fontsize=9, color=MUTED)
    ax = fig.add_subplot(grid[1, :])
    ax.axis("off")
    ax.text(0, 1, "\n".join(rows), va="top", fontsize=8, family="monospace", color=INK)
    rep = placement.report
    title = f"{len(masters)} masters (squares) and Knuth's 21 anchors (dots)"
    fig.suptitle(
        (f"{note}: " if note else "") + title
        + f"; woff2 {rep.woff2_bytes / rep.glyphs:.0f} B per glyph",
        fontsize=11, color=INK,
    )
    fig.savefig(path, dpi=110, facecolor="white")
    plt.close(fig)


def grid_rows() -> list[list[Location]]:
    """The specimen grid: a row per wght, a column per opsz (wdth 100, slnt 0),
    then a row at wdth max and one at slnt min (wght 400)."""
    rows = [[Location(w, 100, o, 0) for o in GRID_OPSZ] for w in GRID_WGHT]
    rows.append([Location(400, AXES["wdth"][1], o, 0) for o in GRID_OPSZ])
    rows.append([Location(400, 100, o, AXES["slnt"][0]) for o in GRID_OPSZ])
    return rows


def _row_label(row: list[Location]) -> str:
    loc = row[0]
    label = f"wght {loc.wght:g}"
    if loc.wdth != 100:
        label += f"\nwdth {loc.wdth:g}"
    if loc.slnt:
        label += f"\nslnt {loc.slnt:g}"
    return label


def specimen_grid(ttf: Path, path: Path, note: str = "") -> None:
    """TEXT at every instance of grid_rows(), shaped by HarfBuzz (so `rvrn`
    applies) and filled from the font's own outlines."""
    face = hb.Face(hb.Blob.from_file_path(str(ttf)))
    font = hb.Font(face)
    upm = face.upem
    cells = []
    for row in grid_rows():
        cells.append([])
        for loc in row:
            font.set_variations({t: getattr(loc, t) for t in TAGS})
            verts, codes, _, advance = shaped_line(font, TEXT, upm / 3)
            cells[-1].append((verts, codes, advance))
    widths = [max(r[j][2] for r in cells) for j in range(len(GRID_OPSZ))]
    gap, line, extra = 1.2 * upm, 1.25 * upm, 0.5 * upm
    left = [sum(widths[:j]) + j * gap for j in range(len(widths))]
    total = left[-1] + widths[-1]
    height = len(cells) * line + extra
    scale = 17.0 / (total + 3 * upm)  # inches per font unit
    fig = plt.figure(figsize=(17, (height + 1.2 * upm) * scale + 0.4))
    ax = fig.add_axes((0, 0, 1, 1))
    y = 0.0
    for i, (row, locs) in enumerate(zip(cells, grid_rows())):
        if i == len(GRID_WGHT):  # a gap before the wdth and slnt rows
            y -= extra
        ax.text(-0.4 * upm, y + 0.25 * upm, _row_label(locs), ha="right", va="center", fontsize=10, color=INK)
        for x, (verts, codes, _) in zip(left, row):
            moved = [(vx + x, vy + y) for vx, vy in verts]
            ax.add_patch(PathPatch(MPath(moved, codes), facecolor=INK, edgecolor="none"))
        y -= line
    for x, o in zip(left, GRID_OPSZ):
        ax.text(x, 1.05 * upm, f"opsz {o}", fontsize=11, color=MUTED)
    title = f"{note}: " if note else ""
    ax.text(
        -2.4 * upm, 1.7 * upm, f"{title}{ttf.name}, shaped by HarfBuzz ({COMMAND})",
        fontsize=11, color=INK,
    )
    ax.set_xlim(-2.6 * upm, total + 0.4 * upm)
    ax.set_ylim(y + 0.6 * upm, 2.1 * upm)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(path, dpi=130, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def stand_in_points() -> list[tuple[Location, str | None]]:
    """The two anchors, a grid over the (wdth 100, slnt 0) plane, and the 16
    corners of the axes."""
    points = {ANCHORS[a]: a for a in ("cmr10", "cmb10")}
    for w in GRID_WGHT:
        for o in GRID_OPSZ:
            points.setdefault(Location(w, 100, o, 0), None)
    for wdth in AXES["wdth"]:
        for slnt in AXES["slnt"]:
            for w in AXES["wght"]:
                for o in AXES["opsz"]:
                    points.setdefault(Location(w, wdth, o, slnt), None)
    return list(points.items())


def stand_in(out: Path) -> StandInPlacement:
    """The stand-in placement, its font built in `out`. A point that cannot be
    measured has an infinite error and the reason as its failure."""
    masters = masters_at([DEFAULT, ANCHORS["cmb10"]])
    report = build_variable(masters, out)
    points = stand_in_points()
    jobs = [(measure_point, (report.ttf, loc, a), {"workers": 1}) for loc, a in points]
    results = [
        r.value if r.ok else PointResult(loc, a, math.inf, "", [r.error])
        for (loc, a), r in zip(points, run_parallel(jobs))
    ]
    reasons = ["cmr10, the default", "cmb10"]
    return StandInPlacement([(m.loc, why) for m, why in zip(masters, reasons)], results, report)


def load_placement(spec: str):
    """A pickled placement, or `module:function`'s result. Both run code: give
    it trusted files and modules only."""
    if Path(spec).is_file():
        return pickle.loads(Path(spec).read_bytes())
    module, sep, name = spec.partition(":")
    if not sep:
        raise SystemExit(f"--placement {spec}: no such file, and not module:function")
    return getattr(importlib.import_module(module), name)()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--placement", help="a pickle file or module:function; both run code, so trusted files only "
                    "(default: the stand-in)")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--no-upm", action="store_true", help="skip upm.md (plans and builds the masters again)")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.placement:
        placement = load_placement(args.placement)
        note = f"{len(placement.masters)}-master font"
        if not placement.report.ttf.is_file():
            raise SystemExit(f"the placement's font is gone: {placement.report.ttf}")
    else:
        placement = stand_in(ROOT / "build" / "figures")
        note = STAND_IN
    error_map(placement, args.out / "error-map.png", note)
    master_figure(placement, args.out / "masters.png", note)
    # without this, its identical rows read as a fault
    caveat = "" if args.placement else " (only wght 400 to 700 varies; the rest is the default)"
    specimen_grid(placement.report.ttf, args.out / "specimen-grid.png", note + caveat)
    size = size_markdown(placement.report, note)
    (args.out / "size.md").write_text(size)
    print(size)
    if not args.no_upm:
        upm = upm_comparison(masters_at([loc for loc, _ in placement.masters]), note=note)
        (args.out / "upm.md").write_text(upm)
        print(upm)
    print("\n".join(str(args.out / n) for n in ["error-map.png", "specimen-grid.png", "masters.png"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
