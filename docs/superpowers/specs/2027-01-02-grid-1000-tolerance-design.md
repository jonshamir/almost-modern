# A 1,000 grid, a 6-unit tolerance, and dropped deltas: design

Date: 2027-01-02. Parent: `PLAN.md`, Phase 3. Evidence:
`notes/evidence/phase3/fewer-points/` on the branch `fewer-points-spike`
(`size-estimates.md`, `tolerance-ladder.md`, `o-at-2.md`).
Plan: `docs/superpowers/plans/2027-01-02-grid-1000-tolerance.md`.

Units: a **new unit** is 1/1,000 em. An **old unit** is 1/2,000 em, so one
new unit is two old ones. A bare number in this document is in new units.

## Intent

The WOFF2 is 837,828 B, and nearly all of it is the variation table (`gvar`
1,950,716 B uncompressed, `glyf` 44,360 B). The font is held to 1 new unit of
Knuth at his sizes, much finer than anyone sees in text. Jon decided on
2027-01-02 to spend some of that accuracy on size:

1. The grid (units per em) goes from 2,000 to 1,000.
2. The finished font may be at most 6 units (0.6% of the em) from the
   engine's outline, in total: rounding, curve fitting and dropped deltas
   together.
3. Deltas that a renderer can infer from their neighbours are dropped when
   the variable font is assembled, above tolerance 0.

He decided two more things the same day, on this design's questions:

4. A stroke's thickness may change by 2 units or 5% of the stroke's
   thickness, whichever is larger.
5. The limit between Knuth's fonts, and each place he had accepted beyond it,
   rises by 6 units, because the fitting tolerance adds on top of the
   interpolation error. At the end he sees how the worst cases look.

Everything else here is the controller's call, or this design's where marked
**(design)**; the controller has accepted those (see Decided).

## Goals

- A much smaller WOFF2, reported as a real file against 837,828 B.
- No glyph more than 6 units off at any of the 73 masters.
- No stroke thinner or thicker than Knuth's there by more than 2 units or 5%
  of its thickness, whichever is larger.
- No pinhole, slit that severs a stroke, filled counter, or lost cut.
- Advance widths and kerns equal Knuth's to the nearest 1/1,000 em.

## Non-goals

Fewer masters, coarser delta steps, masters per glyph, the spike's fitter A,
merging overlaps, any change to the engine or its own check.

## Anti-goals

- Passing by loosening a check after seeing the result. A glyph that fails
  gets a tighter setting; a limit changes only if Jon says so. His two
  decisions above were made before any build.
- A hairline that is within 6 units everywhere and has nearly vanished.
- Estimates shown as results. Jon gets the built file's size.

## Constraints

- Knuth's files under `sources/knuth/` are never edited.
- The Mac build is the source of truth; `masters.json` holds its hashes.
- One heavy whole-font job at a time, about 12 workers. Tuning runs on the
  12 sample glyphs (`tools.check.point_reduction.SAMPLE`).
- Every number or figure shown to Jon comes from a committed script with its
  output under `notes/evidence/`.
- Nothing is pushed or merged to main without asking Jon.
- Work happens in a new worktree, on a branch from `fewer-points-spike`.

## Approaches considered

**A real 1,000 grid, or 2,000 with deltas in steps of 2.** Measured on
today's font, with error-correcting rounding and no repair:

| | WOFF2 | largest error at a master | widths |
|---|---:|---:|---|
| 1,000 grid | 709,964 (−15.3%) | 0.7 | to 1/1,000 em |
| 2,000, deltas in steps of 2 | 699,024 (−16.6%) | 0.7 | as today |

They are nearly equal, and steps of 2 keep finer widths. Jon picked the 1,000
grid. It is also the simpler thing to explain and maintain: one grid, the
usual one for fonts of this kind, and no coordinates that may only be even.

**One total limit, or a limit per part.** A total is what a reader sees and
what Jon set. Limits per part would be simpler to enforce but would waste
what a part does not use. Picked: one total, checked on the finished font.
The parts have starting shares, which are settings, not promises.

**Today's fitter, or the spike's fitter A.** On the sample, both parts of
today's method at the same tolerance N, against A:

