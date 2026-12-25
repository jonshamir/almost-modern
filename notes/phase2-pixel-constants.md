# Phase 2: removing the pixel constants, measured

Phase 1 review items 1, 2 and 10, 2026-12-25. Knuth's programs add whole
device pixels in places (notes/phase1-floor-ceiling.md §1–§2). Under
MetaPost a pixel is 4.02 units at 10 pt and 8.03 at 5 pt, so these
constants pull the outlines away from METAFONT's ideal shape. This note
measures what removing them does, in all four Phase 1 masters.

Reproduce:

    python -m tools.check.pixel_variants cmr10 cmb10 cmr5 cmr17 --keep RUNS
    python -m tools.check.pixel_figures RUNS cmr10 cmb10 cmr5 cmr17

Tables and figures: `notes/evidence/pixel-constants/`. The patch list is
`PATCHES` in `tools/check/pixel_variants.py`. It holds every "scale" row of
the audit's §2 and every "drop" row of §1, and `tests/test_phase2_studies.py`
checks that each one is an audit site. The two variants:

- **zero**: each constant multiplied by 0, the shape with no pixel in it;
- **scale**: each constant multiplied by one reference pixel in MetaPost
  pixels, so it adds 1 unit at 2000 px/em, as METAFONT's reference does.

Both drop the floors, ceilings and `change_width`. The audit's "keep" rows
stay.

## Results (128 glyphs per font)

| font | MetaPost px | outlines that move | over 6 u from METAFONT: Phase 1 | zero | scale | pass every check, zero, no exceptions |
|---|---:|---:|---:|---:|---:|---:|
| cmr10 | 4.02 u | 38 | 4 | 0 | 0 | 128 |
| cmb10 | 4.02 u | 35 | 1 | 0 | 0 | 128 |
| cmr5 | 8.03 u | 36 | 25 | 0 | 0 | 128 |
| cmr17 | 2.36 u | 37 | 0 | 0 | 0 | 128 |

- With zero, every glyph passes every check in all four fonts, so
  `LOOSE_EXCEPTIONS` is no longer needed. That includes the 37 glyphs
  outside the Phase 1 scope. With scale, too, no glyph is more than 6 units
  from METAFONT.
- Zero and scale are within 2.3 units of each other everywhere except B,
  where they differ by up to 4.5 units (cmr5).
- The largest moves are cmr5's B (30 units), W (11), i (9) and the
  bracket, ß, G and g (about 8.5). In cmr10 the largest are B (16), c, a
  and æ (about 8.5).
- At reading sizes the change can't be seen (`at-size.png`: 14, 40 and
  160 px/em). It shows only in close-ups (`cmr5-changed.png`,
  `cmr10-changed.png`, `gaps.png`).

## B (item 2)

`cmr5-B.png`. The gap between B's lobes, where they meet the stem, closes
at about 7°. `romanu.mf:47` gives the strokes there half a pixel of extra
weight, so that the gap fills in cleanly on a printer. Each edge moves a
quarter-pixel's breadth into the gap, and at that angle the tip moves about
16 times as far: 30 units in cmr5. Removing the constant puts the tip 5
units from METAFONT's; scaling it puts it 1 unit away, because METAFONT's
reference adds the same half pixel (0.5 units).

## Zero or scale

Both pass. Scale reproduces METAFONT at 2000 px/em most closely, but that
is only because the reference itself is a 2000 px/em bitmap. In the font,
scale means "add 1 unit here", which has no design meaning. Zero is the
shape with no device in it, and it is what the overlay would say most
simply. Recommended: **zero**, with the tolerances unchanged.
