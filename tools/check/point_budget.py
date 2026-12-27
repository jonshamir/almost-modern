"""Where the points go, and how many could go (notes/phase2-points.md).

    python -m tools.check.point_budget            # the four Phase 1 masters
    python -m tools.check.point_budget --plan     # planned (tools/geom/plan.py)

Counts points by element kind in each master, then, over the elements every
master has, how many are straight in every master (a line instead of k
cubics) and how many joins are zero-length in every master (droppable).
Both savings keep the masters compatible: an element is changed only where
it is the same kind of thing in all of them.

With --plan, every glyph is planned across PLAN_MASTERS (the shipped design,
through tools.space.generate) and built with its plan: the default's points
before and after, whether the masters are compatible and within the tight
tolerance, written to notes/evidence/phase2/points.md with a figure,
points.png.
"""

from __future__ import annotations

import argparse
import tempfile
from dataclasses import replace
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.geom.bezier import TINY
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import parse_spy

MASTERS = ["cmr10", "cmb10", "cmr5", "cmr17"]
# the default (cmr10), cmb10, and the optical size axis' ends: wght, wdth, opsz, slnt
PLAN_MASTERS = ((400, 100, 10, 0), (700, 100, 10, 0), (400, 100, 5, 0), (400, 100, 24, 0))
EVIDENCE = Path(__file__).resolve().parents[2] / "notes" / "evidence" / "phase2"
FIGURE_GLYPHS = ((ord("Q"), "Q"), (0o15, "fl"), (ord("5"), "5"))
STRAIGHT = 0.25  # units: every control point this close to the chord


def straight(segs: np.ndarray, tol: float = STRAIGHT) -> bool:
    pts = segs.reshape(-1, 2)
    a, b = segs[0, 0], segs[-1, 3]
    d = b - a
    n = float(np.hypot(*d))
    if n < TINY:
        return bool(np.hypot(*(pts - a).T).max() <= tol)
    normal = np.array([-d[1], d[0]]) / n
    return bool(np.abs((pts - a) @ normal).max() <= tol)


def zero_length(segs: np.ndarray) -> bool:
    return bool((np.hypot(*(segs - segs[:, :1]).transpose(2, 0, 1)).max(axis=1) <= TINY).all())


def points(outline) -> int:
    """Points of an outline in the font: 3 per cubic (on- and off-curve), 1
    per line element (tools/geom/plan.py)."""
    return sum(
        1 if e.line else 3 * len(e.segs)
        for p in outline.pieces
        for c in p.contours
        for e in c.elements
    )


def plan_glyph(
    code: int, locations: tuple[tuple[float, ...], ...], side: int | None = None
) -> dict:
    """One glyph planned across masters at `locations` (wght, wdth, opsz,
    slnt; the first is the default), each master on its a and 7 rule's side,
    or for the a and the 7 on `side` in all of them (the glyph and its
    alternate): whether the planned masters are compatible, their tight
    distances, and the default's points without and with the plan. A pool
    worker."""
    from tools.check.compare import tight_distance
    from tools.geom.plan import PlanError, make_plan
    from tools.space.axes import Location
    from tools.space.branches import BRANCHES, forced_for
    from tools.space.generate import chars_at

    hooks = {c: hook for hook, c in BRANCHES.values()}

    def forced(loc: Location) -> dict[str, int]:
        if side is None or code not in hooks:
            return forced_for(loc)
        return {**forced_for(loc), hooks[code]: side}

    locs = [Location(*map(float, loc)) for loc in locations]
    chs = [chars_at(loc, forced=forced(loc))[code] for loc in locs]
    before = points(build_outline(chs[0]))
    try:
        plan = make_plan(chs)
    except PlanError as e:
        return {"code": code, "side": side, "error": str(e), "before": before}
    outs = [build_outline(ch, plan=plan) for ch in chs]
    flags = {tuple(c.reversed for p in o.pieces for c in p.contours) for o in outs}
    return {
        "code": code,
        "name": chs[0].name,
        "side": side,
        "compatible": len({o.signature() for o in outs}) == 1 and len(flags) == 1,
        "tight": [tight_distance(ch, o) for ch, o in zip(chs, outs)],
        "before": before,
        "after": points(outs[0]),
        # the plan without its lines and drops: k and never-delete alone
        "unlined": points(build_outline(chs[0], plan=replace(plan, lines=set(), drop=set()))),
        "lines": len(plan.lines),
        "drop": len(plan.drop),
        "k": dict(Counter(plan.k.values())),
    }


