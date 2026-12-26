# Specimens past the axis ranges

    .venv/bin/python -m tools.space.extrapolation

"Hamburgefonstiv 1234", generated directly at each location and set by advance
widths (no kerning; interword space 6u). Blue labels name Knuth anchors, orange
labels mark locations outside the current `AXES`. Takes about 5 minutes on 14
cores.

| Figure | Contents |
|---|---|
| weight.png | wght 250-1000 at opsz 10, wdth 100 |
| width.png | wdth 80-135 at opsz 10, at wght 400 and at wght 700 |
| optical-size.png | opsz 4-36 at wght 400 and 700: first at one em, then with em proportional to opsz |
| slant.png | slnt 0 to -18 at wght 400, opsz 10 |
| corners.png | wght {300, 900} x wdth {90, 125} x opsz {5, 24} |

## Failures

None: no location failed in MetaPost or in the engine, and the engine left no
negative unapplied on these glyphs. That does not check the shapes themselves,
and only the specimen's glyphs were built.

## What looks broken or unusual

Seen by eye; not compared with METAFONT, so it is not established which of these
come from Knuth's programs and which from the outline engine.

- Hairlines almost vanish as opsz rises past 17.28. At wght 400, opsz 36,
  `hair#` is 0.002 pt (about 0.1 units of 2000): the thin diagonals of v and 4,
  the e bar and the thin sides of round letters are faint or nearly invisible.
  At wght 300, opsz 24 (`hair#` 0.005 pt, 0.4 units) they are barely there.
  No hair, stem or serif parameter printed for the checked locations was
  negative.
- opsz 36, wght 400: thin spike below the lower left of b's bowl; a jog in r's
  stem where its width changes; the serifs of s are needle-like.
- Tight spacing at large opsz (`letter_fit#` is negative): neighbours nearly or
  actually touch at opsz 36 (for example "34", "st"), and at wght 900, wdth 90,
  opsz 24.
- Heavy weights (about wght 800 and up at opsz 10): neighbouring serifs meet or
  nearly meet (for example "ur"), and counters of a, e, g and 3 get small.
- wght 900, wdth 90, opsz 24: the ear of g curls into a small shape with a
  white sliver inside.
