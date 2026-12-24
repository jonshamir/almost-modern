# Phase 1: outline engine — design

Status: draft for approval, 2026-12-24. Parent plan: `PLAN.md` (sections 2,
5, 7 Phase 1, 8). Findings it builds on: `notes/phase0-spike.md` and the
generated data next to it.

## Intent

Turn one run of a Computer Modern program under MetaPost into font outlines
that (a) reproduce the shapes METAFONT draws, and (b) have a structure that
depends only on the program, never on the parameter values, so that any two
masters of the same glyph are point-compatible. Phase 2 builds the
designspace on that guarantee. If Phase 1 gets (b) wrong, interpolation fails
in Phase 2. If it gets (a) wrong, the "faithful default" decision fails.

## Goals

1. An instrumented base that logs every paint operation *when it is
   painted*, with a stable identity per piece.
2. A Python engine: log → pieces → contours, with pen strokes expanded to
   fixed segment counts and negative paint resolved per piece.
3. Two checks per glyph: a tight one against rasterised MetaPost geometry, a
   loose one against METAFONT. A rule that no reference feature may vanish.
4. A structure signature per glyph, compared across masters.
5. Scope at the end of Phase 1: a–z, A–Z, digits and punctuation at cmr10,
   cmb10, cmr5 and cmr17, one UFO per font. *Builder-check call:*
   "punctuation" means every glyph from `punct.mf`, `romanp.mf` and
   `comlig.mf` (this covers the open-path draws `# + = % /`), plus Δ, the
   only hole case in the roman fonts. Each UFO holds every glyph the font
   ships; only the scope set has to pass.

## Non-goals

- Designspace, master placement, variable fonts, quadratic conversion
  (Phase 2).
- The second construction of `a` and `7` (Phase 2's forced-branch
  overlays). Phase 1 only has to report the flip it already knows about.
- Kerning, ligature features, new glyphs, accents (Phase 3).
- Italic, sans and mono as deliverables. The engine must not preclude them,
  though: null pens (their soft flips) are in scope.

## Anti-goals (failures even if the numbers pass)

- Merging or overlap-removing pieces. That gives structure that depends on
  parameters, which is the thing this phase exists to avoid.
- A generic boolean library on the dish serifs.
- Any edit to `sources/knuth/`. Overlays go in `sources/overlay/`.
- A glyph that passes the distance checks but has lost its dish, a notch or
  a counter.
- A check that can only fail when the logger is right. The tight reference
  is built from the same log, so a logger bug passes it unseen. The loose
  METAFONT check and step 1 below are what catch that.

## Constraints (fixed by earlier decisions)

- MetaPost from TeX Live, `-mem=mfplain`, default `scaled` numbers,
  `MPINPUTS` and `MFINPUTS` both `sources/overlay:sources/knuth:`.
- `mfplain` already removes grid rounding (`round`, `hround`, `vround`,
  `good.*` are identities, `pt` is fixed), so the logged shapes are ideal.
