"""Figures for two Phase 2 decisions (2026-12-26): the light end of the
weight axis, where Knuth's programs stop with "bad pos", and the y's bulb,
whose source path loses a knot in small bold sizes.

python -m tools.space.decision_figures [clamp|fixes|notch|patch|cut|g]
    ->  notes/evidence/phase2/decisions/ (g: .../deviations/g-ear.png)

Both are now deliberate departures from Knuth's shapes (notes/deviations.md).
The figures of Knuth's behaviour run with them left out (`omit`), the "with
the fix" sides with the shipped design.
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
from tools.space.axes import HAIRLINE_FLOOR, Location, params_at  # noqa: E402
from tools.space.generate import GenerationError, chars_at  # noqa: E402
from tools.space.overlay import BULB_DEVIATIONS, render_overlay  # noqa: E402
from tools.space.params import driver_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notes" / "evidence" / "phase2" / "decisions"
TEXT = "JUMP Hamburg 12345"
WEIGHTS = [300, 325, 350, 400]
SIZES = [5, 6, 8, 10, 24]
Y_SIZES = [5, 5.5, 6, 6.5, 7, 8, 10]
NO_FLOOR = frozenset({HAIRLINE_FLOOR})  # Knuth's extrapolated hairlines
KNUTH_BULB = frozenset(BULB_DEVIATIONS)  # Knuth's own bulb macro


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
    (d / "cpmprobe.mf").write_text(driver_text(params_at(loc, NO_FLOOR), "overlay"))
    run_mp("cpmprobe", d, search=[d])
    log = (d / "cpmprobe.log").read_text(errors="replace")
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
                chars = chars_at(loc, omit=NO_FLOOR)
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


def clamped(loc: Location):
    """The parameters with the hairline floor, as shipped: params_at itself
    (tools.space.axes: hair# and cap_hair# held FLOOR_UNITS above tiny#)."""
    return params_at(loc)


def _line(ax, chars, loc, title):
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


def clamp_option() -> Path:
    from tools.space.axes import FLOOR_UNITS, FLOORED

    rows = [("300, extrapolated", 300, False), ("300, hairlines clamped", 300, True),
            ("350 (= 300 if remapped)", 350, False), ("400 Regular (cmr)", 400, False)]  # fmt: skip
    sizes = [5, 6, 7, 8, 10, 24]
    fig, axes = plt.subplots(len(rows), len(sizes), figsize=(4.0 * len(sizes), 1.6 * len(rows) + 1))
    for i, (name, w, clamp) in enumerate(rows):
        for j, s in enumerate(sizes):
            ax = axes[i][j]
            ax.set_axis_off()
            ax.set_aspect("equal")
            loc = Location(w, 100, s, 0)
            title = f"{name}, opsz {s}"
            try:
                chars = chars_at(loc, omit=frozenset() if clamp else NO_FLOOR)
            except GenerationError:
                ax.text(0.5, 0.5, f"{title}\nMetaPost stops: bad pos", ha="center",
                        va="center", color="#c0392b", fontsize=11, transform=ax.transAxes)  # fmt: skip
                continue
            _line(ax, chars, loc, title)
    fig.suptitle(
        f"Hairline floor: {' and '.join(k.rstrip('#') for k in FLOORED)} held "
        f"{FLOOR_UNITS:g} units wider than the tiny pen, against plain extrapolation and 350",
        fontsize=13,
    )
    fig.tight_layout()
    path = OUT / "light-clamp.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


# the y's bulb, instrumented: Knuth's bulb macro (cmbase.mf:123) with its two
# construction paths and the crossing time written to the log
_DUMP = r"""
def cpm_dump_(expr name, p) = message "CPMP " & name;
 for i=0 upto length p: message "CPMK " & decimal xpart point i of p
  & " " & decimal ypart point i of p & " " & decimal xpart precontrol i of p
  & " " & decimal ypart precontrol i of p & " " & decimal xpart postcontrol i of p
  & " " & decimal ypart postcontrol i of p; endfor enddef;
"""
_NEAR = " path_.r:=z$$$l{0,y$r-y$$r}..z$$$r{0,y$$r-y$r}; % near-circle\n"
_HOOK = (' if charcode=121: cpm_dump_("l",path_.l); cpm_dump_("r",path_.r);'
         ' message "CPMT " & decimal xpart(path_.r intersectiontimes path_.l); fi\n')  # fmt: skip


def bulb_paths(loc: Location):
    """(link's inner edge, near-circle, crossing time) of the y's bulb, in MetaPost
    pixels, from an instrumented run (time -1: no crossing)."""
    d = Path(tempfile.mkdtemp())
    base = render_overlay(KNUTH_BULB)["cpmbase.mf"]
    assert _NEAR in base
    (d / "cpmbase.mf").write_text(_DUMP + base.replace(_NEAR, _NEAR + _HOOK))
    (d / "cpmprobe.mf").write_text(driver_text(params_at(loc), "overlay"))
    run_mp("cpmprobe", d, search=[d])
    log = (d / "cpmprobe.log").read_text(errors="replace").replace("\n", "")
    log = log[log.find("CPMP l", log.rfind("[120]")):]
    t = float(re.search(r"CPMT (-?[\d.]+)", log).group(1))
    paths = []
    for name in "lr":
        body = log.split(f"CPMP {name}")[1].split("CPMP")[0].split("CPMT")[0]
        ks = [list(map(float, m.split())) for m in re.findall(r"CPMK ([-\d.]+(?: [-\d.]+){5})", body)]
        paths.append([((k[0], k[1]), (k[2], k[3]), (k[4], k[5])) for k in ks])
    return paths[0], paths[1], t


def _bez(segs, n=40):
    t = np.linspace(0, 1, n)[:, None]
    return np.vstack([(1 - t) ** 3 * s[0] + 3 * (1 - t) ** 2 * t * s[1]
                      + 3 * (1 - t) * t ** 2 * s[2] + t ** 3 * s[3] for s in segs])  # fmt: skip


def y_cut() -> Path:
    sizes = [6.9, 6.95, 7, 8]
    fig, axes = plt.subplots(1, len(sizes), figsize=(4.6 * len(sizes), 5.6))
    for ax, s in zip(axes, sizes):
        loc = Location(700, 100, s, 0)
        ch = chars_at(loc, omit=KNUTH_BULB)[ord("y")]
        k = units_per_px(ch)
        out = build_outline(ch)
        link, circle, t = bulb_paths(loc)
        _fill(ax, [out.polygons(48)], colour="#d9d9d9")
        L = knots_to_segs(link, False, k)
        C = knots_to_segs(circle, False, k)
        cl, cc = _bez(L), _bez(C)
        ax.plot(cc[:, 0], cc[:, 1], "--", color="#7f8c8d", lw=1.5, label="Knuth's near-circle")
        ax.plot(cl[:, 0], cl[:, 1], color="#2471a3", lw=2.2, label="inner edge of the stroke")
        ax.plot(*np.array(C[0][0]), "o", color="#7f8c8d", ms=7)
        ax.plot(*np.array(L[-1][3]), "s", color="#2471a3", ms=7)
        if t >= 0:
            seg = C[0]
            p = ((1 - t) ** 3 * seg[0] + 3 * (1 - t) ** 2 * t * seg[1]
                 + 3 * (1 - t) * t ** 2 * seg[2] + t ** 3 * seg[3])  # fmt: skip
            ax.plot(*p, "o", color="#c0392b", ms=10, label="crossing: the cut point")
            msg = f"crossing at {t:.2f} of the circle -> 3 knots"
        else:
            msg = "no crossing -> cut at the start -> 2 knots"
        pts = np.vstack([cc, cl])
        cx, cy = pts.mean(axis=0)
        r = np.ptp(pts, axis=0).max() * 0.75
        ax.set_xlim(cx - r, cx + r)
        ax.set_ylim(cy - r, cy + r)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"opsz {s:g}\n{msg}", fontsize=12, color="#c0392b" if t < 0 else "black")
    axes[0].legend(loc="lower right", fontsize=9)
    fig.suptitle("The y's bulb at wght 700. Knuth cuts the circle where the stroke's inner edge "
                 "(blue, ending at the square) crosses it", fontsize=13)  # fmt: skip
    fig.tight_layout()
    path = OUT / "y-cut.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def patched_y(loc: Location):
    """The y at `loc` with both bulb fixes: the shipped overlay
    (tools.space.overlay.bulb_lines, deviations bulb-cut and bulb-nick)."""
    return chars_at(loc)[ord("y")]