def survey(font: str) -> tuple[Counter, Counter, dict]:
    """(points by kind, elements by kind, {element key: (kind, straight, zero)})."""
    with tempfile.TemporaryDirectory() as tmp:
        chars = parse_spy(run_mp(font, Path(tmp)).spy.read_text())
    pts, n, elems = Counter(), Counter(), {}
    for ch in chars:
        out = build_outline(ch)
        for pi, piece in enumerate(out.pieces):
            for ci, c in enumerate(piece.contours):
                for ei, e in enumerate(c.source_order()):
                    pts[e.kind] += 3 * len(e.segs)
                    n[e.kind] += 1
                    elems[(ch.code, pi, ci, ei)] = (
                        e.kind, len(e.segs), straight(e.segs), zero_length(e.segs))
    return pts, n, elems


def _plan_all(workers: int | None) -> list[dict]:
    from tools.space.axes import Location
    from tools.space.branches import BRANCHES
    from tools.space.generate import chars_at
    from tools.space.pool import run_parallel

    codes = sorted(chars_at(Location(*map(float, PLAN_MASTERS[0]))))
    alternates = {code for _, code in BRANCHES.values()}
    jobs = [
        (plan_glyph, (code, PLAN_MASTERS, side), {})
        for code in codes
        for side in ((0, 1) if code in alternates else (None,))
    ]
    results = run_parallel(jobs, workers)
    return [r.value if r.ok else {"code": job[1][0], "error": r.error}
            for job, r in zip(jobs, results)]  # fmt: skip


def _label(r: dict) -> str:
    name = r.get("name", str(r["code"]))
    return name + (f" (side {r['side']})" if r.get("side") is not None else "")


def plan_report(results: list[dict]) -> str:
    """notes/evidence/phase2/points.md."""
    glyphs = [r for r in results if r.get("side") in (None, 0)]
    ok = [r for r in glyphs if "after" in r]
    before = sum(r["before"] for r in ok)
    unlined = sum(r["unlined"] for r in ok)
    after = sum(r["after"] for r in ok)
    bad = [r for r in results if "error" in r or not r["compatible"] or max(r["tight"]) > 2.0]
    k = Counter()
    for r in ok:
        k.update(r["k"])
    locs = ", ".join(f"({', '.join(f'{v:g}' for v in loc)})" for loc in PLAN_MASTERS)
    lines = [
        "# Points with the structure plan",
        "",
        "Generated by `python -m tools.check.point_budget --plan`. Figure: `points.png`.",
        "",
        f"Masters (wght, wdth, opsz, slnt): {locs}; the first is the default. "
        "Each glyph is planned across them (`tools/geom/plan.py`) and every "
        "master built with the plan; the a and the 7 are planned on each side "
        "of their switch (the glyph and its alternate). Points are the "
        "default's: 3 per cubic, 1 per line.",
        "",
        "| | points | of Phase 1 |",
        "|---|---:|---:|",
        f"| Phase 1 (k = 3, no plan) | {before} | 100% |",
        f"| planned k and never-delete, no lines or drops | {unlined} | {unlined / before:.0%} |",
        f"| the plan (also lines and drops) | {after} | {after / before:.0%} |",
        "",
        f"Glyphs: {len(ok)} planned of {len(glyphs)}. Compatible in every master and within "
        f"the tight tolerance in every master: {len(results) - len(bad)} of {len(results)} plans.",
        "",
        "Cubics per segment offset (k), over all pen segments: "
        + ", ".join(f"k = {v}: {k[v]}" for v in sorted(k)) + ".",
        "",
    ]
    if bad:
        lines += ["## Not planned or not within tolerance", ""]
        for r in bad:
            why = r.get("error") or (
                f"tight {max(r['tight']):.2f}" if r["compatible"] else "incompatible")
            lines.append(f"- {_label(r)}: {why}")
        lines.append("")
    lines += ["## Per glyph", "", "| glyph | Phase 1 | planned | lines | drops |",
              "|---|---:|---:|---:|---:|"]  # fmt: skip
    for r in sorted(ok, key=lambda r: r["code"]):
        lines.append(f"| {_label(r)} | {r['before']} | {r['after']} | {r['lines']} | {r['drop']} |")
    return "\n".join(lines) + "\n"


