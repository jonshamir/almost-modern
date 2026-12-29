"""Outline assembly: from a logged character to pieces in font units.

One piece per logged positive paint item, in paint order, its origin at the
reference point. The advance is the character's TFM width (Ruling 28). Positive pieces are counter-clockwise, so that overlapping
pieces add under non-zero winding. Turning a contour round leaves its first
element first, so signature() does not depend on the direction of the source
path.

Each negative item is then applied, in paint order, to every earlier piece it
overlaps: as a hole in a piece that contains it, else as a cut. An unfill
inside one piece that overlaps others is left unresolved ("unfill-multi"): it
subtracts one, so ink would remain where pieces overlap. (A ∪ B) − N =
(A − N) ∪ (B − N) for pieces painted before N; pieces painted after it are left
alone. A negative is taken as contained in a piece only if it crosses none of
the piece's contours, since overlap()'s grid can miss a sliver past an edge.

A dish serif's lens (dish.as_dish) cuts each earlier piece it overlaps along
its curve (dish.dish_cut, n_dish cubics). Where that fails, the lens is applied
as an ordinary cut and (neg, piece, "dish→cut") is listed in
Outline.unresolved. Cuts that fail are listed there too, with their reason, and
leave their piece uncut.

A filldraw whose path crosses itself has lobes that run against the path's
overall direction, where its outward offset falls inside the ink (Q's tail).
Right after its piece comes one draw piece per segment in a crossing: the pen
stroke of that segment alone, which lies inside the filldraw's ink and covers
what the offset misses. Its ordinal is the filldraw's plus (segment index + 1)
/ CROSSING_SLOTS: between the filldraw's and the next logged item's, so
negatives painted later apply to it too, and never a logged ordinal.
Outline.crossing_strokes lists them as (filldraw ordinal, segment indices).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from tools.check.raster import NEG_OPS, SUBTRACT_OPS, UPM, units_per_px
from tools.geom.bezier import knots_to_segs
from tools.geom.dish import (
    TIP_REACH,
    DishProbe,
    Lens,
    apply_dish,
    as_dish,
    dish_cut,
    near_tip,
    probe_dish,
    tip_gap,
    zero_dish,
)
from tools.geom.negative import (
    CutError,
    Stretch,
    add_hole,
    apply_cut,
    crossings,
    cut_piece,
    knot_target,
    locate,
    overlap,
    probe_cut,
    snap_to,
)
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.geom.stroke import crossing_segments, draw_piece, fill_piece, filldraw_piece
from tools.mfrun.spy import Char, Item

if TYPE_CHECKING:
    from tools.geom.plan import GlyphPlan

FILL_OPS = {"fill", "penstroke", "drawdot", "also"}
CROSSING_SLOTS = 1000  # more than any path's segment count


@dataclass
class EngineConfig:
    # k and m: the fewest points meeting the tight tolerance in every glyph
    # of the Phase 1 scope at cmr10, cmb10, cmr5 and cmr17 (Task 11 sweep,
    # notes/phase1-data.md); k = 2 leaves cmb10's 6 and 9 at 2.5 units
    k: int = 3  # offset cubics per source segment
    m: int = 1  # arc cubics per join or cap
    n_cut: int = 2
    n_dish: int = 4


def _pieces(
    item: Item, scale: float, cfg: EngineConfig
) -> tuple[list[Piece], list[int]]:
    """The pieces of a positive item, contours in the source's direction, and
    the segments given crossing strokes (filldraw only)."""
    segs = knots_to_segs(item.knots, item.cyclic, scale)
    shape, major, _, _ = item.pen_shape()
    if shape == "polygon":
        raise NotImplementedError("polygonal pen")
    r = major / 2 * scale  # 0 for a null pen
    if item.op in FILL_OPS:
        return [fill_piece(segs, item.ordinal, item.op)], []
    if item.op == "filldraw":
        pieces = [filldraw_piece(segs, r, cfg.k, cfg.m, item.ordinal, item.op)]
        crossing = crossing_segments(segs) if r > 0 else []
        if len(segs) >= CROSSING_SLOTS:
            raise NotImplementedError("a path with CROSSING_SLOTS segments or more")
        for i in crossing:
            ordinal = item.ordinal + (i + 1) / CROSSING_SLOTS
            pieces.append(draw_piece(segs[i : i + 1], r, cfg.k, cfg.m, ordinal, "draw"))
        return pieces, crossing
    if item.op == "draw":
        piece = draw_piece(
            segs, r, cfg.k, cfg.m, item.ordinal, item.op, cyclic=item.cyclic
        )
        return [piece], []
    raise NotImplementedError(f"paint op {item.op!r}")


def _dish_cut(piece: Piece, lens: Lens, n: int) -> list[Contour]:
    if len(piece.contours) != 1:
        raise CutError("a dish over a piece with holes")
    return [dish_cut(piece.contours[0], lens, n)]


def _apply_negative(
    item: Item,
    pieces: list[Piece],
    scale: float,
    cfg: EngineConfig,
    unresolved: list[tuple[int, int, str]],
) -> None:
    if item.kind != "fill" or not item.cyclic or item.pen_shape()[0] != "null":
        raise NotImplementedError(f"negative stroke: {item.op!r}")
    segs = knots_to_segs(item.knots, True, scale)
    lens = as_dish(segs)
    # ordinals are the paint order (Ruling 5); an item not from the log
    # (ordinal -1) falls back to log order: every piece built so far came first
    earlier = [p for p in pieces if item.ordinal < 0 or p.ordinal < item.ordinal]
    touched = []
    for p in earlier:
        overlaps, contained = overlap(p, segs)
        if contained and any(crossings(c, segs) for c in p.contours):
            contained = False  # the grid missed a sliver past the piece's edge
        if overlaps:
            touched.append((p, contained))
    holes = [p for p, contained in touched if contained]
    if holes and len(touched) > 1 and item.op in SUBTRACT_OPS:
        # unfill subtracts one: where pieces overlap, ink would remain
        unresolved += [(item.ordinal, p.ordinal, "unfill-multi") for p in holes]
        return
    for p, contained in touched:
        if contained:  # erase clears all ink under it: a hole here, cuts elsewhere
            add_hole(p, segs)
            continue
        if lens is not None:
            try:
                p.contours = _dish_cut(p, lens, cfg.n_dish)
                continue
            except CutError:
                unresolved.append((item.ordinal, p.ordinal, "dish→cut"))
        try:
            p.contours = cut_piece(p, segs, cfg.n_cut)
        except CutError as e:
            unresolved.append((item.ordinal, p.ordinal, str(e)))


def build_outline(
    ch: Char, cfg: EngineConfig = EngineConfig(), plan: GlyphPlan | None = None
) -> Outline:
    """The character's outline. With a structure plan (tools/geom/plan.py)
    its decisions are the plan's, made once across masters; without one,
    each is made from this character alone (Phase 1)."""
    if plan is not None:
        if plan.paint and paint_shape(ch) != plan.paint:
            raise PlanError(f"{ch.name}: its paint items are not the plan's")
        build = Planned(ch, cfg, plan)
        for item in ch.items:
            if _negative(item):
                build.apply(item, build.probe(item))
            else:
                build.add(build.positive(item))
        return finish(build.outline(), plan)
    scale = units_per_px(ch)
    pieces: list[Piece] = []
    unresolved: list[tuple[int, int, str]] = []
    crossing_strokes: list[tuple[int, list[int]]] = []
    for item in ch.items:
        if item.sign < 0 or item.op in NEG_OPS:
            _apply_negative(item, pieces, scale, cfg, unresolved)
            continue
        new, crossing = _pieces(item, scale, cfg)
        if crossing:
            crossing_strokes.append((item.ordinal, crossing))
        for piece in new:
            # draw_piece's contour is counter-clockwise by construction (its
            # area is 2rL + pi r^2); at r = 0 the sign of its area is only noise
            if piece.op != "draw":
                piece.contours = [
                    c.turned() if c.area() < 0 else c for c in piece.contours
                ]
            pieces.append(piece)
    # the advance is the TFM width (charwd), not the drawn w: change_width
    # (cmbase.mf:502) narrows w by a MetaPost pixel in i, l and dotless i
    advance = ch.wd / ch.design_size * UPM
    return Outline(ch.code, ch.name, advance, pieces, unresolved, crossing_strokes)


# --- with a structure plan (tools/geom/plan.py) -----------------------------


def _negative(item: Item) -> bool:
    return item.sign < 0 or item.op in NEG_OPS


SNAP_WINDOW = 0.01  # units; a cut crossing this near a knot in any master is at it


class PlanError(ValueError):
    """Masters the plan cannot make compatible (their paint differs, or a
    cut does a different thing in one), or a character built with a plan
    made for other paint (the a's other side, say)."""


def paint_shape(ch: Char) -> tuple:
    """What every master of a plan must share: each paint item's kind, sign,
    cyclic flag, knot count, op and ordinal."""
    return tuple((i.kind, i.sign, i.cyclic, len(i.knots), i.op, i.ordinal) for i in ch.items)


@dataclass
class Action:
    """What a negative does to one earlier piece: a hole, a cut along a dish
    or a cutter (with its probe), or a failure (its reason)."""

    kind: str  # "hole" | "dish" | "cut" | "zero" | "fail"
    piece: int  # piece index
    # DishProbe | CutProbe | the failure's reason | for "zero" (a dish that
    # misses the piece here, cut at zero length: GlyphPlan.zero_dishes),
    # (element, 1 at its end or 0 at its start)
    probe: Any = None


@dataclass
class Resolved:
    """A cut's crossings and shape as the plan settles them."""

    g: tuple[float, float]  # contour parameters, entering and leaving
    ends: tuple[tuple[int, float], tuple[int, float]]  # (element, u) of each
    stretch: Stretch | None
    joints: list[int] = field(default_factory=list)


def crossing_key(ordinal: float, piece: int, side: int) -> tuple[float, int]:
    """knot_snaps' key: the cutter, and 2 * piece index + side (0 entering,
    1 leaving)."""
    return (ordinal, 2 * piece + side)


def tip_params(plan: GlyphPlan, key: tuple[float, int], probe: DishProbe) -> tuple[float, float]:
    """A dish probe's crossings, each on its planned element boundary if
    that lies within TIP_REACH of it near a tip; else as found."""
    planned = plan.dish_tips.get(key)
    out = []
    for side, g in enumerate((probe.g_enter, probe.g_leave)):
        own = (probe.tip_enter, probe.tip_leave)[side]
        if planned is None:
            out.append(own if own is not None else g)
            continue
        b = planned[side]
        if np.isnan(b) or not near_tip(probe.path, g, probe.lens):
            out.append(g)
        elif tip_gap(probe.path, g, b) <= TIP_REACH:
            out.append(float(b))
        else:
            out.append(g)
    return out[0], out[1]


def snapped(
    plan: GlyphPlan, ordinal: float, piece: int, contour: Contour, g: tuple[float, float]
) -> tuple[tuple[int, float], tuple[int, float]]:
    """The crossings as (element, u), moved onto their planned elements
    (knot_snaps) where those are within SNAP_WINDOW."""
    ends = []
    for side in (0, 1):
        where = locate(contour, g[side])
        target = plan.knot_snaps.get(crossing_key(ordinal, piece, side))
        if target is not None:
            where = snap_to(contour, where, target, SNAP_WINDOW) or where
        ends.append(where)
    return ends[0], ends[1]


def zero_where(contour: Contour, place: tuple[int, int]) -> tuple[int, float]:
    """(element, u) of a zero-length dish cut's place: (element, 1) its end,
    (element, 0) its start."""
    e, end = place
    return e, float(len(contour.elements[e].segs)) if end else 0.0


def own_target(contour: Contour, where: tuple[int, float], side: int) -> int | None:
    return knot_target(contour, where, side == 0, SNAP_WINDOW)


def resolve(plan: GlyphPlan, ordinal: float, action: Action, contour: Contour) -> Resolved:
    key = (ordinal, action.piece)
    probe = action.probe
    if action.kind == "dish":
        g = tip_params(plan, key, probe)
        joints: list[int] = []
    else:
        g = (probe.g_enter, probe.g_leave)
        corner = plan.cut_corners.get(key)
        joints = probe.joints[:1] if corner is None else ([] if corner < 0 else [corner])
    ends = snapped(plan, ordinal, action.piece, contour, g)
    return Resolved(g, ends, plan.stretches.get(key), joints)


class Planned:
    """One master's outline, built item by item with a structure plan.

    make_plan() steps several of these together, deciding as it goes;
    build_outline() steps one with a finished plan.
    """

    def __init__(self, ch: Char, cfg: EngineConfig, plan: GlyphPlan):
        self.ch, self.cfg, self.plan = ch, cfg, plan
        self.scale = units_per_px(ch)
        self.pieces: list[Piece] = []
        self.unresolved: list[tuple[int, int, str]] = []
        self.crossing_strokes: list[tuple[int, list[int]]] = []

    def positive(self, item: Item) -> list[Piece]:
        """The item's pieces, contours in the source's direction, with the
        planned cubic counts and crossing strokes (whatever the pen)."""
        segs = knots_to_segs(item.knots, item.cyclic, self.scale)
        shape, major, _, _ = item.pen_shape()
        if shape == "polygon":
            raise NotImplementedError("polygonal pen")
        r = major / 2 * self.scale
        cfg, plan = self.cfg, self.plan
        ks = [plan.k.get((item.ordinal, i), cfg.k) for i in range(len(segs))]
        if item.op in FILL_OPS:
            return [fill_piece(segs, item.ordinal, item.op)]
        if item.op == "filldraw":
            pieces = [filldraw_piece(segs, r, ks, cfg.m, item.ordinal, item.op)]
            crossing = plan.crossing.get(item.ordinal, [])
            if len(segs) >= CROSSING_SLOTS:
                raise NotImplementedError("a path with CROSSING_SLOTS segments or more")
            for i in crossing:
                ordinal = item.ordinal + (i + 1) / CROSSING_SLOTS
                pieces.append(draw_piece(segs[i : i + 1], r, ks[i : i + 1], cfg.m, ordinal, "draw"))
            if crossing:
                self.crossing_strokes.append((item.ordinal, list(crossing)))
            return pieces
        if item.op == "draw":
            return [draw_piece(segs, r, ks, cfg.m, item.ordinal, item.op, cyclic=item.cyclic)]
        raise NotImplementedError(f"paint op {item.op!r}")

    def add(self, new: list[Piece]) -> None:
        """Add the item's pieces, each contour turned round if the plan says."""
        for piece in new:
            index = len(self.pieces)
            if piece.op != "draw":
                piece.contours = [
                    c.turned() if (index, ci) in self.plan.turn else c
                    for ci, c in enumerate(piece.contours)
                ]
            self.pieces.append(piece)

    def probe(self, item: Item) -> list[Action]:
        """What the negative does to each earlier piece, found but not done
        (as _apply_negative decides it)."""
        if item.kind != "fill" or not item.cyclic or item.pen_shape()[0] != "null":
            raise NotImplementedError(f"negative stroke: {item.op!r}")
        segs = knots_to_segs(item.knots, True, self.scale)
        lens = as_dish(segs)
        touched = []
        for i, p in enumerate(self.pieces):
            if not (item.ordinal < 0 or p.ordinal < item.ordinal):
                continue
            overlaps, contained = overlap(p, segs)
            if contained and any(crossings(c, segs) for c in p.contours):
                contained = False
            if overlaps:
                touched.append((i, contained))
        holes = [i for i, contained in touched if contained]
        if holes and len(touched) > 1 and item.op in SUBTRACT_OPS:
            return [Action("fail", i, "unfill-multi") for i in holes]
        actions = []
        for i, contained in touched:
            p = self.pieces[i]
            if contained:
                actions.append(Action("hole", i))
                continue
            if lens is not None:
                try:
                    if len(p.contours) != 1:
                        raise CutError("a dish over a piece with holes")
                    actions.append(Action("dish", i, probe_dish(p.contours[0], lens)))
                    continue
                except CutError:
                    self.unresolved.append((item.ordinal, p.ordinal, "dish→cut"))
            try:
                actions.append(Action("cut", i, probe_cut(p, segs, self.cfg.n_cut)))
            except CutError as e:
                actions.append(Action("fail", i, str(e)))
        return self.zeros(item, actions)

    def zeros(self, item: Item, actions: list[Action]) -> list[Action]:
        """`actions` and the zero-length dish cuts the plan gives this item on
        pieces it does not touch here (GlyphPlan.zero_dishes)."""
        touched = {a.piece for a in actions}
        out = list(actions)
        for (ordinal, piece), place in self.plan.zero_dishes.items():
            if ordinal != item.ordinal or piece in touched:
                continue
            if len(self.pieces[piece].contours) != 1:
                out.append(Action("fail", piece, "a zero-length dish over a piece with holes"))
            else:
                out.append(Action("zero", piece, place))
        return out

    def contour_of(self, action: Action) -> Contour:
        p = self.pieces[action.piece]
        if action.kind in ("dish", "zero"):
            return p.contours[0]
        return p.contours[action.probe.crossed]

    def apply(self, item: Item, actions: list[Action]) -> None:
        segs = knots_to_segs(item.knots, True, self.scale)
        for action in actions:
            p = self.pieces[action.piece]
            if action.kind == "fail":
                self.unresolved.append((item.ordinal, p.ordinal, action.probe))
            elif action.kind == "hole":
                add_hole(p, segs)
            elif action.kind == "zero":
                contour = p.contours[0]
                stretch = self.plan.stretches.get((item.ordinal, action.piece))
                p.contours = [zero_dish(contour, zero_where(contour, action.probe),
                                        self.cfg.n_dish, stretch)]  # fmt: skip
            elif action.kind == "cut" and action.probe.crossed is None:
                p.contours = apply_cut(p, action.probe, segs, self.cfg.n_cut, (0, 0.0), (0, 0.0), None, [])
            else:
                contour = self.contour_of(action)
                r = resolve(self.plan, item.ordinal, action, contour)
                if action.kind == "dish":
                    p.contours = [apply_dish(contour, action.probe, *r.g, *r.ends,
                                             self.cfg.n_dish, r.stretch)]  # fmt: skip
                else:
                    p.contours = apply_cut(p, action.probe, segs, self.cfg.n_cut,
                                           *r.ends, r.stretch, r.joints)  # fmt: skip

    def outline(self) -> Outline:
        ch = self.ch
        advance = ch.wd / ch.design_size * UPM
        return Outline(ch.code, ch.name, advance, self.pieces, self.unresolved,
                       self.crossing_strokes)  # fmt: skip


def element_keys(outline: Outline):
    """(ElementKey, contour, index as travelled) of every element: piece
    index, contour index, element index in the source's order."""
    for pi, p in enumerate(outline.pieces):
        for ci, c in enumerate(p.contours):
            n = len(c.elements)
            for j in range(n):
                travelled = (n - j) % n if c.reversed else j
                yield (pi, ci, j), c, travelled


def finish(outline: Outline, plan: GlyphPlan) -> Outline:
    """The plan's lines and drops: an element straight in every master
    becomes one straight cubic (line=True); one of no length in every master
    goes, its neighbours joined. A contour keeps at least one element."""
    for (pi, ci, j), c, t in list(element_keys(outline)):
        if (pi, ci, j) in plan.lines and (pi, ci, j) not in plan.drop:
            e = c.elements[t]
            a, b = e.segs[0, 0], e.segs[-1, 3]
            line = np.array([a, a + (b - a) / 3, a + 2 * (b - a) / 3, b])[None]
            c.elements[t] = Element(e.kind, e.src, line, line=True)
    for pi, p in enumerate(outline.pieces):
        for ci, c in enumerate(p.contours):
            n = len(c.elements)
            gone = {((n - j) % n if c.reversed else j) for j in range(n) if (pi, ci, j) in plan.drop}
            if len(gone) >= n:
                continue
            kept = [e for t, e in enumerate(c.elements) if t not in gone]
            for e, f in zip(kept, kept[1:] + kept[:1]):  # close each gap a drop leaves
                if not np.array_equal(e.segs[-1, 3], f.segs[0, 0]):
                    f.segs = f.segs.copy()
                    d = e.segs[-1, 3] - f.segs[0, 0]
                    f.segs[0, :2] += d
            c.elements = kept
    return outline