def knuth_y(loc: Location):
    """The y at `loc` from Knuth's own bulb macro (both deviations left out)."""
    return chars_at(loc, omit=KNUTH_BULB)[ord("y")]


def y_patch() -> Path:
    sizes = [5, 6, 6.5, 6.9, 6.95, 7, 8]
    knuth = [knuth_y(Location(700, 100, s, 0)) for s in sizes]
    fixed = [patched_y(Location(700, 100, s, 0)) for s in sizes]
    a, b = knuth[0], knuth[-1]
    bulb = next(i for i, (x, y) in enumerate(zip(a.items, b.items))
                if len(x.knots) != len(y.knots))  # fmt: skip
    rows = [("Knuth's code (now)", knuth), ("with the fix", fixed)]
    fig, axes = plt.subplots(4, len(sizes), figsize=(2.9 * len(sizes), 12.5))
    for r, (name, chars) in enumerate(rows):
        for j, (s, ch) in enumerate(zip(sizes, chars)):
            out = build_outline(ch)
            it = ch.items[bulb]
            segs = knots_to_segs(it.knots, it.cyclic, units_per_px(ch))
            pts = np.array([sg[0] for sg in segs])
            for row, zoom in ((2 * r, False), (2 * r + 1, True)):
                ax = axes[row][j]
                ax.set_aspect("equal")
                ax.set_xticks([])
                ax.set_yticks([])
                _fill(ax, [out.polygons(48)], colour="#bdbdbd" if zoom else "black")
                if zoom:
                    cb = _bez(segs)
                    ax.plot(cb[:, 0], cb[:, 1], color="#c0392b", lw=1.6)
                    ax.plot(pts[:, 0], pts[:, 1], "o", color="#c0392b", ms=6)
                    cx, cy = np.vstack([cb, pts]).mean(axis=0)
                    rad = np.ptp(cb, axis=0).max() * 0.85
                    ax.set_xlim(cx - rad, cx + rad)
                    ax.set_ylim(cy - rad, cy + rad)
                    ax.set_title(f"{len(it.knots)} knots", fontsize=11, color="#c0392b")
                else:
                    ax.set_xlim(-60, out.advance + 60)
                    ax.set_ylim(-620, 1100)
                    ax.set_title(f"{name}\nopsz {s:g}", fontsize=11)
    fig.suptitle("The y at wght 700 (wdth 100), Knuth's code against the fix. "
                 "Red: the bulb's own outline and its knots", fontsize=13)  # fmt: skip
    fig.tight_layout()
    path = OUT / "y-patch.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def y_notch() -> Path:
    """The nick where the y's ball meets its tail, in our outlines and in
    METAFONT's own bitmaps at the anchors (1 pixel = 1 font unit)."""
    from tools.space.axes import ANCHORS
    from tools.space.generate import reference_at

    a = knuth_y(Location(700, 100, 5, 0))
    b = knuth_y(Location(700, 100, 8, 0))
    bulb = next(i for i, (x, y) in enumerate(zip(a.items, b.items))
                if len(x.knots) != len(y.knots))  # fmt: skip
    names = ["cmr10", "cmb10", "cmbx10", "cmbx5", "cmr17"]
    fig, axes = plt.subplots(2, len(names), figsize=(3.6 * len(names), 7.6))
    for j, name in enumerate(names):
        loc = ANCHORS[name]
        ch = knuth_y(loc)
        out = build_outline(ch)
        it = ch.items[bulb]
        k = units_per_px(ch)
        x0, y0, x1, y1 = (v * k for v in it.bbox())
        cx, cy, r = (x0 + x1) / 2 + 0.15 * (x1 - x0), (y0 + y1) / 2 - 0.2 * (y1 - y0), 0.75 * max(x1 - x0, y1 - y0)
        gf = reference_at(loc, omit=KNUTH_BULB)[0].chars[ord("y")]
        for row in (0, 1):
            ax = axes[row][j]
            if row == 0:
                _fill(ax, [out.polygons(64)], colour="black")
                ax.set_title(f"{name}: our outline", fontsize=11)
            else:
                ax.imshow(gf.bitmap, cmap="Greys", interpolation="nearest",
                          extent=(gf.min_m, gf.max_m + 1, gf.min_n, gf.max_n + 1))  # fmt: skip
                ax.set_title(f"{name}: METAFONT's bitmap", fontsize=11)
            ax.set_xlim(cx - r, cx + r)
            ax.set_ylim(cy - r, cy + r)
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
    fig.suptitle("Where the y's ball meets its tail, at Knuth's own fonts: "
                 "the nick is in Knuth's design, not ours", fontsize=13)  # fmt: skip
    fig.tight_layout()
    path = OUT / "y-notch.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def _raster(out, x0: float, y0: float, size: float = 560, n: int = 400) -> np.ndarray:
    xs, ys = np.linspace(x0, x0 + size, n), np.linspace(y0, y0 + size, n)
    pts = np.c_[[a.ravel() for a in np.meshgrid(xs, ys)]].T
    ink = np.zeros(len(pts), bool)
    for poly in out.polygons(64):
        ink |= MPath(poly).contains_points(pts)
    return ink.reshape(n, n)