def plan_figure(results: list[dict], path: Path) -> None:
    """The savings, and Q, fl and 5 in the four masters with their points
    numbered alike."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from tools.geom.plan import make_plan
    from tools.space.axes import Location
    from tools.space.branches import forced_for
    from tools.space.generate import chars_at

    locs = [Location(*map(float, loc)) for loc in PLAN_MASTERS]
    glyphs = [r for r in results if r.get("side") in (None, 0) and "after" in r]
    fig = plt.figure(figsize=(16, 15))
    grid = fig.add_gridspec(len(FIGURE_GLYPHS) + 1, len(locs), height_ratios=[0.7] + [1] * 3)
    ax = fig.add_subplot(grid[0, :])
    bars = [sum(r[key] for r in glyphs) for key in ("before", "unlined", "after")]
    names = ["Phase 1 (k = 3)", "planned k, never-delete", "the plan (+ lines, drops)"]
    ax.barh(names[::-1], bars[::-1], color=["#4a7", "#9bd", "#bbb"])
    for y, v in enumerate(bars[::-1]):
        ax.text(v, y, f"  {v} ({v / bars[0]:.0%})", va="center")
    ax.set_xlim(0, bars[0] * 1.25)
    ax.set_title(f"Points of the default master, {len(glyphs)} glyphs")
    for row, (code, label) in enumerate(FIGURE_GLYPHS, 1):
        chs = [chars_at(loc, forced=forced_for(loc))[code] for loc in locs]
        plan = make_plan(chs)
        for col, (loc, ch) in enumerate(zip(locs, chs)):
            out = build_outline(ch, plan=plan)
            ax = fig.add_subplot(grid[row, col])
            ax.set_aspect("equal")
            ax.axis("off")
            for poly in out.polygons(16):
                ax.fill(*poly.T, color="#ddd", lw=0)
            pts = np.vstack([_points_of(e) for p in out.pieces for c in p.contours
                             for e in c.elements])  # fmt: skip
            for poly in out.polygons(16):
                ax.plot(*poly.T, color="k", lw=0.5)
            n = len(pts)
            ax.scatter(*pts.T, s=7, c=plt.cm.hsv(np.arange(n) % 37 / 37), zorder=3)
            ax.set_title(f"{label} at {loc.wght:g}/{loc.wdth:g}/{loc.opsz:g}: {n} points", fontsize=9)
    fig.suptitle("Structure plan: savings, and points numbered alike in four masters "
                 "(colour = point index)")  # fmt: skip
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="white")
    plt.close(fig)


def _points_of(e) -> np.ndarray:
    """An element's points as written: its start for a line, else each
    cubic's start and two controls."""
    if e.line:
        return e.segs[:1, 0]
    return e.segs[:, :3].reshape(-1, 2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("fonts", nargs="*", default=MASTERS)
    ap.add_argument("--plan", action="store_true", help="plan every glyph (tools/geom/plan.py)")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)
    if args.plan:
        results = _plan_all(args.workers)
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        report = plan_report(results)
        (EVIDENCE / "points.md").write_text(report)
        plan_figure(results, EVIDENCE / "points.png")
        print(report.split("## Per glyph")[0])
        return 0
    with ProcessPoolExecutor() as pool:
        res = dict(zip(args.fonts, pool.map(survey, args.fonts)))
    first = args.fonts[0]
    pts, n, _ = res[first]
    total = sum(pts.values())
    print(f"{first}: {total} points (cubic on- and off-curve, 3 per cubic)")
    for k in sorted(pts, key=lambda k: -pts[k]):
        print(f"  {k:5s} {n[k]:5d} elements  {pts[k]:6d} points ({pts[k] / total:.0%})")
    common = set.intersection(*(set(r[2]) for r in res.values()))
    same = [key for key in common if len({r[2][key][:2] for r in res.values()}) == 1]
    lines = [key for key in same if res[first][2][key][0] == "seg"
             and all(r[2][key][2] for r in res.values())]  # fmt: skip
    drops = [key for key in same if res[first][2][key][0] == "join"
             and all(r[2][key][3] for r in res.values())]  # fmt: skip
    # a straight segment: k cubics (3k points) become one line (1 point)
    saved_lines = sum(3 * res[first][2][key][1] - 1 for key in lines)
    saved_joins = sum(3 * res[first][2][key][1] for key in drops)
    segs = sum(1 for key in same if res[first][2][key][0] == "seg")
    joins = sum(1 for key in same if res[first][2][key][0] == "join")
    print(f"elements matching in all of {', '.join(args.fonts)}: {len(same)}")
    print(f"  segments straight in every master: {len(lines)} of {segs}, saves {saved_lines} points")
    print(f"  joins zero-length in every master: {len(drops)} of {joins}, saves {saved_joins} points")
    left = total - saved_lines - saved_joins
    print(f"  {first} after both: {left} points ({left / total:.0%} of now)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