- UPM 2000. Cubic outlines (the joint cubic-to-quadratic step is Phase 2's).
- Python, numpy, fontTools; pytest, with the `tex` marker for tests that need
  TeX Live; CI on ubuntu-24.04 with Python 3.12.
- Every painting pen in scope is a circle (Phase 0: 15,722 uses, no
  ellipse, no rotation). Null pens occur.

## Approaches considered (negative paint, the deciding question)

The rest of the engine follows from PLAN.md section 5. The open choice was
the dish serifs: 92 of the 119 negative items in every roman font, each
erasing a three-knot lens across a stem and its two serifs.

1. **Boolean on the union.** Merge stem and serifs, subtract the lens.
   Exact, but it merges pieces, so the result's structure depends on how
   they overlap. Boolean libraries also struggle where the lens meets the
   base at zero depth, at the serif tips.
2. **Per-piece trims (chosen).** (A ∪ B ∪ C) − L = (A − L) ∪ (B − L) ∪
   (C − L), so each multi-piece erase becomes a few single-piece trims and
   the pieces stay separate. This holds for pieces painted before the erase;
   the paint order in the log says which those are. Each trim replaces the
   affected stretch of the piece's base edge with the matching part of the
   dish curve, with a fixed point count.
3. **Drop the dish.** Rejected. Every master on the optical-size axis needs
   the same structure, and below 10 pt the dish is 3.1–3.9 units deep,
   beyond the 3-unit tolerance. So the dish is present everywhere.

Chosen by the maintainer on 2026-12-24 (the "six adjustments"), with 2.

## Design

### 1. First: explain Phase 0's open differences

Before the new logger is built on, settle whether these are rounding or
logger bugs:

| Glyph | Phase 0 (px away from edges / ink, ~500 px/em) |
|---|---|
| cmcsc10 `J` | 226 / 12,220 (1.8%) |
| cmti10 slivers along slanted curves (`Θ` worst) | 132 / 34,568 |
| cmsl10 `h` (feeds the roman slant axis) | 56 / 23,716 |

Method: rerun `tools/mfrun/raster_check.py` at two METAFONT resolutions
(the Phase 0 scale and 2000 px/em; cmr5's limit doesn't bind at 10 pt).
Rounding differences stay about one pixel wide, so their share of the ink
falls roughly in proportion to resolution. A logger error keeps its share.
Each case ends as "rounding, explained" in the notes or as a bug fixed in
the logger, with a regression test. *Builder-check call:* a third outcome,
where the program itself behaves differently at METAFONT's resolution (a
`floor`/`ceiling` or an `if` that goes the other way), counts as explained.
The ideal MetaPost shape is the faithful one (PLAN.md: `GRAD 0` is
METAFONT's ideal shape). It is recorded and passed to the `floor`/`ceiling`
audit, and it does not block step 2. Only a logger bug blocks. (cmcsc10's one `addto … also` is in
"Two letters S", not `J`, so it is not the explanation.)

### 2. Instrumented base (`sources/overlay/`)

Redefine the plain paint macros after `mfplain` and `cmbase` load (the way
the Phase 0 logger rebinds `shipit` and `cmchar`): `fill`, `unfill`,
`draw`, `undraw`, `filldraw`, `unfilldraw`, `erase`, `penstroke`, `cullit`,
`cull`, and `addto … also` where it occurs. Each paint writes one record:

- glyph (code and `cmchar` name), **ordinal** within the glyph (0, 1, 2…,
  in paint order), **operation** (`erase` and `unfill` kept apart: under
  METAFONT `erase` culls before and after, `unfill` does not);
- the path *after* `currenttransform` (the slant), its pen (or null), its
  sign;
- the source line (from MetaPost's input position, if it is cheap to get).
  This is for debugging only.

The ordinal is the piece's identity for the engine, the signature and every
error message. Metrics (`CHAR` records, TFM) stay as in Phase 0. Phase 0's
geometry test against METAFONT (`tests/test_mfrun.py`) must keep passing on
the new log.

### 3. Engine (`tools/geom/`)

Per glyph, in paint order:

- **Fill, no pen** → its path as a contour.
- **Filldraw, closed path, circular pen** → the outward offset by the pen
  radius, with round joins at knots.
- **Draw, open path** → the two-sided offset with round caps.
- **Null pen** → the same construction with radius 0, so its structure
  matches a master where the pen is real (the soft flips: 67 glyphs in
  cmu10, 75 in the sans). This yields zero-length segments by design; they
  are counted (see FontBakery, below).
- **Fixed counts.** Every source segment becomes k offset segments and every
  join or cap a fixed m-segment arc, whatever the geometry. Offsets of cubics
  are not cubics; fit to those counts.
- **Concave corners.** At a concave corner, or a concave stretch tighter than
  the pen, the outward offset loops back on itself. Under non-zero winding
  the reversed loop can punch a hole. It hasn't been seen in CM yet. A test
  feeds the engine such a corner and asserts no hole. If CM has the case, the
  remedy must keep structure fixed. A candidate is an extra disc of pen
  radius at each concave knot: it overlaps the loop and restores the
  winding.

**Negative paint**, by the Phase 0 classes, each applied to the pieces
painted before it:

- **Hole** (wholly inside one piece: Δ; cmvtt10's fl/ffl later) → a
  reversed contour.
- **Trim** (an edge cut on one piece: the 26 "erase excess" fills) → the
  piece's contour with the cut stretch replaced. The result structure must be
  the same at all four fonts; check per glyph.
- **Dish** (cmbase `dish_serif`: lens `(x@1,dish_out)..(x$,dish_in){right}
  ..(x@@1,dish_out)--cycle`, chord on the serif base `dish_out = bot y$`)
  → for each earlier piece that the lens overlaps, replace the stretch of its
  base edge inside the lens's x-range with the matching part of the dish
  curve, sampled at a fixed number of points and fitted to a fixed segment
  count. The count must not depend on whether a piece's stretch contains the
  lens's middle knot: the stem's always does, a serif's may or may not.
  Phase 1 first checks, for all 92 per font, that every overlapped piece
  really has a base edge on the chord across the stretch. Any piece where
  that fails is treated as a general trim and listed.

Pieces stay separate contours, overlaps allowed. *Builder-check call:* the
UFO stores PostScript direction (outer contours counter-clockwise, holes
clockwise). ufo2ft's default reversal produces TrueType direction in the
compiled font.

### 4. Checks (`tools/check/`)

- **Tight:** the engine's outlines against rasterised MetaPost geometry, the
  log painted with METAFONT's semantics (`erase` culls, `unfill` subtracts).
  Distance is the outline (Hausdorff) distance, measured from the rasters by
  a distance transform at a resolution well under the tolerance. Proposed
  tolerance: 1 unit per 1000 em. *Builder-check call:* it is a target, not
  yet a ceiling. Phase 1 measures error against point count (k, m) at cmr5
  and cmr10 and reports the curve, as Phase 0 did for UPM; the maintainer
  then fixes the tolerance and the counts together.
- **Loose:** the same distance against the METAFONT reference
  (`reference/`, 2000 px/em), 3 units per 1000 em. Grid rounding makes the
  edges differ legitimately, so this check is the independent cross-check,
  not the precision check.
- **No vanishing features**, against both references. (a) The number of
  counters and of separate components per glyph is equal. (b) For each
  negative item (by ordinal), the area it removes in the reference is still
  absent in the engine output, within the tight tolerance. That is what
  catches a missing dish.
- **Structure signature** per glyph: the ordered list of (ordinal, contour
  count, segments per contour). Compared across cmr10, cmb10, cmr5 and
  cmr17, with glyphs matched by `cmchar` name, not slot (cmr5 has no
  f-ligatures). The only allowed difference is `a` in cmb10.
- **Metrics:** advance widths from TFM, exact after rounding to 2000.

### 5. Output

One UFO per font (ufoLib2): glyphs by Unicode where cmr's code page has one,
otherwise by a stable name. Contours carry the piece ordinal in their
identifiers, so Phase 2 can match pieces by identity rather than by
position. A per-font report lists each glyph's distances, signature and any
trims treated as general.

### 6. Also in this phase

- **`floor`/`ceiling` audit.** There are 15 calls in the programs in scope
  (cmbase 8, romanl 2, romanu 1, romspl 1, punct 3). Under mfplain they act
  on a 1/49.8 pt grid. For each, record whether it can change a shape or a
  branch as parameters move. Any that can goes to Phase 2's structure scan.
- **FontBakery risk** (PLAN.md section 10): count overlapping contours and
  zero-length segments per glyph in the report from the start, so Phase 2
  and Google's review are not surprised.

## Order of work

1. Two-resolution check of the open differences (design §1).
2. Instrumented base and reader, with Phase 0's tests passing on it.
3. Tight-reference rasteriser with METAFONT paint semantics; feature
   checks.
4. Engine for fills, then filldraw, then draw; concave-corner test.
5. Negative paint: holes, trims, dish.
6. cmr10 `o`, `H`, `a` end to end; then all of cmr10's scope; then cmb10,
   cmr5, cmr17.
7. `floor`/`ceiling` audit; report.

## Done when

a–z, A–Z, digits and punctuation at cmr10, cmb10, cmr5 and cmr17 meet the
tight and loose tolerances, with no vanishing feature, and identical
structure signatures across the four except `a` in cmb10. Phase 0's three
open differences are explained or fixed, and CI runs the checks.

## Calls made in the builder check

Marked *Builder-check call* above: the meaning of "punctuation" and the
UFO's glyph set; tolerance as a measured target, not yet a ceiling; the
third outcome in step 1; PostScript direction in the UFO.

## Left to the builder

- The offset-fitting method and the counts k and m. Choose the smallest that
  meet the tight tolerance at cmr5, where curves are tightest relative to the
  pen.
- The fixed point count for dish stretches, and how trims are cut.
- The log's exact record syntax, and where the reader lives (extend
  `tools/mfrun/spy.py` or replace it).
- The rasterisation resolution of the checks, and how to compute the
  distance.
- The concave-corner remedy, if the test finds the case in CM.
- The glyph names for slots without Unicode.