def y_fixes() -> Path:
    """Both bulb fixes (the cut and the nick) against Knuth's code, as the ink
    they add (red) or remove (blue), at Knuth's fonts and two extrapolated corners."""
    from tools.space.axes import ANCHORS

    locs = [(n, ANCHORS[n]) for n in ["cmr10", "cmr5", "cmr17", "cmb10", "cmbx10", "cmbx5", "cmsl10"]]
    locs += [("wght 700 opsz 6", Location(700, 100, 6, 0)), ("wght 300 opsz 24", Location(300, 90, 24, 0))]
    fig, axes = plt.subplots(2, len(locs), figsize=(2.6 * len(locs), 5.8))
    for j, (name, loc) in enumerate(locs):
        a = build_outline(knuth_y(loc))
        b = build_outline(patched_y(loc))
        ra, rb = _raster(a, -60, -580), _raster(b, -60, -580)
        img = np.ones(ra.shape + (3,))
        img[ra & rb] = 0.15
        img[rb & ~ra] = (0.85, 0.1, 0.1)
        img[ra & ~rb] = (0.1, 0.3, 0.9)
        ax = axes[0][j]
        ax.imshow(img, origin="lower")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"{name}\nadded {int((rb & ~ra).sum())} px, removed {int((ra & ~rb).sum())}", fontsize=9)
        ax = axes[1][j]
        ax.set_axis_off()
        _fill(ax, [b.polygons(64)])
        ax.set_xlim(-60, 500)
        ax.set_ylim(-580, -20)
        ax.set_aspect("equal")
    fig.suptitle("The y's ball with both fixes. Top: change against Knuth's code (red = added ink). "
                 "Bottom: the result", fontsize=12)  # fmt: skip
    fig.tight_layout()
    path = OUT / "y-fixes.png"
    fig.savefig(path, dpi=100)
    plt.close(fig)
    return path


