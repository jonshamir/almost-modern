# Computer Postmodern: implementation plan

A variable-font port of Donald Knuth's Computer Modern, generated from the
original METAFONT programs.

Status: Phase 0 done; Phase 1 complete, 2026-12-24 (the outline engine at
cmr10, cmb10, cmr5 and cmr17; findings in `notes/`). Phase 2 complete,
2026-12-30, on branch `phase-2`: the four-axis variable roman has 73 masters,
every anchor is exact, and 133 of 133 test points pass, 4 of them accepted by
Jon (`notes/phase2-data.md`). Phase 3a (browser text) complete, 2027-01-01,
merged into `main`: Knuth's kerns and f-ligatures (`kern`,
`liga`) and the straight quotes; 135 glyphs, 133 of 133 test points pass,
and HarfBuzz sets English text as TeX does at the 21 anchors but for
one-unit normalization differences Jon accepted: HarfBuzz is a unit off on 6
advances at cmbx8 (`shaper-rounding.md`), 2 of which the test text reaches
(`shaping.md`, both in `notes/evidence/phase3/browser-text/`). Phase 3b
(point reduction) complete, 2027-01-01, merged into `main`:
points −29.2% and WOFF2 −17.7% with every anchor and interior point
passing (`notes/evidence/phase3/point-reduction/steps.md`, measured before
the browser-text merge; the merged font, 135 glyphs, passes 133 of 133 test
points, and its hashes are in `masters.json`). The Mac build is the source of
truth: the hashes in `sources/designspace/masters.json` are recorded from it,
and CI's Linux designspace jobs run only by hand (a cold build does not
finish on a 4-core runner within 6 h). Last updated 2027-01-01.

---

## 1. Decisions

### Locked

