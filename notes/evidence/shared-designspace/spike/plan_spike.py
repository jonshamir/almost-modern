"""THROWAWAY spike, re-run 2026-12-29 at phase-2 14dd568: the serif axis
against Phase 2's own structure plan (tools/geom/plan.make_plan).

The 2026-12-26 spike (run_spike.py) predates the structure plan and made
its masters compatible with its own padding (common.pad) and serif sizes
floored at 1e-4 em. This asks how much of that the product plan now does:
cmr10 (t = 0) and the sans end (t = 1, cmss10's numbers with cmr10's
switches) of H, n, a, e, given to make_plan as masters, in stages.

    PYTHONPATH=. python notes/evidence/shared-designspace/spike/plan_spike.py

Writes spike/plan_spike.md and ../serif-axis-plan.png. Patches only a
scratch copy of the overlay (common.overlay_dir); Knuth's files and the
committed overlay are read, never written. At most 4 worker processes.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import common  # noqa: E402
import zero_dish  # noqa: E402
from common import GLYPHS, S1, floored, lerp, read_params_any  # noqa: E402
from run_spike import FORCED, SWITCHES, ink_distance  # noqa: E402

from tools.check.point_budget import points, zero_length  # noqa: E402
from tools.geom.engine import build_outline  # noqa: E402
from tools.geom.outline import Contour, Element, Outline, Piece  # noqa: E402
from tools.geom.plan import make_plan  # noqa: E402
from tools.mfrun.run import run_mp  # noqa: E402
from tools.mfrun.spy import parse_spy  # noqa: E402
from tools.space.params import driver_text  # noqa: E402

WORKERS = 4
common.SCRATCH = Path(os.environ.get("ALM_SPIKE_SCRATCH", tempfile.gettempdir())) / "alm-serif-plan"

# The overlay's bulb (almbase.mf:128) changed after the first spike (the y
# fix: a cut found on the link's extension when the near-circle misses it).
# Same idea as common.S2 against the new line: at t = 0 the arc stays one
# segment of zero length instead of a single knot.
BULB = ("almbase.mf", 128, "filldraw subpath(0,alm_t_) of path_.r",
        "alm_t_:=max(0,alm_t_); filldraw (point 0 of path_.r)..controls "
        "(postcontrol 0 of subpath(0,alm_t_) of path_.r) and "
        "(precontrol 1 of subpath(0,alm_t_) of path_.r)..(point alm_t_ of path_.r)")
S3 = tuple(S1) + (BULB,)
TS = (0, 0.25, 0.5, 0.75, 1)  # masters 0, .5, 1; .25 and .75 are test points


FLOORS_ALL = ("dish#", "jut#", "cap_jut#", "tiny#")  # common.FLOORED
FLOORS_NO_DISH = ("jut#", "cap_jut#", "tiny#")
FULL = (0, 0.5, 1)  # the stages run at every t of TS; the others at 0 and 1 only


@dataclass(frozen=True)
class Stage:
    label: str
    patches: tuple = ()
    forced: dict | None = None
    floors: tuple = ()  # parameters floored at common.EPS (1e-4 em)
    zero_dish: bool = False  # the engine takes zero-depth lenses (zero_dish.py)
    no_hole: bool = False  # ... and never reads one as a hole
    full: bool = False


STAGES = [
    Stage("cmsxb10: switches only"),
    Stage("+ overlay patches (serif side, erase at 0, bulb arc)", S3),
    Stage("+ a's hook forced", S3, FORCED, full=True),
    Stage("+ floors on dish# only", S3, FORCED, ("dish#",)),
    Stage("+ floors on jut#, cap_jut#, tiny# only", S3, FORCED, FLOORS_NO_DISH),
    Stage("+ all four floors (the first spike's sans end)", S3, FORCED, FLOORS_ALL, full=True),
    Stage("+ zero-depth dish in the engine, floors on jut#, cap_jut#, tiny#", S3, FORCED,
          FLOORS_NO_DISH, True, full=True),
    Stage("+ zero-depth dish in the engine, no floors", S3, FORCED, (), True, full=True),
    Stage("+ zero-depth dish never a hole, no floors", S3, FORCED, (), True, True, full=True),
]


def _ts(st: Stage) -> tuple:
    return TS if st.full else (0, 1)


def _run(job):
    tag, p, ov, forced = job
    out = common.SCRATCH / "runs" / tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "almspk.mf").write_text(driver_text(p, "overlay", forced), encoding="latin-1")
    res = run_mp("almspk", out / "mp", overlay=ov, search=[out])
    chars = {c.code: c for c in parse_spy(res.spy.read_text())}
    return tag, {c: chars[c] for c in GLYPHS.values()}, len(res.errors), _no_cut(out / "mp" / "almspk.log")


def _no_cut(log: Path) -> str:
    """The characters whose bulb found no cut (almbase.mf:128's errmessage):
    each error belongs to the next character shipped ("[code]" in the log)."""
    text = log.read_text(encoding="latin-1")
    marks = [(m.start(), int(m.group(1))) for m in re.finditer(r"\[(\d+)\]", text)]
    codes = []
    for m in re.finditer("! bulb: no cut", text):
        nxt = [c for at, c in marks if at > m.start()]
        if nxt and nxt[0] not in codes:
            codes.append(nxt[0])
    return " ".join(chr(c) if 32 < c < 127 else f"#{c}" for c in sorted(codes))


def _plan(job):
    """make_plan over the masters; then every location of the stage built with it."""
    g, label, chars, masters, zero = job
    with zero_dish.installed(zero[0], not zero[1]):
        try:
            plan = make_plan([chars[t] for t in masters], default=0)
        except Exception as e:  # noqa: BLE001 - a spike: record whatever stops it
            return g, label, f"{type(e).__name__}: {e}"[:400], None
        built = {}
        for t, ch in chars.items():
            try:
                built[t] = build_outline(ch, plan=plan)
            except Exception as e:  # noqa: BLE001
                built[t] = f"{type(e).__name__}: {e}"[:300]
    return g, label, "ok", (plan, built)


def _unplanned(job):
    g, tag, ch, zero = job
    with zero_dish.installed(zero[0], not zero[1]):
        try:
            return g, tag, build_outline(ch)
        except Exception as e:  # noqa: BLE001
            return g, tag, f"{type(e).__name__}: {e}"[:300]


def blend(a: Outline, b: Outline, t: float) -> Outline:
    pieces = []
    for pa, pb in zip(a.pieces, b.pieces):
        conts = [Contour([Element(ea.kind, ea.src, (1 - t) * ea.segs + t * eb.segs, ea.line)
                          for ea, eb in zip(ca.elements, cb.elements)], ca.reversed)
                 for ca, cb in zip(pa.contours, pb.contours)]
        pieces.append(Piece(pa.ordinal, pa.op, conts))
    return Outline(a.code, a.name, (1 - t) * a.advance + t * b.advance, pieces)


def zero_elements(o: Outline) -> list[tuple]:
    """(piece ordinal, kind, src, point) of every element of no length."""
    return [(p.ordinal, e.kind, e.src, e.segs[0, 0]) for p in o.pieces for c in p.contours
            for e in c.elements if zero_length(e.segs)]


def main() -> None:
    r, s = read_params_any("cmr10"), read_params_any("cmss10")
    plain = common.overlay_dir(())
    jobs = [("cmr10", r, plain, None), ("cmss10", s, plain, None)]
    for i, st in enumerate(STAGES):
        for t in _ts(st):
            p = lerp(r, s, t, SWITCHES)
            p = floored(p, names=st.floors) if st.floors else p
            jobs.append((f"s{i}-t{t}", p, common.overlay_dir(st.patches), st.forced))
    runs, errors = {}, []
    with ProcessPoolExecutor(WORKERS) as ex:
        for tag, chars, nerr, first in ex.map(_run, jobs):
            runs[tag] = chars
            if nerr:
                errors.append(f"{tag}: {nerr} errors, `bulb: no cut` in {first}")

    plan_jobs, un_jobs = [], []
    for g, c in GLYPHS.items():
        un_jobs += [(g, "cmr10", runs["cmr10"][c], (False, False)), (g, "cmss10", runs["cmss10"][c], (False, False))]
        for i, st in enumerate(STAGES):
            chars = {t: runs[f"s{i}-t{t}"][c] for t in _ts(st)}
            plan_jobs.append((g, st.label, chars, (0, 1), (st.zero_dish, st.no_hole)))
            if st.full:
                plan_jobs.append((g, st.label + " [masters 0, .5, 1]", chars, FULL, (st.zero_dish, st.no_hole)))
            un_jobs += [(g, f"s{i}-t{t}", runs[f"s{i}-t{t}"][c], (st.zero_dish, st.no_hole)) for t in (0, 1)]
    with ProcessPoolExecutor(WORKERS) as ex:
        planned = list(ex.map(_plan, plan_jobs))
        unplanned = {(g, t): o for g, t, o in ex.map(_unplanned, un_jobs)}

    lines = ["# Serif axis against Phase 2's structure plan (generated by spike/plan_spike.py)", "",
             "Re-run 2026-12-29 at phase-2 14dd568. The masters, t = 0 (cmr10) and t = 1",
             "(cmss10's numbers, cmr10's switches), are given to `tools.geom.plan.make_plan`",
             "together, as Phase 2 builds its masters. Floors are at 1e-4 em (0.2 units).", "",
             "## Does the product plan accept both ends?", "",
             "| stage | " + " | ".join(GLYPHS) + " |", "|---|" + "---|" * len(GLYPHS)]
    table, msgs = {}, []
    for g, label, status, _ in planned:
        table.setdefault(label, {})[g] = "plans" if status == "ok" else "refused"
        if status != "ok":
            msgs.append(f"- {label}, {g}: {status}")
    for label, row in table.items():
        lines.append(f"| {label} | " + " | ".join(row.get(g, "") for g in GLYPHS) + " |")
    lines += ["", "Refusals:", ""] + (msgs or ["- none"])

    lines += ["", "## t = 0 of every stage is cmr10", "",
              "Each stage's t = 0 against Knuth's cmr10 (both unplanned): the patches and",
              "floors act only at zero size.", "", "| glyph | " + " | ".join(
                  f"s{i}" for i in range(len(STAGES))) + " |", "|---|" + "---|" * len(STAGES)]
    for g in GLYPHS:
        base = unplanned[(g, "cmr10")]
        row = []
        for i in range(len(STAGES)):
            o = unplanned[(g, f"s{i}-t0")]
            row.append("error" if isinstance(o, str) else
                       f"{'same' if o.signature() == base.signature() else 'DIFFERS'}, "
                       f"{ink_distance(o, base):.0f} u")
        lines.append(f"| {g} | " + " | ".join(row) + " |")

    lines += ["", "## Built with the plan", "",
              "The last stage that plans each glyph, with masters 0, .5, 1. t = 0 against",
              "Knuth's cmr10 (unplanned) and blend error are visible-outline distances",
              "(units, UPM 2000, raster at 2 units): blend error between the linear blend",
              "of the planned masters and the planned direct build at t = .25 and .75. The",
              "tolerance between anchors is now 80 units.", "",
              "| glyph | stage | t=0 vs cmr10 | zero-length elements at t=1 | blend error .25 / .75 | points (plan) |",
              "|---|---|---|---|---|---|"]
    figure, best = {}, {}
    for g, label, status, res in planned:
        if status == "ok" and label.endswith("[masters 0, .5, 1]"):
            best[g] = (label, res)  # STAGES run from least to most: keep the last
    for g, (label, (plan, built)) in best.items():
        bad = {t: o for t, o in built.items() if isinstance(o, str)}
        if bad:
            lines.append(f"| {g} | {label} | | | build failed: {bad} | |")
            continue
        d0 = ink_distance(built[0], unplanned[(g, "cmr10")])
        z1 = zero_elements(built[1])
        kinds = sorted({k for _, k, _, _ in z1})
        z_txt = f"{len(z1)} ({', '.join(kinds)})" if z1 else "0"
        errs = []
        for t in (0.25, 0.75):
            a, b = (0, 0.5) if t < 0.5 else (0.5, 1)
            errs.append(f"{ink_distance(blend(built[a], built[b], (t - a) / (b - a)), built[t]):.0f}")
        lines.append(f"| {g} | {label} | {d0:.0f} | {z_txt} | {' / '.join(errs)} | {points(built[0])} |")
        figure[g] = (label, built, z1)
    lines += ["", "MetaPost errors (sans-end runs; the overlay's y-fix guard, almbase.mf:128):", ""]
    lines += [f"- {e}" for e in errors] or ["- none"]
    (HERE / "plan_spike.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    if figure:
        render(figure, {g: unplanned[(g, "cmss10")] for g in GLYPHS}, HERE.parent / "serif-axis-plan.png")


def render(figure: dict, cmss: dict, path: Path) -> None:
    """Per glyph: t = 0, .5, 1 built with one product plan, outlines drawn
    over the fill, zero-length elements of t = 1 as red rings; then Knuth's
    cmss10."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath

    from tools.geom.bezier import flatten

    def draw(ax, o):
        for piece in o.pieces:
            for cnt in piece.contours:
                poly = flatten(cnt.segs(), 24)
                path = MPath([*poly, poly[0]], [MPath.MOVETO] + [MPath.LINETO] * (len(poly) - 1) + [MPath.CLOSEPOLY])
                ax.add_patch(PathPatch(path, fc=(0, 0, 0, 0.18) if piece.op != "erase" else (1, 1, 1, 0.8),
                                       ec="black", lw=0.5))

    def focus(o, z1):
        """A 320-unit window: on the first zero-length element at t = 1, else on
        the glyph's lower-left foot."""
        if z1:
            return z1[0][3]
        pts = np.concatenate([c.segs().reshape(-1, 2) for p in o.pieces for c in p.contours])
        return np.array((pts[:, 0].min() + 60, 40.0))

    cols = ["t = 0 (cmr10)", "t = 0.5", "t = 1 (sans end)", "cmss10 (Knuth)",
            "t = 0, detail", "t = 1, detail"]
    fig, axes = plt.subplots(len(figure), len(cols), figsize=(2.1 * len(cols), 2.2 * len(figure)))
    for i, (g, (label, built, z1)) in enumerate(figure.items()):
        at = focus(built[1], z1)
        outs = [built[0], built.get(0.5), built[1], cmss[g], built[0], built[1]]
        for j, o in enumerate(outs):
            ax = axes[i][j]
            if o is not None and not isinstance(o, str):
                draw(ax, o)
            if j in (2, 5):
                for _, _, _, pt in z1:
                    ax.plot(*pt, "o", ms=5 if j == 2 else 9, mfc="none", mec="red", mew=0.9)
            if j < 4:
                ax.set_xlim(-60, 1460); ax.set_ylim(-120, 1440)
            else:
                ax.set_xlim(at[0] - 160, at[0] + 160); ax.set_ylim(at[1] - 160, at[1] + 160)
            ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
            for side in ax.spines.values():
                side.set_visible(j >= 4); side.set_color("0.7")
            if i == 0:
                ax.set_title(cols[j], fontsize=9)
            if j == 0:
                ax.set_ylabel(label.replace(" [masters 0, .5, 1]", "").lstrip("+ "), fontsize=6, wrap=True)
    fig.suptitle("One Phase 2 structure plan from cmr10 to the sans end; every piece and contour "
                 "drawn (grey: paint, white: erase);\nred rings: elements of zero length at t = 1 "
                 "(the zero-size serifs, dishes and joins)", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    print("wrote", path)


if __name__ == "__main__":
    main()
