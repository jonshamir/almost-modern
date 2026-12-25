# Phase 2: the point budget and overlaps

Decision (2026-12-25, Phase 1 review item 8): keep as few points per glyph
as compatibility allows, and drop zero-length cubics where possible.

Numbers: `python -m tools.check.point_budget` (the four Phase 1 masters,
cmr10 counts; one cubic = 3 points).

## Where cmr10's 43,179 points go

| element | count | points | share | what it is |
|---|---:|---:|---:|---|
| seg | 3,748 | 30,378 | 70% | one source segment's offset, k = 3 cubics |
| join | 3,044 | 9,132 | 21% | the turn between two segments, m = 1 cubic |
| cut | 311 | 3,549 | 8% | edges left by erases and dishes |
| cap | 40 | 120 | 0% | round stroke ends |

## What can go without breaking compatibility

An element can be changed only where it is the same kind of thing in every
master. Otherwise the masters stop having the same points. Of the 6,487
elements that match in all four masters:

- **Straight segments.** 1,817 of 3,434 segments are straight in every
  master: every control point lies within 0.25 units of the chord. Each one
  is now 3 cubics (9 points); as a line it is 1 point. That saves 13,162
  points.
- **Zero-length joins.** 1,900 of 2,742 joins have no length in any
  master. They sit where two segments meet without a turn, mostly where
  Knuth's paths pass through a smooth knot. Dropping them saves 5,700
  points.

Together these leave cmr10 at **24,317 points, 56% of now**, with every
master still compatible. Interpolation keeps both properties: a line
between two lines is a line, and a join that has no length at every master
has none in between.

A third saving is not measured yet. k = 3 is the fewest cubics that keep the
*worst* segment in the four fonts within the tight tolerance (cmb10's 6 and
9 need it). Most curved segments meet the tolerance with 1 or 2. Choosing k
per segment, as the most any master needs for that segment, keeps the
masters compatible and should save several thousand more. Phase 2 measures
it.

The other 842 joins turn in at least one master, so they stay, at one
cubic each.

## Overlaps: the options

Knuth draws each glyph as overlapping strokes. Phase 1 keeps them: cmr10
has 428 overlapping contours. An overlap is harmless to the shape. The
question is how renderers fill it, and what a merge would cost.

1. **Keep overlaps in the variable font, with the overlap flag set**
   (`OVERLAP_SIMPLE` on each glyph's first point in `glyf`). This is what
   most variable fonts do, and what Google Fonts accepts: FontBakery checks
   for the flag. Apple's and FreeType's rasterisers then fill overlaps
   correctly. Some older renderers can show a faint seam where two contours
   overlap at small sizes with anti-aliasing. Cost: none; it is a build
   flag.
2. **Merge overlaps in every master.** This changes the point structure
   from master to master, because where two strokes cross depends on the
   weight. Most glyphs would stop interpolating. Not viable.
3. **Merge only where the merged result is compatible in every master.**
   This saves the hidden inside points too, but each new master can undo
   it, and it needs a check across the whole designspace. It is brittle for
   a modest gain.
4. **Remove overlaps when cutting static instances.** Static TTFs and any
   web build cut to one instance (fontTools `instancer
   --remove-overlaps`) get clean, merged outlines. The variable font keeps
   option 1.

Recommendation: **1 + 4**. Keep the overlaps in the variable font with the
flag set, and merge them in static instances. This is the standard practice
and costs nothing in compatibility. Option 3 can be revisited if the file-size
budget is tight after the point savings above.