| N (old units) | refit + cu2qu, points | its largest error (old) | A, points |
|---:|---:|---:|---:|
| 2 | −26.2% | 2.95 | |
| 3 | −31.0% | 4.62 | −34.9% |
| 5 | −37.0% | 8.09 | −38.3% |
| 10 | −43.9% | 10.90 | −42.6% |

A's lead is gone by 5 to 10 old units and A is far slower. Picked: today's.

**How far to drop deltas.** On the 1,000 grid with error-correcting rounding:

| tolerance | WOFF2 | at a master | between masters |
|---:|---:|---:|---:|
| 0.5 | 739,428 | | |
| 1 | 649,464 (−22.5%) | 1.7 | 3.1 |
| 2 | 466,504 (−44.3%) | 2.6 | 4.7 |
| 2.5 | 433,132 (−48.3%) | 3.1 | 4.9 |
| 5 | 360,416 (−57.0%) | 5.7 | 11.3 |

These errors are against today's font, in new units, rounding included. 2 is
picked as the start. 5 leaves nothing for fitting and is far past 6 between
masters. Below 1, dropping makes the file larger, so there is no point in a
setting under 1.

Looser fitting together with the two other changes has not been measured in
bytes. No total saving is promised here; −44% is what the grid and the
dropped deltas gave without it.

## Design

### Two frames (design)

`tools/check/raster.py` has `UPM = 2000`. It is not only the font's grid: it
is the scale METAFONT's bitmaps are made at, the unit of the engine's
geometry, and it sets the real size of Knuth-parameter floors in
`tools/space/axes.py` (`FLOOR_UNITS / UPM`). Changing it would change shapes.

So `raster.UPM` stays 2000 and is called the **check frame**. The font's grid
is a new constant, `FONT_UPM = 1000`, which becomes the default of the `upm=`
parameter the build already passes around. Outlines read from a built font
are scaled into the check frame in one place, `measure.instance()`, by the
font's own units per em, so today's 2,000 font can still be measured for the
before and after. Limits and messages are in new units.

### Limits

The engine's own check (`compare.check_glyph`, used by Phase 1, the
k and m choice and about 40 tests) judges the engine, not the font. It keeps
its limits, and `tools/check/compare.py` is not edited (design). The font's
check (`measure.anchor_check`) takes its limits from a new module,
`tools/check/limits.py`.

| constant today | old units | new value (new units) | why |
|---|---:|---:|---|
| font grid (`UPM` as used by the build) | 2000/em | `FONT_UPM` 1000/em | Jon |
| `raster.UPM` | 2000/em | unchanged | the check frame, above |
| `TIGHT_UNITS`, engine's check | 2.0 | unchanged (1) | judges the engine |
| `TIGHT_UNITS`, font's distance | 2.0 | `EDGE_UNITS` **6** | Jon |
| `TIGHT_UNITS`, smallest speck or hole that counts | 2.0 | 1 (same size) | noise floor, not accuracy |
| `TIGHT_UNITS`, missing cut: speck size | 2.0 | 1 (same size) | the same |
| `TIGHT_UNITS`, missing cut: "far from ink" | 2.0 | **6** (design) | see below |
| `TIGHT_UNITS`, allowance past a reference gap | 2.0 | 6 | it is the distance limit |
| `LOOSE_UNITS`, when the two references disagree | 6.0 | 3 (same size) | a fact about the references |
| `LOOSE_UNITS`, font to METAFONT's bitmap | 6.0 | `LOOSE_LIMIT_UNITS` **8** (design) | 3, plus the 5 the distance limit grew |
| none | | `THICKNESS_UNITS` **2** or `THICKNESS_SHARE` **5%** of the stroke, the larger | Jon; new check |
| `INTERP_UNITS` | 80 | **46** (40, plus 6) | Jon: fitting adds to the interpolation error |
| `ACCEPTED_INTERIOR`, four places | 82, 83, 94, 100 | **47, 47.5, 53, 56** (41, 41.5, 47, 50, each plus 6) | Jon, the same |
| `TIGHT_RES`, `LOOSE_RES` | 2, 1 px/old unit | unchanged | check frame |
| `QUANT_UNITS` | 1.5 | 4 | not below the fit |
| `WINDOW`, `REACH` | 16, 8 | 32, 8 | sized for longer curves |
| `REFIT_UNITS` | 0.25 | the glyph's own tolerance | see Fitting |
| `CUBIC_ERROR_UNITS` (floor) | 0.25 | 0.125 (same size) | today's fit, the way back |
| `TOLERANCE_CHOICES` | 1, 0.5, 0.25 | 1.5, 1, 0.5, 0.25, 0.125 | see Fitting |
| `SPACE_ADVANCE` | 500 | 250 (same size) | 1/4 em |
| `ASCENDER`, `DESCENDER` | 1700, −700 | 850, −350 (same size) | |

