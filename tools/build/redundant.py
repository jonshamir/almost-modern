"""Points redundant in every master, dropped after quantizing.

    drop_redundant(fonts, model)

takes the quantized masters (quadratic ufoLib2 fonts, in the sources'
order) and removes, from every master alike, each point that is exactly
redundant in the font's variation arithmetic: a condition that holds in the
default and in every tuple's deltas (deltas_by_position, the deltas
tools.build.variable.exact_variations writes) holds at every location, so
the outline the font draws anywhere is the one it drew with the point. Step
3 of the point reduction (docs/superpowers/specs/2026-12-30-point-reduction-design.md);
the whole font's figures are in notes/evidence/phase3/point-reduction/steps.md.

A point goes (redundant_points) when, in every row, exactly (integers, and
Fractions for a parameter):

- "implied": an on-curve point at the midpoint of its two off-curve
  neighbours (TrueType implies it);
- "coincident-on": an on-curve point at its on-curve successor;
- "collinear": an on-curve point between two on-curve neighbours, on their
  segment at one parameter t in [0, 1];
- "coincident-end": an off-curve point at its on-curve successor, with an
  on-curve predecessor (a quadratic with its control at its end is a line);
- "coincident-start": an off-curve point at its on-curve predecessor, with
  an on-curve successor.

It stays when it is its contour's first point, when its removal would leave
the contour under 3 points or without an on-curve point, or when a
neighbour goes (one pass: of two neighbours only the first may go, so each
condition is judged against neighbours that stay). drop_glyph checks every
dropped point's condition again in each master's own coordinates (within
CHECK_UNITS) and fixes the UFO types the segments take.

This does not change a shape, so it is not a deviation
(tools.space.deviations). The rules and guards are ported from the spike's
`lossless_drops` and `_on_line` (tools/check/point_reduction.py); the
duplication is deliberate, the spike being frozen evidence made with its own
copy. The port splits the spike's "coincident" into its three cases, judges
coincident-on before collinear (the spike called an on-curve point at its
on-curve successor, between on-curve neighbours, collinear at t = 1), and
adds three guards: never a contour's first point (it carries the overlap
flag, and where the contour starts), never a contour's last on-curve point,
and the master check.

Imported by tools.build.variable only: never by tools.build.quantize,
convert or refit, whose code is the quantize cache's key.
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import ufoLib2

from tools.build.convert import apply_points, glyph_points
from tools.build.quantize import Model

CHECK_UNITS = 1e-9  # font units; a dropped point's condition, in each master's own coordinates


def deltas_by_position(masters: np.ndarray, model: Model) -> np.ndarray:
    """(P, n, 2) int64: one glyph's deltas by position of `model`
    (master_model, the font's arithmetic), from its coordinates by master
    (`masters`, (P, n, 2), in the sources' order): each master less the
    earlier positions' deltas weighed as `model` weighs them, rounded, as
    exact_variations takes them. Row 0 is the default."""
    order, weights = model
    deltas: list[np.ndarray] = []
    for k, i in enumerate(order):
        base = sum((w * deltas[j] for j, w in weights[k].items()), np.zeros_like(masters[i], dtype=float))
        deltas.append(np.round(masters[i] - base))
    return np.array(deltas, dtype=np.int64).reshape(len(order), -1, 2)


def _contour_ranges(ends: list[int]):
    start = 0
    for last in ends:
        yield list(range(start, last + 1))
        start = last + 1


def _line_t(A: np.ndarray, i: int, p: int, q: int) -> Fraction | None:
    """The one parameter t in [0, 1] at which point i lies on the segment
    p-q in every row of A, or None."""
    ab, ap = A[:, q] - A[:, p], A[:, i] - A[:, p]
    d = ab[0]
    if not d.any():
        return None
    ax = 0 if d[0] else 1
    t = Fraction(int(ap[0][ax]), int(d[ax]))
    if not 0 <= t <= 1:
        return None
    if all(Fraction(int(ap[j][c])) == t * int(ab[j][c]) for j in range(len(A)) for c in (0, 1)):
        return t
    return None


def _same(A: np.ndarray, i: int, j: int) -> bool:
    return bool(np.all(A[:, i] == A[:, j]))


def _reason(A: np.ndarray, on: list[bool], i: int, p: int, q: int) -> str | None:
    if on[i]:
        if not on[p] and not on[q]:
            return "implied" if bool(np.all(2 * A[:, i] == A[:, p] + A[:, q])) else None
        if on[q] and _same(A, i, q):
            return "coincident-on"
        if on[p] and on[q] and _line_t(A, i, p, q) is not None:
            return "collinear"
        return None
    if on[p] and on[q]:
        if _same(A, i, q):
            return "coincident-end"
        if _same(A, i, p):
            return "coincident-start"
    return None


def redundant_points(deltas: np.ndarray, on: list[bool], ends: list[int]) -> dict[int, str]:
    """Point index -> why it can go (the module's rules and guards), for one
    glyph's deltas by position (`deltas`, (P, n, 2), deltas_by_position),
    its on-curve flags and its contours' last indices."""
    drop: dict[int, str] = {}
    for idx in _contour_ranges(ends):
        m = len(idx)
        ons = sum(on[i] for i in idx)
        for k in range(1, m):  # never the first point
            i, p, q = idx[k], idx[k - 1], idx[(k + 1) % m]
            if p in drop or q in drop or m - sum(j in drop for j in idx) <= 3:
                continue
            if on[i] and ons - sum(on[j] for j in idx if j in drop) <= 1:
                continue  # the contour's last on-curve point
            why = _reason(deltas, on, i, p, q)
            if why:
                drop[i] = why
    return drop


def _neighbours(ends: list[int]) -> dict[int, tuple[int, int]]:
    out = {}
    for idx in _contour_ranges(ends):
        m = len(idx)
        for k, i in enumerate(idx):
            out[i] = (idx[k - 1], idx[(k + 1) % m])
    return out


def _expected(M: np.ndarray, A: np.ndarray, why: str, i: int, p: int, q: int) -> np.ndarray:
    """Where dropped point i lies in a master's coordinates `M` (n, 2),
    by its condition."""
    if why == "implied":
        return (M[p] + M[q]) / 2
    if why in ("coincident-on", "coincident-end"):
        return M[q]
    if why == "coincident-start":
        return M[p]
    t = _line_t(A, i, p, q)
    if t is None:
        raise RuntimeError(f"point {i}: collinear no longer")
    return M[p] + float(t) * (M[q] - M[p])


def drop_glyph(glyphs: list[ufoLib2.objects.Glyph], model: Model, reasons: dict[str, int] | None = None) -> int:
    """One glyph's redundant points (redundant_points) removed from every
    master (`glyphs`, quantized, in the sources' order; `model`:
    master_model), in place, and the UFO types fixed: after an implied
    point the next on-curve point stays a qcurve, after a collinear one the
    next point stays a line, after a coincident-on one its successor takes
    its type, and after a coincident-end or coincident-start one the
    on-curve point that ends the segment becomes a line. Each dropped
    point's condition is checked again in each master's own coordinates,
    within CHECK_UNITS: RuntimeError if one fails; ValueError if the masters'
    contours differ in shape. Returns the points dropped (once, not per
    master), and counts them by reason into `reasons`, if given."""
    name = glyphs[0].name
    pts = [glyph_points(g) for g in glyphs]
    shape = [[t is not None for _, _, t, _ in c] for c in pts[0]]
    if any([[t is not None for _, _, t, _ in c] for c in gp] != shape for gp in pts[1:]):
        raise ValueError(f"{name}: the masters' contours differ")
    on = [v for c in shape for v in c]
    if not on:
        return 0
    ends = list(np.cumsum([len(c) for c in shape]) - 1)
    masters = np.array([[(x, y) for c in gp for x, y, _, _ in c] for gp in pts], dtype=float)
    A = deltas_by_position(masters, model)
    drop = redundant_points(A, on, ends)
    if not drop:
        return 0
    if reasons is not None:
        for why in drop.values():
            reasons[why] = reasons.get(why, 0) + 1
    near = _neighbours(ends)
    for i, why in sorted(drop.items()):
        p, q = near[i]
        for k, M in enumerate(masters):
            off = float(np.max(np.abs(M[i] - _expected(M, A, why, i, p, q))))
            if off > CHECK_UNITS:
                raise RuntimeError(f"{name}: point {i} ({why}) is {off:g} units off at master {k}")
    types = [t for c in pts[0] for _, _, t, _ in c]
    fix: dict[int, str | None] = {}  # a dropped point's successor -> its new type
    for i, why in drop.items():
        if why == "coincident-on":
            fix[near[i][1]] = types[i]
        elif why in ("coincident-end", "coincident-start"):
            fix[near[i][1]] = "line"
    for g, gp in zip(glyphs, pts):
        out, n = [], 0
        for c in gp:
            kept = []
            for x, y, t, s in c:
                if n not in drop:
                    kept.append((x, y, fix.get(n, t), s))
                n += 1
            out.append(kept)
        apply_points(g, out)
    return len(drop)


def drop_redundant(fonts, model: Model, by_glyph: dict[str, dict[str, int]] | None = None) -> int:
    """drop_glyph on every glyph with contours (in fonts[0]) of the
    quantized masters `fonts` (the sources' order), in place. Returns the
    points dropped in all; `by_glyph`, if given, gets each glyph that lost
    any with its counts by reason."""
    total = 0
    for g in fonts[0]:
        if not g.contours:
            continue
        reasons: dict[str, int] = {}
        total += drop_glyph([f[g.name] for f in fonts], model, reasons)
        if reasons and by_glyph is not None:
            by_glyph[g.name] = reasons
    return total