| Topic | Decision |
|---|---|
| Name | **Computer Postmodern** (companions: Computer Postmodern Sans, Computer Postmodern Mono) |
| Pipeline | Own pipeline from Knuth's public-domain METAFONT sources |
| Fidelity | **Faithful default.** The default instance reproduces cmr10. Tuning for screens comes later, through axes and presets, not by redrawing the default. |
| Scope for 1.0 | Roman (weight, width, slant, optical size), grade and contrast axes, true italic, sans and mono companions |
| Release | GitHub with web fonts first; Google Fonts as a goal |
| Licenses | Fonts: SIL OFL 1.1, no Reserved Font Name. Build code: MIT |
| Copyright notice | "Copyright 2026 The Computer Postmodern Project Authors (https://github.com/jonshamir/computer-postmodern)", with Jon Shamir listed in `AUTHORS.txt`. This is the form Google Fonts asks for (verify against their license-file guide). |
| Repository | Public from day one |
| Reference grade | `GRAD = 0` is METAFONT's ideal shape (`blacker = 0`) |
| Optical-size scale | Honest point sizes; revisit under "later tuning" |
| First public pre-release | When the roman has all six axes (end of Phase 4) |
| Units per em | 2000 (decided 2026-12-23 from the Phase 0 measurement, `notes/phase0-upm.md`). Phase 2 measures the file-size cost against 1000 and reports (`notes/evidence/phase2/upm.md`, on the two-master test font). Not re-measured for the 73-master font (Jon, 2026-12-29): the anchors must be exact (2 units of UPM 2000), and one rounding step at UPM 1000 is already 1 of those 2, which rules out 1000 whatever it saves. Per-glyph masters (Phase 3) are the size lever. If that changes, rerun `python -m tools.space.figures --placement build/place/placement.pkl` |
| Spacing | No raster spacing tweak: `shrink_fit = 0`, glyphs centred in their advance (Ruling 5, confirmed in the Phase 1 review, 2026-12-25) |
| Construction switches | A glyph whose construction changes across the designspace (bold `a`, bold small `7`) may switch through feature variations instead of blending (2026-12-25) |
| Point budget | As few points per glyph as compatibility allows: no zero-length cubics where every master has them; straight segments as lines; cubics per segment chosen per segment, not globally (2026-12-25; `notes/phase2-points.md`) |
| Checked glyphs | From Phase 2, every glyph the fonts ship is held to the tolerances, not only the 91 names of the Phase 1 scope (2026-12-25) |
| Evidence | Every figure and table a note relies on comes from a committed script and lives under `notes/evidence/` (2026-12-25) |
| Pixel constants | **Zero**: every MetaPost-pixel constant the audit marks "scale" is removed, and its "drop" floors and ceilings go (2026-12-25; `notes/phase2-pixel-constants.md`) |
| Companion files | Three files for 1.0 (roman, sans, mono). Serif-axis spike done (2026-12-26): a serif axis is feasible after 1.0 only with a "roman-construction sans", not cmss10 itself (`notes/phase2-shared-designspace.md`). Re-run 2026-12-29 against the Phase 2 structure plan, recommendation unchanged: the structural cost is lower than first estimated (a zero-depth dish rule or a sub-unit `dish#` floor, a one-line bulb fallback, the `arm` hook made general), and the real cost is size (the roman is already 7.6 KB of WOFF2 per glyph against 2.5 KB; a sans side adds masters and serif points to gvar) and the sans terminals. Revisit after per-glyph masters (Phase 3) |
| Axis ranges | wght 300–800, wdth 80–135 (widened from 90–125 by Jon, 2026-12-29, after the extrapolation specimens: both ends sound at wght 400 and 700), opsz 5–24, slnt 0 to −12°; beyond Knuth's anchors the parameters extrapolate linearly, except that the hairlines that trip Knuth's "bad pos" check at wght 300, `hair#` and `cap_hair#`, are held at least 4 units (at 2000 UPM) wider than the `tiny` pen (Jon, 2026-12-26; narrowed from four parameters to these two in Task 6b, since `vair#` and `thin_join#` are at or below `tiny#` at Knuth's own anchors; the floor changes no anchor). A registered departure: `notes/deviations.md`, `hairline-floor`. Watch point: wght 300 × opsz 24 hairlines |
| Departures from Knuth's shapes | Every deliberate change to what Knuth's programs draw is in one register, `tools/space/deviations.py`, measured and listed in `notes/deviations.md` for review at the end: pixel constants at zero, the hairline floor, and the `bulb` cut fix and nick fill (Jon, 2026-12-26). The anchors are exact against METAFONT running this shipped design; the a/7 switch rules and `cpm_*` hooks are not departures |
| Degenerate elements | The engine never deletes an element: a piece that shrinks to nothing stays as a zero-length element, so structure doesn't change with parameters. The structure plan still drops elements zero-length in every master (2026-12-26) |

### Open

1. **Slant axis in the Google Fonts build.** A roman file with `slnt` plus a
   separate true italic is unusual; ask the Google Fonts team before
   submitting.
2. **Courtesy contacts.** Amine Anane (DigitalKhatt CM, prior art): write
   once Computer Postmodern is complete (decided 2026-12-23; see Phase 7). Poem
   Editions (their unrelated family is called "Almost").

### Later tuning (deliberately deferred)

- A darker "Book" or "Screen" named instance built from grade and contrast.
- Remapping `opsz` for screen use.
- Any change to the default instance itself.

---

## 2. What "faithful" means here

- **Default instance** (`wght 400, wdth 100, opsz 10, slnt 0, GRAD 0`,
  default contrast) is cmr10: same shapes, same advance widths, same kerns and
  ligatures.
- **Every Knuth font in scope is a named instance** at an exact axis location
  (cmr5–cmr17, cmb10, cmbx5–cmbx12, cmsl8–cmsl12, cmbxsl10, and the italic,
  sans and typewriter sets in their own files). Knuth's Concrete Roman
  (ccr5–ccr10, ccsl9–ccsl10) and cmdunh10 (Dunhill) are named instances of the roman too (Phase 4); ccti10
  goes with the italic and cccsc10 with the small caps.
- **Tolerances (targets, to be confirmed in Phase 1):**
  - Outline distance at Knuth anchors, against two references (section 8):
    tight against rasterised MetaPost geometry, the ideal shapes from the same
    program (value set in Phase 1); loose, 3 units per 1000 em or better,
    against METAFONT, whose bitmaps are grid-rounded and so legitimately
    differ at edges.
  - No feature present in a reference may vanish. The dish serifs are 1.6–3.9
    units deep, the same size as the loose tolerance, so a distance check
    alone would pass a glyph that lost them.
  - Outline distance elsewhere in the designspace: 80 units at UPM 2000
    (4% of the em) against direct generation with the same parameters
    (Jon, 2026-12-28, after the error figures; it was 10 per 1000 em, 20
    at UPM 2000, decided 2026-12-26). Four interior points are accepted
    past it, each capped at its measured distance (Jon, 2026-12-29;
    `measure.ACCEPTED_INTERIOR`).
  - Advance widths, kerns: exact after rounding to the chosen UPM, at all
    21 Knuth roman anchors; anchors win over the size budget (2026-12-26).
- **Not promised:** identical line breaks in TeX. This is a new family with a
  new name, not a drop-in replacement for `cmr10`.

---

## 3. Licensing and provenance

- **Knuth's sources** (CTAN `fonts/cm/mf`): public domain. CTAN's summary of
  the Knuth license allows unlimited redistribution of unmodified files and
  requires modified files to be renamed.
  - Keep the originals untouched in `sources/knuth/`.
  - Put every change in new files with new names in `sources/overlay/`.
  - Never reuse `cm*` font names. Also avoid the `am*` pattern, which belongs
    to Knuth's obsolete predecessor fonts.
- **Font name:** keep "TeX" and "METAFONT" out of it. No "Knuth" either
  (Google Fonts bars copyright holders' names in family names).
- **Outputs:** OFL 1.1 without a Reserved Font Name (a Google Fonts
  requirement). An open license still needs a copyright holder to grant it, so
  the notice names "The Computer Postmodern Project Authors" and `AUTHORS.txt` lists
  Jon Shamir. Build code is MIT.
- **Optical-size note for users:** browsers map CSS px to `opsz` units
  one-to-one (verify), so 16–18px body text lands near the delicate cmr17
  design. Document how to pin `opsz` by hand.
- **Do not import glyphs** from Computer Modern Unicode (OFL with a reserved
  name), Latin Modern (GUST Font License) or New Computer Modern (mixed, partly
  GPL3 with font exceptions). Check the EC/TC font license before borrowing any
  of their METAFONT code; writing new programs is the safe default.
- **New glyphs** are written as new METAFONT programs in the CM idiom, so they
  respond to every axis automatically.
- Keep a `PROVENANCE.md` listing, per glyph, which Knuth program or new program
  produced it.
- This is a plan, not legal advice.

---

## 4. Repository layout

```
sources/
  knuth/            pristine CM sources, original names, never edited
  overlay/          instrumented base, new glyph programs, parameter files
  designspace/      generated .designspace and UFO masters (build output)
tools/
  mfrun/            drives MetaPost, collects logged geometry
  geom/             stroke expansion, piece handling, curve fitting
  space/            axis -> parameter mapping, master placement
  build/            UFO writing, features, variable font compile
  check/            reference renders, diffs, metric checks
reference/          METAFONT bitmaps and TFM files (ground truth, generated)
fonts/              released TTF / WOFF2
docs/               specimen and demo site
PLAN.md  README.md  PROVENANCE.md  AUTHORS.txt  OFL.txt  LICENSE (MIT, code)
```

Tooling: MetaPost and METAFONT (TeX Live), Python with fontTools, ufoLib2,
ufo2ft or fontmake, skia-pathops or booleanOperations, numpy/scipy, uharfbuzz,
FontBakery, gftools, diffenator2.

---

## 5. Pipeline

```
CM programs + parameter set
        |
  [1] run under MetaPost with an instrumented base
        |      (logs paths, pens, paint operations; draws nothing)
  [2] geometry: expand pen strokes, order pieces, fit curves
        |      (fixed segment counts -> identical structure at every setting)
  [3] one master = one parameter set -> UFO
        |
  [4] master placement loop (add masters where interpolation error is high)
        |
  [5] designspace -> variable TTF (joint cubic-to-quadratic), WOFF2
        |
  [6] validation against METAFONT reference and TFM
```

Key engineering points:

- **Instrumented base.** Redefine `fill`, `unfill`, `draw`, `undraw`,
  `filldraw`, `unfilldraw`, `erase`, `penstroke`, `pickup`, `cullit` and
  `beginchar`/`endchar` so each paint operation is logged *when it is
  painted*: the operation, its paint order and an ordinal within the glyph,
  with its path, pen and sign. Keep `erase` and `unfill` apart: under
  METAFONT `erase` culls before and after, `unfill` does not. The ordinal is
  the piece's identity; negative-paint handling, the compatibility check and
  debugging all key on it. (The Phase 0 logger walks the finished picture,
  so it has neither.) Start from `mfplain`. (Verified in Phase 0: all fonts
  in scope run under it unchanged. See `notes/phase0-spike.md`.)
- **Device rounding.** Settled by `mfplain`: it makes `round`, `hround`,
  `vround` and `good.*` identities and fixes `pt` whatever the resolution,
  so MetaPost gives the ideal shapes. What remains is an audit of the
  explicit `floor` and `ceiling` calls, which act on mfplain's fixed grid:
  46 in Knuth's files, 42 of them outside comments, 15 in the programs in
  scope (cmbase 8, romanl 2, romanu 1, romspl 1, punct 3). Verify against TFM
  values either way.
- **Pen strokes.** `filldraw` with a circular nib is the filled outline offset
  by the nib radius with round joins. Offsets of cubics are not cubics, so fit
  them with a fixed number of segments per source segment.
  - Expand a null pen (a nib parameter of 0) as a zero-radius circle, so a
    path filled without a pen in one master has the same structure as with a
    pen in another (the "soft" flips: 67 glyphs in cmu10, 75 in the sans).
  - At a concave corner the outward offset loops back on itself, and under
    non-zero winding the reversed loop can punch a hole. Not yet seen in CM;
    the engine gets a test for it.
- **Compatibility by construction.** Do not merge overlapping pieces. The same
  program yields the same pieces with the same segment counts at every
  parameter setting, as long as no `if` branch flips. Variable TrueType allows
  overlapping contours.
- **Negative paint.** Every case is handled per piece, with no boolean across
  pieces (counts per roman font from Phase 0):
  - *Holes* (1: Δ; also cmvtt10's fl/ffl): an `unfill` wholly inside one
    piece becomes a reversed contour.
  - *Trims* (26, "erase excess"): a cut at one piece's edge, with a fixed
    result structure across the designspace, checked per glyph.
  - *Erases across several pieces* (92, all dish serifs) become several
    single-piece trims, because (A ∪ B ∪ C) − L = (A − L) ∪ (B − L) ∪ (C − L).
    This holds for pieces painted before the erase, which the paint order in
    the log gives. The pieces stay separate.
  - The dish is modelled in every master. Dropping it is not an option: every
    master on the optical-size axis needs the same structure, and below 10 pt
    the dish is deeper than the tolerance. Method: replace the affected
    stretch of each piece's base edge with the matching part of the dish
    curve, with a fixed point count. A generic boolean library would struggle
    where the lens meets the base at zero depth, at the serif tips.
- **Branch flips.** Record a structure signature (piece count, segment counts)
  per glyph per master. Where it changes, both constructions must exist across
  the whole designspace: a renamed overlay copy of the program with the branch
  made a parameter, and feature variations that swap the two at a chosen
  switch point. The roman has two: `a` (the test `hair#+.5stem#>1.5u#` in
  `romanl.mf`, true in the bold fonts: the stem's base becomes a hook) and `7`
  (a geometric test in cmbase's `arm` drops one knot from the beak's upward
  extension in cmbx5–7).

---

## 6. Axes

### Computer Postmodern (roman)

| Axis | Tag | Faithful anchors | CM parameters driven | Notes |
|---|---|---|---|---|
| Weight | `wght` | 400 = cmr, 700 = cmb | `stem#`, `curve#`, `hair#`, `cap_stem#`, … along the cmr→cmb slopes | Range beyond 400–700 is extrapolation; open item 1 |
| Width | `wdth` | 100 = normal, about 115 = cmbx | `u#`, `width_adj#`, `cap_serif_fit#`, `cap_jut#` | Ratios from cmb10 vs cmbx10, as DigitalKhatt CM does |
| Optical size | `opsz` | 5, 6, 7, 8, 9, 10, 12, 17 (cmr17 is 17.28pt) | Whole parameter files | Piecewise linear through Knuth's sizes; no smoothing |
| Slant | `slnt` | 0; −9.46° = cmsl (slant 1/6) | `slant` | Could extend to −14.04° (slant 1/4) |
| Grade | `GRAD` | 0 = `blacker 0` | `blacker` | Changes stroke weight, not advance widths |
| Contrast | `YOPQ` | default = cmr values | `hair#`, `vair#`, `cap_hair#` (and related thin strokes) | Registered parametric "thin stroke" axis |
| Ascender height | `YTAS` | default = cmr; cmdunh10 | `asc_height#`, `body_height#` | Registered parametric axis (Jon, 2026-12-28) |
| Uppercase height | `YTUC` | default = cmr; cmdunh10 | `cap_height#` | Registered parametric axis |
| Figure height | `YTFI` | default = cmr; cmdunh10 | `fig_height#` | Registered parametric axis |

**Dunhill** (Jon, 2026-12-28): cmdunh10 is cmr10 with only `body_height#`,
`asc_height#`, `cap_height#` and `fig_height#` raised. With the three height
axes it is a named instance of the roman, exact like the other Knuth fonts.

**Concrete** (Jon, 2026-12-28): Knuth's Concrete Roman runs the same
programs with different parameters (lower contrast, heavier hairlines). It is
a named instance of the roman, not a separate file: a point (or an opsz line,
ccr5–ccr10) reached through the axes once `YOPQ` and `GRAD` exist. Whether
every parameter it changes is reachable through the axes is checked in
Phase 4; any that isn't needs its own axis or a masters-only correction.

Bold at sizes other than 10pt: cmbx5–cmbx12 exist only as bold extended.
Derive the non-extended bold by removing the width component with the
cmb10:cmbx10 ratios.

### Computer Postmodern Italic (separate file)

- Programs: the text-italic driver and italic lowercase.
- Anchors: cmti7–cmti12, cmbxti10; cmu10 (unslanted italic) as the upright end
  of its slant axis.
- Linked to the roman through `ital` in the STAT table.

### Computer Postmodern Sans

- Anchors: cmss8–cmss17, cmssi (slant), cmssbx10 (bold extended), cmssdc10
  (demibold condensed), cmssq8 (quotation).

### Computer Postmodern Mono

- Anchors: cmtt8–cmtt12, cmsltt10, cmitt10, cmvtt10 (variable-width
  typewriter, a ready midpoint for a proportional axis), cmtcsc10.
- Knuth made no bold typewriter. A weight axis here is original design work;
  ship without one first.

---

## 7. Phases

Sizes are relative (S, M, L, XL), not calendar estimates.

### Phase 0: foundations (S)

- [x] Create the repo, licenses, `PROVENANCE.md`.
- [x] Vendor the CM sources, pristine (`sources/knuth/`, checksums in
      `sources/knuth.sha256`).
- [x] Generate reference output for all fonts in scope: very high resolution
      METAFONT bitmaps and TFM files (`tools/check/make_reference.py`; 2000
      px/em; cmr5 overflows METAFONT at 3000).
- [x] Spike: run `cmr10` under MetaPost with `mfplain`; list every pen and
      every paint operation the CM programs use (`notes/phase0-spike.md`).
- [x] Measure UPM 1000 vs 2000 against TFM widths; pick one
      (`notes/phase0-upm.md`: 2000 chosen).
- [x] Read DigitalKhatt CM's repo (checked 2026-12-22, commit of 2026-10-31,
      version 0.100): it ships font binaries, a demo and docs only, with no
      generator code. License is OFL 1.1, "Copyright 2026 DigitalKhatt",
      with an AMS portion carrying the reserved name CMBSY7.
- Writing to its author, Amine Anane, moved to Phase 7: tell him once the
  project is complete.

**Done when** the reference set builds in CI and the spike report lists the
pens, paint operations and negative-paint cases. (The workflow,
`.github/workflows/reference.yml`, runs the tests, builds the reference set
and runs the Phase 1 check.)

### Phase 1: outline engine (XL)

Design: `docs/superpowers/specs/2026-12-24-phase1-outline-engine-design.md`.

- [x] Instrumented base that tags each piece when it is painted (operation,
      paint order, ordinal per glyph; `erase` and `unfill` kept apart); log
      format; Python reader.
- [x] Explain Phase 0's open differences before building on the logger:
      cmcsc10's `J` (1.8% of its ink away from edges), cmti10's slivers along
      slanted curves, and cmsl10's `h` (56 px), which feeds the roman slant
      axis. Compare at two resolutions: rounding effects shrink relative to
      the em as resolution grows, logger bugs do not.
- [x] Stroke expansion and curve fitting with fixed segment counts; null pens
      as zero-radius circles; a concave-corner test.
- [x] Negative paint: holes, single-piece trims, and dish serifs as per-piece
      trims along the base edge (section 5).
- [x] Audit the `floor`/`ceiling` sites in the programs in scope.
- [x] Static check: one master at cmr10, against both references (section 8).
- [x] Extend to all of cmr10's glyphs, then to cmb10 and cmr5/cmr17.

**Done when** a–z, A–Z, digits and punctuation at cmr10, cmb10, cmr5 and cmr17
meet both anchor tolerances, with no reference feature missing, and with
identical structure across the four, except `a` in cmb10, whose second
construction arrives in Phase 2. The loose tolerance is met with 23
documented `LOOSE_EXCEPTIONS` (Ruling 26): glyphs whose logged MetaPost
paint is itself more than 6 units from METAFONT's bitmap, each traced to a
pixel constant or a floor on MetaPost's grid
(`notes/phase1-floor-ceiling.md` §4). The Phase 2 constants pass below
removes them.

### Phase 2: designspace (L)

- [x] Axis-to-parameter mapping for `wght`, `wdth`, `opsz`, `slnt`.
- [x] Master placement loop: generate, interpolate, compare with direct
      generation at test points, add masters where error exceeds tolerance,
      prune masters that add nothing.
- [x] Forced-branch overlays: a renamed overlay copy of each flipping
      program with the branch made a parameter, so both constructions exist
      across the whole designspace. Roman: `a` and `7`. The `7`'s branch is
      in cmbase's `arm`, so its copy forces the branch for `7` alone.
- [x] Choose the switch points: `a` on the weight axis; `7` in the bold small
      sizes (weight and optical size). Swap with feature variations.
- [x] Structure-signature scan of the whole designspace, for flips that the
      Knuth instances do not show. Narrowed (Jon, 2026-12-30) to Knuth's
      range plus the four accepted interior points
      (`notes/evidence/phase2/branches.md`); the whole grid moves to Phase 3.
- [x] First variable TTF (four axes), unhinted.
- [x] UPM check: build the same font at 2000 and 1000 and report the glyf,
      gvar and WOFF2 sizes. Keep 2000 unless the cost is large; a lean web
      build could use 1000.
- [x] Decide extrapolation ranges by eye.
- [x] Ruling 26 pass: in the overlay, zero the pixel constants and drop the
      floors (decided 2026-12-25: every "scale" row of
      `notes/phase1-floor-ceiling.md` §2 goes to zero, "keep" rows stay;
      the site list is `PATCHES` in `tools/check/pixel_variants.py`),
      make `change_width` a no-op so that w = charwd again (the advance is
      already the TFM width, Ruling 28, but i, l and dotless i are still
      drawn half a MetaPost pixel off centre), then drop `LOOSE_EXCEPTIONS`.
      The same pass must clear seven out-of-scope cmr5 gaps of the same
      kind: Θ 8.06, dotless j 9.00, ß 8.00, æ 6.32, œ 6.32, dot accent
      8.00, umlaut 8.00 (`notes/phase1-carryover.md` §1).
- [x] Structure scan of the three flagged sites: `cmbase.mf:502`
      (`change_width` parity), `romanu.mf:612`, `romanl.mf:683`
      (`notes/phase1-floor-ceiling.md` §1). The three branches are gone
      (`change_width` a no-op, both floors dropped) and the scan shows no
      change in i, l, dotless i, W or w in Knuth's range.
- [x] Choose each piece's direction across masters: `Contour.reversed` can
      differ between fonts (cmr10 against cmss10 in S, s and $, against
      cmtt10 in L and T; `notes/phase1-carryover.md` §2).
- [x] Crossing strokes: take the union of crossing segments over all
      masters; the NEAR = 1 unit rule keeps Q's segment set by only 0.77
      units in cmb10 (`notes/phase1-carryover.md` §3).
- [x] The cross-master risks of `notes/phase1-carryover.md` §4: knot-snap
      and corner-joint changes along cuts, dish tip jitter, noise-decided
      direction of near-zero-area paths, and the null-pen crossing gate.

- [x] Point budget (`notes/phase2-points.md`): drop joins that are
      zero-length in every master; write segments that are straight in every
      master as lines; choose cubics per segment as the fewest that meet the
      tight tolerance in every master. Re-run the k/m sweep on the result.
      Done but the sweep (44223 → 15020 points, `notes/evidence/phase2/points.md`):
      the k/m sweep moves to Phase 3, where point reduction and per-glyph
      masters change both (`notes/phase3-point-reduction.md`).
- [x] Overlaps: keep them in the variable font with the overlap flags set;
      remove them when static instances are cut (`notes/phase2-points.md`).
      Flags done; overlap removal moves to Phase 3 with the static instances.
- [x] Hold every shipped glyph to the tolerances, not only the 91 names;
      a glyph that fails to build fails the build instead of being left out.
- [x] Evidence: `tools/check/pixel_variants.py` and `pixel_figures.py`
      regenerate `notes/evidence/pixel-constants/`; keep each later study's
      figures the same way.

- [x] Shared-designspace spike: a serif axis on H, n, a, e
      (`notes/phase2-shared-designspace.md`); decide whether the sans
      joins the roman's designspace.

**Done when** the four-axis roman meets both tolerances and stays inside a
WOFF2 size budget you set here. The budget is about 2.5 KB of WOFF2 per
glyph (2026-12-25). The 73-master roman is 7635 B per glyph, 3.1× that:
Jon accepted the overage on 2026-12-29, until per-glyph masters (Phase 3),
since exact anchors win over the budget.

### Phase 3: a real font (L)

- [x] Metrics, kerns and ligatures from the `ligtable` data → `kern`, `liga`.
      Kern and liga from each master's TFM; no f-ligatures in the ligs=1
      region (opsz < 5.5, wght < 550); exact at the 21 anchors (Phase 3a,
      2027-01-01, `notes/evidence/phase3/browser-text/`).
      No kern after f or ff before the straight quotes, as in Knuth (Jon,
      2027-01-01); rulings in `notes/phase3-browser-text-rulings.md`.
- [ ] Precomposed accented Latin with mark anchors placed by TeX's accent rule.
- [ ] Missing glyphs as new CM-idiom programs. cmr10 has no
      `< > | \ { } _`, straight quotes, `€ ð þ Ð Þ`, guillemets, ogonek
      letters and more; some shapes exist in the symbol, math-italic and
      typewriter programs and can be run with roman parameters.
      Done: the straight quotes `'` and `"`, Knuth's romsub/sym programs
      with roman parameters (Phase 3a, 2027-01-01).
- [ ] Reach the Google Fonts Latin Core glyph set.
- [ ] Features: `onum` (old-style digits), `smcp`/`c2sc` (cmcsc10 parameters),
      stylistic sets for `variant_g` and square dots.
- [ ] Per-glyph (sparse) masters: give each glyph only the masters it needs
      (Jon, 2026-12-29). The 73-master roman is 7.6 KB WOFF2 per glyph, 3.1×
      the 2.5 KB budget; accepted until then. Every anchor stays exact, and
      the four interior points in `measure.ACCEPTED_INTERIOR` should come
      back under 80 units.
- [x] Point reduction (`notes/phase3-point-reduction.md`, measured
      2026-12-29): refit runs of cubics, cu2qu tolerance per glyph (at most
      1 unit) in the real build, then drop implied, collinear and coincident
      points; about −27% points and −19% WOFF2 with every anchor passing.
      Keep TrueType (CFF2 fails the anchors). Register the shape changes as
      deviations. Then re-run the k/m sweep (carried over from Phase 2).
      Done (Phase 3b, 2027-01-01): points 22,434 → 15,874 (−29.2%), WOFF2
      1,014,900 → 834,912 B (−17.7%), 0 of 21 anchors and 0 of 112 interior
      points failing (`notes/evidence/phase3/point-reduction/steps.md`).
      The k/m sweep (m = 1 only, Jon's call) is reported and awaits Jon:
      K_MAX 3 saves 0.04% of the sample's points, 2 leaves more rounding
      defects (ampersand, 61 px; no anchor check fails), 5 adds points
      (`notes/evidence/phase3/km-sweep/km-sweep.md`). Rulings in
      `notes/phase3-point-reduction-rulings.md`.
- [ ] Overlap removal for static instances (carried over from Phase 2; the
      variable font keeps its overlaps and flags).
- [ ] Look again at two hidden-master items from Phase 2: the 7 at wght 800,
      wdth 135, opsz 5 lies up to ~200 px from its paint (that glyph is
      swapped for `seven.alt` there; quantize reports it), and the 6 changes
      structure at 800/80/5/−6, outside Knuth's range. Run the whole-grid
      structure scan (`python -m tools.space.branches --scan-all`, ~7 h).
- [ ] `STAT`, named instances for every Knuth font, vertical metrics, naming.

**Done when** FontBakery's universal profile passes and LuaLaTeX side-by-sides
with real CM look right.

### Phase 4: grade and contrast (M)

- [ ] `GRAD` from `blacker`; confirm advance widths do not move.
- [ ] `YOPQ` from the thin-stroke parameters, with limits.
- [ ] Add these as sparse masters; re-check file size.
- [ ] Height axes `YTAS`, `YTUC`, `YTFI` from Knuth's height parameters;
      cmdunh10 as a named instance, exact at its anchor.
- [ ] Concrete (sources vendored 2026-12-28 in `sources/concrete/`): list the parameters
      that differ from cmr, check they are reachable through the axes, and
      add the named instances (exact at their anchors, like Knuth's CM fonts).

**Done when** both axes work across the whole designspace within budget.
**First public pre-release (0.x) fits here.**

### Phase 5: italic (L)

- [ ] Italic programs through the same engine; own designspace.
- [ ] Family linking with the roman; shared vertical metrics.

### Phase 6: sans and mono (L)

- [ ] Sans: serif-less branch of the roman programs; own anchors.
- [ ] Mono: fixed-pitch metrics, `isFixedPitch`, typewriter ligature policy.

### Phase 7: release (M)

- [ ] Reproducible CI build from the `.mf` sources to fonts.
- [ ] Specimen site with live axis sliders and a "Knuth instances" picker.
- [ ] GitHub release 1.0; npm or Fontsource.
- [ ] Write to Amine Anane (DigitalKhatt CM) about the finished project.
- [ ] Google Fonts: checklist in section 9.

### After 1.0

- avar2, so `wght` and `opsz` drive hidden parametric axes with fewer masters
  (shipped in Firefox and Safari; Chrome's intent to ship dates from March
  2026).
- Math companion with a MATH table (cmmi, cmsy, cmex).
- Greek and Cyrillic (not in Knuth's sources).
- CFF2 build and a CTAN package.

---

## 8. Validation

| Check | Against | When |
|---|---|---|
| Outline distance at anchors, tight | Rasterised MetaPost geometry (ideal shapes, same program) | Every build |
| Outline distance at anchors, loose | METAFONT high-resolution reference (grid-rounded; independent cross-check) | Every build |
| No reference feature vanishes (dish, notch, counter) | Both references | Every build |
| Outline distance off-anchor | Direct generation with the same parameters | Master placement, nightly |
| Advance widths, kerns, ligatures | TFM files | Every build |
| Structure signatures | Previous build | Every build |
| Kinks and reversals along axes | Sampled instances | Nightly |
| Text layout | LuaLaTeX with real CM vs HarfBuzz with the TTF | Before releases |
| FontBakery (universal, then googlefonts) | — | Before releases |
| WOFF2 size | Budget from Phase 2 | Every build |
| Visual regressions | diffenator2 against the last release | Before releases |

---

## 9. Google Fonts checklist

Requirements to design for from the start:

- [ ] OFL 1.1, no Reserved Font Name.
- [ ] TTF binaries; variable font unhinted with the standard fixes.
- [ ] Google Fonts Latin Core glyph set at minimum.
- [ ] Upstream repo in their preferred structure, with complete sources.
- [ ] FontBakery `googlefonts` profile passing.
- [ ] Family name unique on namecheck.fontdata.com. "Computer Postmodern" is
      not checked yet (renamed 2026-12-30; the old name, "Almost Modern", had
      no exact match on 2026-12-22); check before submitting.
- [ ] Only axes from their axis registry in the submitted build; file names in
      their axis-ordering convention.
- [ ] Contributor License Agreement signed.

Approach:

- Submit **roman and italic first**, with a restrained axis set.
- Open the "Add font" issue, using their template, once a working prototype
  exists, to get a signal before doing Google-specific polish.
- Expect a queue. Acceptance of outside submissions is at their discretion,
  and some requests wait a long time.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| Negative paint and branch flips break compatibility | Enumerated in Phase 0; per-piece trims; forced-branch overlays and feature variations |
| FontBakery outline warnings in Google's review: overlapping contours and zero-length segments, both by-products of compatibility by construction | Set the overlap flag on glyphs that need it; avoid zero-length segments where structure allows and count them in CI; explain the rest in the submission |
| File size with six axes | Sparse masters, pruning, budget in CI; avar2 later. Data point: DigitalKhatt CM, with three axes and 534 glyphs, is 1.3 MB as TTF and 544 KB as WOFF2. Consider a lean web build (fewer axes) next to a full build. |
| Ugly shapes where Knuth never drew | Clamp ranges; mark extrapolated regions as experimental |
| Thin default disappoints on screens | Faithful by decision; presets in "later tuning" |
| Rounding error against TFM | UPM 2000, decided in Phase 0 |
| Google Fonts never answers | GitHub and npm release do not depend on it |
| New glyphs look foreign | Write them in the CM idiom; review against Latin Modern by eye, without copying |

---

## 11. Prior art to study

| Project | What to take from it |
|---|---|
| DigitalKhatt CM Text (github.com/DigitalKhatt/digitalkhatt-cm) | Same goal with three axes; README documents envelopes, compatible pieces, joint quadratic conversion and validation numbers. Fonts only, no build code published; OFL 1.1 |
| mf2ff (github.com/mf2vec-dev/mf2ff) | Redirecting METAFONT's geometry to a font tool without bitmap tracing |
| mf2pt1 | Redefining plain METAFONT commands; why arbitrary programs need adapting |
| MetaType1 / Latin Modern | Pen-free, outline-only reformulation of CM |
| mftrace, CM-Super | Bitmap tracing; what to avoid |
| S. Thottingal, "Parametric type design in the era of variable and color fonts" (arXiv 2502.07386) | MetaPost → SVG → UFO → fontmake build chain |
| Roboto Flex, Amstelvar | User axes over parametric axes; avar2 (googlefonts.github.io/how2avar2) |
| New Computer Modern Book, MLModern | Precedents for a darker CM, for the later-tuning stage |
| Knuth, *Computer Modern Typefaces* (Computers & Typesetting, vol. E) | The annotated source of every program and parameter |
| Google Fonts Guide (googlefonts.github.io/gf-guide) | Submission and production requirements |
