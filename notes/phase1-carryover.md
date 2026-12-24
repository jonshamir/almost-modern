# Phase 1 carry-overs for Phase 2

Facts Phase 1 measured that Phase 2 work depends on. Engine at k = 3, m = 1
(`notes/phase1-sweep.md`), UPM 2000. Measured 2026-12-24 on branch
`phase-1`.

## 1. Reference gaps outside the Phase 1 scope

Every character of cmr10, cmb10, cmr5 and cmr17 builds. Outside the 91-name
scope (148 characters over the four fonts), the only failures are seven cmr5
characters, all loose only, each with loose equal to ref_loose (the logged
MetaPost paint is as far from the METAFONT GF as the outline is). They are the
same kind of gap as the 23 scope entries in `LOOSE_EXCEPTIONS`
(`notes/phase1-floor-ceiling.md`): pixel constants and floor/ceiling on
MetaPost's grid.

| code | character | loose = ref_loose | tight |
|---|---|---|---|
| 2 | Θ (Uppercase Greek Theta) | 8.06 | 0.00 |
| 17 | dotless j | 9.00 | 0.50 |
| 25 | ß | 8.00 | 0.50 |
| 26 | æ | 6.32 | 0.50 |
| 27 | œ | 6.32 | 0.50 |
| 95 | dot accent | 8.00 | 0.50 |
| 127 | umlaut | 8.00 | 0.50 |

## 1a. Advance widths

Each glyph's advance is its TFM width (charwd · 2000 / design size,
Ruling 28), and `python -m tools.check.phase1` fails if an advance does not
round to METAFONT's TFM width (`notes/phase1-data.md`, "Metrics"). It is not
the drawn `w`: `change_width` (cmbase.mf:502) makes `w` one MetaPost pixel
short in i, l and dotless i (4.02 units cmr10, 8.03 cmr5, 2.32 cmr17; cmb10
is not narrowed). Their outlines are still drawn in that `w`, half a
MetaPost pixel off centre; the Ruling 26 pass removes it
(`notes/phase1-floor-ceiling.md` §1).

## 2. Piece direction differs between cmr and cmss/cmtt

Matching cmr10 against each font piece by piece (same ordinal, same piece
signature), a piece's `Contour.reversed` flags differ in:

- cmss10: The letter S piece 1, The letter s piece 1, Dollar sign piece 1
  (3 of 127 matched pieces);
- cmtt10: The letter L piece 5, The letter T piece 6 (2 of 205);
- cmbx10: none (0 of 453).

Against cmb10, cmr5 and cmr17 there are none: the Phase 1 check finds no
direction flip in the scope (`notes/phase1-data.md`, "Flips against cmr10").
Most cmss10 and cmtt10 glyphs also differ in structure (74 and 52 of the
scope), so masters drawn from those fonts need both a structure match and a
per-piece direction choice.

## 3. Crossing strokes

Three scope filldraws cross themselves in all four fonts, with the same
segment sets (`notes/phase1-data.md`, "Crossing strokes"): Q filldraw 1,
segments [2, 6]; 6 and 9 filldraw 0, segments [2, 8, 9, 10].

The intersecting pairs are not the same everywhere. They are (2, 8) and
(2, 10) in cmr10 and cmr5 (6 and 9) and in cmr17's 9, but (2, 9) and (2, 10)
in cmb10 (6 and 9) and in cmr17's 6: the crossing lands at the knot where
segments 8, 9 and 10 meet, and segment 9 is zero-length in three fonts and
6.43 units in cmr17. The NEAR = 1 unit rule (`tools/geom/stroke.py`) adds every segment
within 1 unit of a crossing, which makes the sets agree.

The margin is thin for Q: the nearest segment left out of Q's set is 2.21
units from the crossing in cmr10, 1.77 in cmb10, 4.40 in cmr5 and 155 in
cmr17, so a master between them can move a segment across the 1-unit line
(margin 0.77 units in cmb10). For 6 and 9 the margin is over 100 units.
Taking the union of the crossing segments over all masters keeps the piece
structure the same across the designspace.

## 4. Cross-master risks for Phase 2

Ways the structure or the point correspondence can still change between
masters. None shows between cmr10, cmb10, cmr5 and cmr17 (no flips,
`notes/phase1-data.md`), but each can between masters Phase 2 adds.

**Null-pen crossing strokes.** A filldraw whose path crosses itself gets one
extra draw piece per crossing segment (§3), but only when its pen is real:
`engine._pieces` gates them on `r > 0`, because at r = 0 they would add
contours of zero area to the font. A master pair that differs only in null
against real pen on a self-crossing filldraw (a soft flip, as in cmu10 or
the sans) therefore gets different piece counts: one piece against 1 + the
crossing segments. `signature_flips` flags it as a structure flip; the fix
is to add the strokes in every master, null or not, and accept their zero
area (`tests/test_engine.py::test_null_pen_crossing_filldraw_gets_no_crossing_strokes`).
