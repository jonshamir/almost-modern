# Reference output (generated, not committed)

METAFONT's own rendering of every Knuth font in scope: the ground truth for
outline and metric checks.

    python -m tools.check.make_reference          # all fonts, 2000 px/em
    python -m tools.check.make_reference cmr10    # one font

Each font gets `reference/<font>/` with:

- `<font>.gf`: bitmaps at 2000 pixels per em (one em = the design size), mode
  `blacker = 0`, `fillin = 0`, full overshoot. Pixel (m, n) is the unit
  square with lower-left corner (m, n), in pixels from the reference point.
- `<font>.tfm`: metrics. For cmr10 they equal TeX Live's `cmr10.tfm`; only
  the FAMILY, FACE and CODINGSCHEME header strings differ.
- `<font>.mflog`, `info.json`.

Notes:

- METAFONT numbers stay below 4096. The mode uses 72.27 pixels per inch and
  sets the resolution with `mag`. cmr5 overflows at 3000 px/em; 2000 works
  for every font in scope. Values between 2000 and 3000 were not tried.
- GF escapements differ from TFM width × pixels per em by up to 1.5 px,
  because `adjust_fit` in cmbase.mf rounds several terms to whole pixels.
  Use the TFM for advance widths, never the escapement.
- GF bounding boxes are not tight; use `GFChar.ink_box()`.
