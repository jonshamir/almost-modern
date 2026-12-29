"""The structure plan: the engine's decisions made once across masters.

Spec §1c; notes/phase1-carryover.md §3-§4. Each master built alone makes its
own decisions (cubics per segment, crossing strokes, contour directions, where
cuts cross, which corner a cut keeps), and masters whose decisions differ stop
being compatible. make_plan() builds every master of a glyph together, item by
item, and makes each decision from all of them at once, where the engine
makes it:

- k: per pen item segment, the fewest cubics (1..K_MAX) whose offset lies
  within K_ERROR of the K_REF-cubic offset in every master;
- crossing: a self-crossing filldraw's crossing strokes, the union over
  masters, whatever the pen (a null pen's strokes have no area);
- turn: a contour is turned round in every master if it runs clockwise in
  the master where its area is largest (the default's sign can be noise:
  cmr10's 5 has a source area of -0.60);
- knot_snaps: a cut crossing within SNAP_WINDOW of an element boundary in any
  master goes on the same element in every master (on the one the masters
  away from the boundary agree on, else splice()'s choice);
- dish_tips: a dish tip's crossing goes onto the element boundary that is
  within TIP_REACH of it in the most masters (the default's own on a tie),
  and the cut starts on the lens curve's point nearest it;
- cut_corners: the cutter knot a cut keeps sharp is the one most masters
  keep (the default's on a tie); a master whose cut does not pass that knot
  keeps its own (the default may keep none where a slanted master's cut
  turns a sharp corner: fl at wght 300 opsz 5 slnt -12);
- stretches: never delete. Where masters' cuts cross different elements, the
  cut keeps every element any master keeps; a master that cuts one away keeps
  it at zero length where it vanished (negative.splice_planned);
- zero_dishes: never delete, for a whole cut. Where a dish's lens cuts a
  piece in some masters and misses it in the others (fl and ffl at wght 800
  wdth 80: the f's and the l's foot serifs run into one, and the l's dish
  bites the f's serif too), the masters it misses take the cut at zero
  length, at an element boundary inside the stretch the others cut away
  (dish.zero_dish), so their curves are exactly their own (Jon, 2026-12-29);
- lines and drop: elements straight (within STRAIGHT, and not past their
  ends) in every master become one straight cubic written as a line, and
  elements of no length in every master go.

The keys follow the engine's order of work: items and pieces by index, cut
crossings as negative.crossing_key(), elements as ElementKey in the source's
order. build_outline(ch, plan=plan) applies the plan to any of the masters.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial

import numpy as np

from tools.check.point_budget import STRAIGHT, straight, zero_length
from tools.check.raster import units_per_px
from tools.geom.bezier import TINY, fit_offset, flatten, knots_to_segs, unit_tangent
from tools.geom.dish import TIP_REACH, near_tip, tip_gap
from tools.geom.engine import (
    CROSSING_SLOTS,
    SNAP_WINDOW,
    Action,
    EngineConfig,
    PlanError,
    Planned,
    _negative,
    crossing_key,
    element_keys,
    own_target,
    paint_shape,
    snapped,
    tip_params,
    zero_where,
)
from tools.geom.negative import CutError, Stretch, locate, stretch_of
from tools.geom.stroke import _close_gaps, _directions, _orientation, crossing_segments
from tools.mfrun.analysis import _dist_to_polyline
from tools.mfrun.spy import Char, Item

K_MAX = 4  # most cubics per offset
K_ERROR = 0.5  # units: how far an offset may lie from the K_REF-cubic one
K_REF = 8  # cubics of the reference offset
K_SAMPLES = 64  # points per cubic when offsets are compared

ElementKey = tuple[int, int, int]  # piece index, contour index, element index (source order)

__all__ = ["K_ERROR", "K_MAX", "SNAP_WINDOW", "ElementKey", "GlyphPlan", "PlanError", "make_plan"]


@dataclass
class GlyphPlan:
    k: dict[tuple[float, int], int] = field(default_factory=dict)  # (item ordinal, segment) -> cubics
    crossing: dict[float, list[int]] = field(default_factory=dict)  # filldraw ordinal -> segments
    lines: set[ElementKey] = field(default_factory=set)
    drop: set[ElementKey] = field(default_factory=set)
    turn: set[tuple[int, int]] = field(default_factory=set)  # (piece, contour) turned round
    # (cutter ordinal, 2 * piece + side) -> element
    knot_snaps: dict[tuple[float, int], int] = field(default_factory=dict)
    # (cutter ordinal, piece) -> cutter knot kept sharp, -1 for none
    cut_corners: dict[tuple[float, int], int] = field(default_factory=dict)
    # (dish ordinal, piece) -> element boundaries (contour parameters) the
    # entering and leaving crossings go to, nan for none
    dish_tips: dict[tuple[float, int], tuple[float, float]] = field(default_factory=dict)
    # (cutter ordinal, piece) -> the elements kept round the cut (splice_planned)
    stretches: dict[tuple[float, int], Stretch] = field(default_factory=dict)
    # (dish ordinal, piece) -> where the masters the lens misses cut it at zero
    # length: (element, 1) at its end, (element, 0) at its start
    zero_dishes: dict[tuple[float, int], tuple[int, int]] = field(default_factory=dict)
    # engine.paint_shape() of every master; build_outline refuses other paint
    # (empty: not checked)
    paint: tuple = ()


# --- k and crossing: from the paint alone --------------------------------


def _offset_error(s: np.ndarray, r: float, k: int, ref: np.ndarray) -> float:
    fit = _close_gaps(fit_offset(s, r, k, partial(unit_tangent, s)))
    pts = flatten(fit, K_SAMPLES)
    return float(max(_dist_to_polyline(pts, ref, False).max(),
                     _dist_to_polyline(ref, pts, False).max()))  # fmt: skip


def _runs_straight(segs: np.ndarray, tol: float) -> bool:
    """Whether cubics run straight from their first point to their last:
    every point within tol of the chord, and none more than tol past its
    ends (a cubic that doubles back along its chord is not a line)."""
    if not straight(segs, tol):
        return False
    d = segs[-1, 3] - segs[0, 0]
    length = float(np.hypot(*d))
    if length <= 0:
        return False
    along = (segs.reshape(-1, 2) - segs[0, 0]) @ d / length
    return bool(((along >= -tol) & (along <= length + tol)).all())


def _line(s: np.ndarray) -> bool:
    """Whether a cubic is a straight run from its start to its end, to TINY."""
    return _runs_straight(s[None], TINY)


def _pen_items(ch: Char) -> list[tuple[Item, np.ndarray, float]]:
    scale = units_per_px(ch)
    out = []
    for item in ch.items:
        if _negative(item) or item.op not in ("filldraw", "draw"):
            continue
        shape, major, _, _ = item.pen_shape()
        out.append((item, knots_to_segs(item.knots, item.cyclic, scale), major / 2 * scale))
    return out


def plan_crossing(masters: Sequence[Char]) -> dict[float, list[int]]:
    """Per self-crossing filldraw, the union over masters of its crossing
    segments."""
    out: dict[float, set[int]] = {}
    for ch in masters:
        for item, segs, _ in _pen_items(ch):
            if item.op == "filldraw":
                if len(segs) >= CROSSING_SLOTS:
                    raise NotImplementedError("a path with CROSSING_SLOTS segments or more")
                found = crossing_segments(segs)
                if found:
                    out.setdefault(item.ordinal, set()).update(found)
    return {o: sorted(s) for o, s in out.items()}


def plan_k(masters: Sequence[Char], crossing: dict[float, list[int]]) -> dict[tuple[float, int], int]:
    """Per pen item segment, the fewest cubics, at most K_MAX, whose offset
    is within K_ERROR of the K_REF-cubic offset in every master, on each
    side the pieces use (a filldraw's outer side; both sides of a draw and of
    a crossing stroke)."""
    k: dict[tuple[float, int], int] = {}
    for ch in masters:
        for item, segs, r in _pen_items(ch):
            cyclic = item.op == "filldraw"
            dirs = _directions(segs, cyclic)
            outer = _orientation(segs) if cyclic else 1
            both = set(crossing.get(item.ordinal, [])) if cyclic else set(range(len(segs)))
            for i, (s, d) in enumerate(zip(segs, dirs)):
                key = (item.ordinal, i)
                k.setdefault(key, 1)
                if d is not None or _line(s):
                    continue  # moved aside, or a line: exact in one cubic
                for side in (outer, -outer) if i in both else (outer,):
                    ref = flatten(_close_gaps(fit_offset(s, side * r, K_REF, partial(unit_tangent, s))),
                                  K_SAMPLES)  # fmt: skip
                    while k[key] < K_MAX and _offset_error(s, side * r, k[key], ref) > K_ERROR:
                        k[key] += 1
    return k


# --- the rest: decided while building every master together -----------------


def _check_paint(masters: Sequence[Char]) -> tuple:
    """The masters' common paint_shape(); PlanError if they differ."""
    first = paint_shape(masters[0])
    for ch in masters[1:]:
        if paint_shape(ch) != first:
            raise PlanError(f"{ch.name}: the masters' paint items differ")
    return first


