"""Where the points go, and how many could go (notes/phase2-points.md).

    python -m tools.check.point_budget            # the four Phase 1 masters

Counts points by element kind in each master, then, over the elements every
master has, how many are straight in every master (a line instead of k
cubics) and how many joins are zero-length in every master (droppable).
Both savings keep the masters compatible: an element is changed only where
it is the same kind of thing in all of them.
"""

from __future__ import annotations

import argparse
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.geom.bezier import TINY
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import parse_spy

MASTERS = ["cmr10", "cmb10", "cmr5", "cmr17"]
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("fonts", nargs="*", default=MASTERS)
    args = ap.parse_args(argv)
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
