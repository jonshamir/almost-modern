# Phase 3a: English prose in a browser, with Knuth's kerning

Status: approved approach, 2026-12-30 (Jon). Parent: PLAN.md Phase 3.
Runs alongside `2026-12-30-point-reduction-design.md`; per-glyph masters
come after point reduction.

## Intent

Jon wants to set English prose in a web browser in Computer Postmodern, at
any point of the four axes, with Knuth's kerning and the f-ligatures, and
have it look like TeX's Computer Modern. Accented letters come later.

Today a browser gets neither: the font has no `GPOS` (no kerning), its only
`GSUB` feature is `rvrn` (the a/7 swap), so `liga` never forms fi and fl,
and the ASCII `'` and `"` are missing, so a typed apostrophe in "don't"
falls back to another font.

## Goals

1. **Kerning, variable over the four axes.** Every master takes its kerns
   from its own direct generation's TFM (the MetaPost run's TFM, which its
   advance widths come from today; `ref.tfm`, METAFONT's, only checks them;
   corrected 2026-12-30 at pre-flight), so the kerns follow
   Knuth's formulas (`k#`, `kk#`, …) at each master and interpolate in
   between (masters at opsz 5: see goal 3). At every one of the 21 Knuth anchors, each kern pair equals
   Knuth's TFM kern rounded to font units, exactly, as the advances do
   (Ruling 28).
2. **`liga`** for ff, fi, fl, ffi and ffl, from Knuth's ligtable
   (`romlig.mf`), as a GSUB feature that browsers apply by default.
3. **No f-ligatures at cmr5** (Jon, 2026-12-30, after the comparison in
   `notes/evidence/phase3/cmr5-ligs/`, from `python -m tools.check.cmr5_ligs`).
   Knuth's cmr5 is a `ligs=1` font, cmr6 up are `ligs=2`. So:
   - `liga` is off below opsz 5.5 and on from 5.5 up, through a GSUB
     FeatureVariations condition on opsz (the boundary is my call: halfway
     between cmr5 and cmr6). Knuth's cmbx5 is `ligs=2`, so the region also
     stops below wght 550, halfway between cmr5 and cmbx5 (my call, from
     the plan's recon). The ff, fi, fl, ffi, ffl glyphs stay in the
     font at every size; only their forming switches.
   - The kerns of every master at opsz 5 and wght below 550 come from the
     `ligs=1` table, as in
     Knuth's cmr5: no kerns after f (before `! ' ) ? ]`). Between opsz 5
     and 6 those kerns interpolate from 0 to cmr6's.
4. **Straight quotes `'` (U+0027) and `"` (U+0022)**, from Knuth's own
   programs: "Straight single quote" (`romsub.mf:18`) and "Straight double
   quotes" (`sym.mf:406`), run with roman parameters (`serifs` true, so
   they get the bulb), in a renamed overlay copy with codes that don't
   collide with the roman's (`romsub.mf` puts the single quote at `oct"015"`,
   the roman's fl).
5. **Checks**
   - Exact: at each anchor, HarfBuzz shaping of a fixed English text
     (`liga` and `kern` on) gives, glyph by glyph, the advances and kerns of
     Knuth's TFM for that font (reference/<font>/<font>.tfm), each rounded
     to font units; word widths then agree with TeX within the rounding of
     their parts.
   - Visual: a generated browser specimen page next to TeX's own output of
     the same text at the same Knuth fonts, under `notes/evidence/phase3/`
     from a committed script.

## Non-goals

- Accented letters, Google Fonts Latin Core, the rest of ASCII
  (`< > \ ^ _ { | } ~`), `onum`, small caps, stylistic sets.
- The ellipsis `…` (U+2026), which Knuth's text fonts don't have: a typed
  `…` falls back to another font until Latin Core (my call).
- The word space: it stays at 1/4 em, 500 units (Jon, 2026-12-28, kept
  2026-12-30). Knuth's is about 1/3 em at cmr10; the specimen page says so
  next to the TeX output.
- Size: per-glyph masters (after point reduction) and point reduction (its
  own design, in parallel).
- `STAT`/naming beyond what exists, static instances.

## Anti-goals

- Kerning that isn't Knuth's (auto-kerning from outlines, hand kerning).
- TeX's ASCII ligatures in the web font: `--` → –, `---` → —, ` `` ` → “,
  `''` → ”, `` !` `` → ¡, `` ?` `` → ¿. Web text types the Unicode
  characters; turning a typed `--` into a dash would surprise. (My call;
  Jon can override.)
- Mapping `'` and `"` to the curly glyphs (Jon, 2026-12-30: draw real
  straight quotes).
- Any change to an existing glyph's outline: the outline and variation
  tables of every existing glyph stay byte-identical.

## Constraints

- Everything in PLAN's Global constraints and the Phase 2 spec still holds:
  UPM 2000; anchors exact (tight 2, loose 6 or ref_loose+2); interior 80
  units with `measure.ACCEPTED_INTERIOR`; Knuth's files never edited; new
  files only under `sources/overlay/` with `cpm` names; every figure from a
  committed script; the Mac build is the source of truth and
  `masters.json`'s hashes are re-recorded with `place --build-only --record`.
- The new quotes are held to the same tolerances as every shipped glyph
  (their METAFONT paint is their reference, as for the rest of the overlay).
  They are new to the roman, not changes to Knuth's shapes: list them in
  `notes/deviations.md` as additions so the end review sees them.
- Kern values must be exact at the anchors through the variation model. The
  advances needed `advance_deltas` (tools/build/quantize.py) because varLib's
  rounding of deltas can miss a master inside other masters' regions by a
  unit; kerns have the same problem and need the same treatment.
- Jon, 2026-12-30: keep fontTools' coordinate arithmetic (option (a)).
  Advances and kerns are exact in fontTools (the instancer) at every master
  and anchor, and tested there. HarfBuzz and browser results that come out a
  unit off at an anchor from 16.16 vs fontTools normalization (opsz 8:
  −6553 vs −6554 and the like) are accepted, for advances and kerns alike,
  and the checks list them as known exceptions. Option (b) stays open.
- Kern pairs: every pair Knuth's TFM kerns between two glyphs the font maps
  or forms (the f-ligatures included). Pairs on glyphs no Unicode text
  reaches (the Polish suppression bar, code 32) are left out. `a.alt` and
  `seven.alt` take the kerns of `a` and `7`.
- Parallel by default (`tools/space/pool.py`); run long checks only when
  needed (Jon, 2026-12-30).

## Approaches

- Kerning. **A (chosen):** each master's own TFM kerns into its UFO's
  kerning; ufo2ft builds the variable `GPOS`. B: Knuth's kern formulas
  parsed and evaluated as functions of the axes; same result, more code,
  more to get wrong. C: kerning measured from the outlines; not Knuth's.
- Ligatures: one way, the f-ligatures as `liga`.
- Quotes. **Knuth's own straight-quote programs (chosen, my call after
  recon):** they exist, follow the parameters and need no drawing. Drawn
  outlines were rejected (fixed shapes, wrong across the axes), and the
  earlier idea of new CM-style programs is unnecessary.

## Left to the builder

- Kern data structures (pairs or classes), feature-file generation, how the
  exact-at-anchor kern deltas are computed.
- The overlay file name for the quotes and their codes.
- The specimen page's layout and the English test text.