The "far from ink" rule: a cut counts as missing if the font inks any part
of it more than that distance from the reference's ink. Its docstring says
why: ink there is "past any tolerated edge difference". With edges allowed to
move 6, keeping 1 would call an ordinary shifted edge a missing cut. Cuts
shallower than 6 are still caught by the second rule (more than half of the
cut inked), which is unchanged.

The loose check compares with METAFONT's pixel-rounded bitmap. A font within
6 of the logged paint is nearly always within 8 of the bitmap, so its
distance adds little; its topology comparison is what still earns its place.

### Thickness check

A distance limit of 6 lets both edges of a stroke move 6 towards each other.
Hairlines at 17 pt are 11 to 18 units wide. The new check says a stroke's
thickness may change by at most `max(2, 5% of its thickness)` (Jon). 2 is what
today's distance limit allows at worst (1 on each edge). The 5% takes over
above 40 units: a 90-unit stem may change by 4.5, a hairline by 2.

Method, on the bitmaps the tight check already paints:

1. Take the distance of every ink pixel to the nearest edge, in the reference
   and in the font.
2. In the reference, take the middle line of each stroke: ink pixels where
   the gradient of that distance is under 0.7. (At 0.5 an upright bar an even
   number of pixels wide has no middle line.)
3. At each such pixel, compare with the font's largest distance within 6
   units of it. Twice the shortfall is how much the stroke has thinned.
4. Swap the two images for thickening.
5. Judge each place against its own limit, from the reference's thickness
   there: a hairline beside a stem does not get the stem's 5%.

