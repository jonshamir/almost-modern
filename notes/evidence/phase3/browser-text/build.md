`python -m tools.space.place --build-only --record`

# The browser-text build (Phase 3a)

The one full build of the font with kerns, `liga` and the straight quotes,
on the Mac (the source of truth), 2026-12-30, from the 73 masters of
`sources/designspace/masters.json` (unchanged).

| | before (main, 38b57cb) | after (this build) |
|---|---|---|
| glyphs | 133 | 135 (+ `quotesingle`, `quotedbl`) |
| TTF | 2,725,924 B | 2,735,108 B |
| WOFF2 | 1,014,900 B | 1,017,924 B (7,540 B per glyph) |
| TTF sha256 | `bd1d2ce1…3687ad` | `3f5107fe0d3a4a43eb57a4b20a645fcd4eef0fa36ed68a61a133a9137376f23d` |
| WOFF2 sha256 | `7e12810c…dc9193` | `e6494bb3c7a47fb140df8c92b71261e4b3278c2a1c632334e49655d49d98235a` |

Build time: 48 min 34 s wall clock (30,106 s user, 246 s system, 1041 %
CPU). Not every outline came from the cache: this branch changed the
engine's code, so outline cache keys changed with it.

`--record` wrote the two sha256 and the toolchain (unchanged) into
`masters.json` and nothing else. Its `size` entry (133 glyphs,
1,015,440 B) is therefore stale: `--record` writes only `font`.

The build warns of "rounding left defects", 31 entries. The large ones are
`seven` at wght 800 wdth 135 opsz 5: 198 px at slnt -12 and 194 px at slnt 0,
against 1–4 px for the rest. They are inherited, not new: main's build log
(main checkout, `build/logs/rename-build.log`, 2026-12-30, gitignored; its
ttf sha256 is the `bd1d2ce1…` above) has the same 31-entry list. The warning
comes from `quantize_masters`, which this branch does not touch, and
`same-glyphs.md` shows every existing glyph's glyf, gvar, hmtx and HVAR
byte-identical to main's font.

## Checks

- `python -m tools.space.place --from-committed --strict` (32 min 34 s):
  exit 0, "133 of 133 points pass", "ok: every anchor exact, the TTF as
  committed"; the worst point is Phase 2's accepted `g` at wght=800 wdth=80
  opsz=5 slnt=-6 (99.77 units, `measure.ACCEPTED_INTERIOR`).
- `same-glyphs.md`: 0 changed, 2 added (`quotedbl`, `quotesingle`), 0 removed.
- `shaping.md`: HarfBuzz against TeX at all 21 anchors; 2 mismatches, both
  one-unit normalization differences at cmbx8 accepted by Jon (decision (a));
  no half-unit ties, nothing else. Its every-kern-pair section: 3749 pairs at
  the 21 anchors, 0 differ.
- `straight-quotes-after-f.md` and `straight-quotes-after-f.png`: f and ff before typed
  straight quotes, beside TeX's curly ones
  (`python -m tools.check.browser_text --closeup`).
- `specimen.png`: Chrome's setting at six anchors beside TeX's
  (`python -m tools.check.browser_text`). The check fails if the web font
  does not load, so the picture is in this font. `specimen.html` points at
  the WOFF2 by a relative URL into `build/`, so it renders only in a
  checkout with the build; `specimen.png` is the evidence.
