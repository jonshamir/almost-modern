`python -m tools.check.same_glyphs build/browser-text/before.ttf 'build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].ttf'`

# Existing glyphs' outline and variation data

Old: `build/browser-text/before.ttf`, 133 glyphs, sha256 `bd1d2ce1289c6da214cef043593df43ef700ca78519519a49e0a298e8b3687ad`.
New: `build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].ttf`, 135 glyphs, sha256 `3f5107fe0d3a4a43eb57a4b20a645fcd4eef0fa36ed68a61a133a9137376f23d`.

`before.ttf` is main 38b57cb's committed font (sha256 `bd1d2ce1…`), copied from
the main checkout's `build/place/committed-font/`.

Compared by glyph name: glyf (contour end points, coordinates, flags),
gvar (each variation's axes and coordinates), hmtx (advance, left side
bearing) and HVAR (advance deltas by region, zeros left out).

0 changed, 2 added, 0 removed: exit 0.

## Added

- quotedbl
- quotesingle