A prototype gave: upright, slanted and curved strokes moved 5 units, 0; the
same strokes thinned by 3 units, 2.6 to 3.2; a bar 89 units wide thinned by 3,
3.0; a 90-unit bar changed by 4 and by 5, 4.0 and 5.0; a tapering stroke moved 5 units, 0. It is blind within 6 units of a
thicker part (a hairline's last 6 units before a stem), which the distance
check covers.

It runs at all 73 masters, not only at Knuth's 21 fonts.

### The budget

| part | starting share | measured so far |
|---|---:|---|
| rounding | 0.7 | 0.7 |
| refit + cu2qu | 3 | 2.3 at 1.5 each (sample, rounding included) |
| dropped deltas | 2 | 2.6 with rounding |

The sum is 5.7. The check compares with the logged paint, which the engine's
outline itself misses by up to about 0.9, so a worst case of 6.6 is possible
on paper. Errors rarely line up, and the check at 6 decides.

### Fitting

Today refit runs at one tolerance for the whole font and cu2qu at one per
glyph. Here the per-glyph value sets both (design): 1.5, 1, 0.5, 0.25 or
0.125, loosest that passes. At 1.5 the two add up to the share of 3. At 0.125
the glyph is fitted exactly as finely as today. Without this, a glyph that
fails because of the refit would have no tighter setting to go to.

The values live in `sources/designspace/cu2qu.json`, written by
`python -m tools.space.tolerance`, whose judge runs the font's check at every
master. The five choices are confirmed or changed on the sample (plan, Task 4).

### Rounding and repair

`o-at-2.md` found three faults in `tools/build/quantize.py`:

1. **The limit sits below the fit.** It becomes 4: above 3 + 0.7, and leaving
   2 for dropped deltas. The rule against the paint, today `TIGHT_UNITS`,
   becomes 4 too.
2. **Reach and window are sized for short curves.** The repair looks for
   points whose control polygon passes within 4 units of a defect; with long
   curves the polygon is further away than that. It will measure to the curve
   a point shapes, not to its polygon, within 8 units. The scoring window is
   the defect plus 32 units and every curve the movable points shape, so a
   move cannot add a defect outside it.
3. **Everything is repainted after every defect.** The reference's paint,
   edges and distances are computed once per glyph and master. After a
   defect only its window is checked; the whole glyph is checked once at the
   end.

The repair never returns more defect pixels than plain rounding gave.

Topological defects get their own check at any tolerance (design): holes and
ink pieces are labelled in both images, and a hole or piece (of speck size or
more) with no counterpart is a defect however near an edge it is. A notch
that closes along its length without severing anything is a moved edge, and
the distance limit judges it.

### Dropped deltas

`exact_variations` writes each master's deltas so that the font there is that
master exactly. That property is given up for outlines. Advances and kerns
keep it.

Masters are taken in the variation model's order. Each one's delta is its own
coordinates less what the deltas already written give there, **after**
dropping, rounded. A later master thus corrects earlier errors instead of
adding to them. Then the droppable deltas are found
(`fontTools.varLib.iup`), and kept only where the result packs smaller. This
is what the spike's "corrected" rows do.

Dropping comes after the repair, so it can reopen a pinhole the repair
closed. Each glyph therefore gets the loosest of 2, 1.5, 1 or none at which
all 73 masters pass the font's check, recorded in
`sources/designspace/deltas.json`. The glyphs not at the loosest setting, in
either table, are the list Jon gets.

### Verification

Today only Knuth's 21 fonts are held to the distance limit in the finished
font. The other 52 masters were covered by being exact. With that gone, a new
check, `tools/check/font_masters.py`, runs on the built font:

- at all 73 masters, against the logged paint: distance 6, thickness,
  topology, missing cuts;
- between masters, at 200 fixed random places, against the same font built
  without dropped deltas: distance reported, at most 6 (design).

The existing 133 test points stay. 112 of them lie between Knuth's fonts, held
to 46 or to Jon's raised ceilings. Past those, the work stops for Jon.

Jon gets a figure of the worst cases as soon as it exists: between fonts, the
four accepted places and the worst few under the general limit; at the
masters, the worst distance and the worst thickness change. Each is drawn
large against Knuth's shape and set as text at 16 and 32 px, before and
after, with its measured distance.

### Widths and kerns

The promise becomes "Knuth's, to the nearest 1/1,000 em". A trial over all
2,730 characters of the 21 fonts found no case where MetaPost's width and
METAFONT's round differently at 1,000, though 138 lie within 0.01 of a half
unit. Kerns are a different matter: today they are rounded at 2,000 and would
be rounded again at 1,000, which puts 692 kerns in the 21 fonts a unit off.
Kerns will be carried in em and rounded once. That edit is in
`tools/build/kerning.py`, which the engine's cache key covers, so the next
whole-font build also replans (about 20 minutes, once).

The promise is written in `PLAN.md` (lines 45, 53, 93–99, 304–305, 365–367,
565) and in the docstrings of `ufo.py`, `variable.py`, `quantize.py` and
`measure.py`. Dated specs and notes are records and are not rewritten.

## Left to the builder

- Names and structure inside a module, where the plan gives no signature.
- How the repair caches its images.
- The final fit and drop choices, by the plan's rules, on the sample.

## Decided

All on 2027-01-02. By Jon:

- **Thickness:** `max(2, 5% of the stroke's thickness)`. Rounding alone can
  change a thickness by up to 1.4 and a fit of 3 on each edge by up to 6, so a
  flat 2 would have refused much of the saving on thick strokes. Thickness may
  still refuse settings that the distance would allow; Task 4 reports how
  often.
- **Between Knuth's fonts:** the general limit goes from 40 to 46 and each
  accepted ceiling rises by 6. Without that, the g at wght 800, wdth 80,
  opsz 5, slnt −6 had almost no room: 49.9 against 50. He sees the worst
  cases at the end. Nothing goes past the raised numbers without him.

By the controller:

- **Missing-cut rule:** speck size unchanged, the "far from ink" distance 6.
- **Engine's check:** keeps its limits; the font has its own.
- **Between masters:** at most 6 from the same font without dropped deltas.
- **Fit pass over all 130 glyphs:** a necessary run, not a tuning sweep.
- **Frames:** `raster.UPM` stays 2000, with a separate `FONT_UPM = 1000`.