def _only_in(a, b):
    """Items of `a` that `b` does not paint (the logged ordinals aside)."""
    def key(it):
        return (it.kind, it.sign, it.cyclic, tuple(it.knots), tuple(it.pen), it.op)

    theirs = [key(it) for it in b.items]
    out = []
    for it in a.items:
        if key(it) in theirs:
            theirs.remove(key(it))
        elif it.knots:
            out.append(it)
    return out


def g_ear() -> Path:
    """The g at wght 800, wdth 90, opsz 24, where Knuth's ear bulb (romanl.mf:218)
    loses its cut like the y's: Knuth's code against the shipped overlay."""
    loc = Location(800, 90, 24, 0)
    knuth, shipped = knuth_char(loc, ord("g")), chars_at(loc)[ord("g")]
    a, b = build_outline(knuth), build_outline(shipped)
    gone, new = _only_in(knuth, shipped), _only_in(shipped, knuth)
    k = units_per_px(shipped)
    boxes = np.array([[v * k for v in it.bbox()] for it in gone + new])
    x0, y0 = boxes[:, :2].min(axis=0)
    x1, y1 = boxes[:, 2:].max(axis=0)
    cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, 0.75 * max(x1 - x0, y1 - y0)
    fig, axes = plt.subplots(1, 5, figsize=(22, 5.4))
    for ax, (title, out, items) in zip(axes[:2], [("Knuth's code", a, gone),
                                                  ("shipped (bulb-cut, bulb-nick)", b, new)]):  # fmt: skip
        ax.set_axis_off()
        ax.set_aspect("equal")
        _fill(ax, [out.polygons(48)])
        ax.set_xlim(-60, out.advance + 60)
        ax.set_ylim(-700, 1300)
        ax.set_title(title, fontsize=12)
    for ax, (title, out, items) in zip(axes[2:], [("Knuth's ear: its pieces", a, gone),
                                                  ("shipped ear: its pieces", b, new)]):  # fmt: skip
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        _fill(ax, [out.polygons(64)], colour="#d0d0d0")
        for it in items:
            segs = knots_to_segs(it.knots, it.cyclic, k)
            cb = _bez(segs)
            ax.plot(cb[:, 0], cb[:, 1], color="#c0392b", lw=1.6)
            pts = np.array([sg[0] for sg in segs])
            ax.plot(pts[:, 0], pts[:, 1], "o", color="#c0392b", ms=5)
        ax.set_xlim(cx - r, cx + r)
        ax.set_ylim(cy - r, cy + r)
        knots = ", ".join(str(len(it.knots)) for it in items)
        ax.set_title(f"{title}\nknots: {knots}", fontsize=11)
    ra, rb = _raster(a, cx - r, cy - r, 2 * r), _raster(b, cx - r, cy - r, 2 * r)
    added, removed = int((rb & ~ra).sum()), int((ra & ~rb).sum())
    px = (2 * r / 400) ** 2
    img = np.ones(ra.shape + (3,))
    img[ra & rb] = 0.15
    img[rb & ~ra] = (0.85, 0.1, 0.1)
    img[ra & ~rb] = (0.1, 0.3, 0.9)
    ax = axes[4]
    ax.imshow(img, origin="lower", extent=(cx - r, cx + r, cy - r, cy + r))
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("ink: red added, blue removed", fontsize=11)
    fig.suptitle(f"The g at wght 800, wdth 90, opsz 24: the ear's bulb has no crossing in "
                 f"Knuth's code (2-knot ball). Red: the pieces that differ. Ink in the zoom: "
                 f"+{added * px:.0f} u², -{removed * px:.0f} u²", fontsize=12)  # fmt: skip
    fig.tight_layout()
    out = ROOT / "notes" / "evidence" / "phase2" / "deviations"
    out.mkdir(parents=True, exist_ok=True)
    path = out / "g-ear.png"
    fig.savefig(path, dpi=100)
    plt.close(fig)
    return path


def knuth_char(loc: Location, code: int):
    """Character `code` at `loc` from Knuth's own bulb macro."""
    return chars_at(loc, omit=KNUTH_BULB)[code]


def _item_knots(ch):
    scale = units_per_px(ch)
    return [
        (it, knots_to_segs(it.knots, it.cyclic, scale)) for it in ch.items if it.knots
    ]


def y_bulb() -> Path:
    locs = [Location(700, 100, s, 0) for s in Y_SIZES]
    chars = [knuth_y(loc) for loc in locs]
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
    import sys

    OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["clamp"]:
        print(clamp_option())
        return 0
    if sys.argv[1:] == ["fixes"]:
        print(y_fixes())
        return 0
    if sys.argv[1:] == ["notch"]:
        print(y_notch())
        return 0
    if sys.argv[1:] == ["patch"]:
        print(y_patch())
        return 0
    if sys.argv[1:] == ["g"]:
        print(g_ear())
        return 0
    if sys.argv[1:] == ["cut"]:
        print(y_cut())
        return 0
    for f in (light_end, y_bulb, clamp_option):
        print(f())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