def _decide_cut(
    plan: GlyphPlan,
    ordinal: float,
    group: list[Action],
    contours: list,
    default: int,
) -> None:
    """Plan one cut of one piece from every master's probe. Masters whose
    action is "zero" (the lens misses the piece: zero_dishes) take no part in
    the tips and knot snaps, and are cut at their planned place."""
    a0 = group[default]
    piece = a0.piece
    key = (ordinal, piece)
    # the masters that do cut, and the one that decides ties (the default if
    # it cuts)
    live = [m for m, a in enumerate(group) if a.kind != "zero"]
    tie = default if default in live else live[0]
    if a0.kind in ("dish", "zero"):
        tips = []
        for side in (0, 1):
            own = {m: (group[m].probe.tip_enter, group[m].probe.tip_leave)[side] for m in live}
            found = {m: (group[m].probe.g_enter, group[m].probe.g_leave)[side] for m in live}

            def reach(b: float) -> int:
                return sum(
                    near_tip(group[m].probe.path, g, group[m].probe.lens)
                    and tip_gap(group[m].probe.path, g, b) <= TIP_REACH
                    for m, g in found.items()
                )

            cands = sorted({b for b in own.values() if b is not None})
            if cands:
                tips.append(max(cands, key=lambda b: (reach(b), b == own[tie])))
            else:
                tips.append(float("nan"))
        plan.dish_tips[key] = (tips[0], tips[1])
        gs = [tip_params(plan, key, a.probe) if a.kind != "zero" else None for a in group]
    else:
        gs = [(a.probe.g_enter, a.probe.g_leave) for a in group]
        # the corner most masters keep sharp (the default's on a tie); a
        # master whose cut does not pass it keeps its own (apply_cut)
        own = [a.probe.joints[0] if a.probe.joints else -1 for a in group]
        kept = [j for j in own if j >= 0]
        plan.cut_corners[key] = (
            max(sorted(set(kept)), key=lambda j: (kept.count(j), j == own[default]))
            if kept else -1
        )  # fmt: skip
    for side in (0, 1):
        wheres = {m: locate(contours[m], gs[m][side]) for m in live}
        targets = {m: own_target(contours[m], w, side) for m, w in wheres.items()}
        if all(t is None for t in targets.values()):
            continue
        far = {wheres[m][0] for m, t in targets.items() if t is None}
        if len(far) == 1:
            target = far.pop()
        else:
            target = targets[tie] if targets[tie] is not None else next(
                t for t in targets.values() if t is not None)  # fmt: skip
        plan.knot_snaps[crossing_key(ordinal, piece, side)] = target
    ends = [snapped(plan, ordinal, piece, c, g) if a.kind != "zero"
            else (zero_where(c, a.probe),) * 2
            for a, c, g in zip(group, contours, gs)]  # fmt: skip
    n = len(contours[default].elements)
    spans = [stretch_of(c, *e) for c, e in zip(contours, ends)]
    ref = spans[default][0]
    half = (n - 1) // 2
    enter = [((E - ref + half) % n) - half for E, _ in spans]
    leave = [d + (L - E) for d, (E, L) in zip(enter, spans)]
    a, A, B, b = ref + min(enter), ref + max(enter), ref + min(leave), ref + max(leave)
    shift = (a // n) * n
    plan.stretches[key] = (a - shift, A - shift, B - shift, b - shift)


def _missed_dishes(actions: list[list[Action]]) -> list[int]:
    """The pieces a dish cuts in some masters and leaves untouched in the
    others (not even a failed cut): those take it at zero length."""
    kinds = [{a.piece: a.kind for a in acts} for acts in actions]
    pieces = sorted({i for k in kinds for i in k})
    return [i for i in pieces
            if all(k.get(i) in ("dish", None) for k in kinds)
            and any(k.get(i) == "dish" for k in kinds) and any(i not in k for k in kinds)]  # fmt: skip


def _zero_place(builds: list[Planned], actions: list[list[Action]], piece: int) -> tuple[int, int]:
    """Where the masters a dish misses cut `piece` at zero length: at the end
    of the last element any cutting master's crossing enters (its start if
    it is the next element's and that element is a join or cap, whose
    truncation is refitted), so that the planned stretch spans every master
    and the uncut masters keep each element whole."""
    cutting = [(b, a) for b, acts in zip(builds, actions) for a in acts
               if a.piece == piece and a.kind == "dish"]  # fmt: skip
    spans = []
    for b, a in cutting:
        c = b.contour_of(a)
        spans.append(stretch_of(c, locate(c, a.probe.g_enter), locate(c, a.probe.g_leave)))
    contour = cutting[0][0].contour_of(cutting[0][1])
    n = len(contour.elements)
    ref, half = spans[0][0], (n - 1) // 2
    last = (ref + max(((E - ref + half) % n) - half for E, _ in spans)) % n
    if contour.elements[last].kind in ("join", "cap") and contour.elements[(last + 1) % n].kind not in (
        "join", "cap"
    ):
        return (last + 1) % n, 0
    return last, 1


def _describe(outlines: list) -> str:
    sig = [o.signature() for o in outlines]
    for m, s in enumerate(sig[1:], 1):
        if len(s) != len(sig[0]):
            return f"master {m}: {len(s)} pieces against {len(sig[0])}"
        for pi, (x, y) in enumerate(zip(sig[0], s)):
            if x != y:
                return f"master {m}: piece {pi} ({x[0]}) differs"
    return "directions differ"


def make_plan(
    masters: list[Char], default: int = 0, cfg: EngineConfig = EngineConfig()
) -> GlyphPlan:
    """The plan for one glyph, from its Char in every master (masters[default]
    is the default location). PlanError if the masters cannot be made
    compatible."""
    paint = _check_paint(masters)
    crossing = plan_crossing(masters)
    plan = GlyphPlan(k=plan_k(masters, crossing), crossing=crossing, paint=paint)
    builds = [Planned(ch, cfg, plan) for ch in masters]
    name = masters[default].name
    for index, first in enumerate(masters[default].items):
        items = [ch.items[index] for ch in masters]
        if _negative(first):
            actions = [b.probe(it) for b, it in zip(builds, items)]
            missed = _missed_dishes(actions)
            if missed:
                for i in missed:
                    plan.zero_dishes[(first.ordinal, i)] = _zero_place(builds, actions, i)
                actions = [b.zeros(it, acts) for b, it, acts in zip(builds, items, actions)]
            # a cut that fails leaves its piece as it was, as does no cut
            done = [{a.piece: a for a in acts if a.kind != "fail"} for acts in actions]
            shapes = [{i: ("dish" if a.kind == "zero" else a.kind, getattr(a.probe, "crossed", None))
                       for i, a in d.items()} for d in done]  # fmt: skip
            if any(sh != shapes[default] for sh in shapes):
                raise PlanError(f"{name}: item {first.ordinal} cuts differently: "
                                f"{[sorted(sh.items()) for sh in shapes]}")  # fmt: skip
            for i, a0 in done[default].items():
                if a0.kind in ("dish", "zero") or (a0.kind == "cut" and a0.probe.crossed is not None):
                    group = [d[i] for d in done]
                    contours = [b.contour_of(a) for b, a in zip(builds, group)]
                    _decide_cut(plan, first.ordinal, group, contours, default)
            try:
                for b, it, acts in zip(builds, items, actions):
                    b.apply(it, acts)
            except CutError as e:
                raise PlanError(f"{name}: item {first.ordinal}: {e}") from e
            continue
        news = [b.positive(it) for b, it in zip(builds, items)]
        start = len(builds[default].pieces)
        for j, pieces in enumerate(zip(*news)):
            if pieces[0].op == "draw":  # counter-clockwise by construction
                continue
            for ci in range(len(pieces[0].contours)):
                areas = [p.contours[ci].area() for p in pieces]
                if areas[int(np.argmax(np.abs(areas)))] < 0:
                    plan.turn.add((start + j, ci))
        for b, new in zip(builds, news):
            b.add(new)
    outlines = [b.outline() for b in builds]
    flags = [[c.reversed for p in o.pieces for c in p.contours] for o in outlines]
    if any(o.signature() != outlines[default].signature() for o in outlines) or any(
        f != flags[default] for f in flags
    ):
        raise PlanError(f"{name}: {_describe(outlines)}")
    keyed = [{key: c.elements[t] for key, c, t in element_keys(o)} for o in outlines]
    for key in keyed[default]:
        segs = [els[key].segs for els in keyed]
        if all(zero_length(s) for s in segs):
            plan.drop.add(key)
        elif all(_runs_straight(s, STRAIGHT) for s in segs):
            plan.lines.add(key)
    return plan
