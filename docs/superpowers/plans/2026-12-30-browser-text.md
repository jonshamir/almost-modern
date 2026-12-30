# Phase 3a: English prose in a browser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A browser sets English prose in Computer Postmodern at any point of
the four axes with Knuth's kerns, the five f-ligatures (none at cmr5) and
real straight quotes, exact against Knuth's TFMs at the 21 anchors.

**Architecture:**
- **Kerning.** Each master's kerns come from the TFM that its own MetaPost
  run already writes. They go into the master's UFO `kerning`, and ufo2ft
  builds the variable `GPOS`. A post-pass (`exact_kerning`) then rewrites the
  kern deltas with `advance_deltas`, as `exact_variations` does for HVAR.
- **Ligatures.** `liga` is built from the f-ligatures in the default
  master's ligtable, as a feature file in every UFO. A post-pass
  (`add_liga_off`) adds GSUB FeatureVariations records that turn `liga` off
  in the cmr5 region, merged with varLib's `rvrn` records. Only the first
  matching record applies, so the records are split by hand.
- **Quotes.** A generated overlay file, `cpmquote.mf`, holds Knuth's two
  straight-quote programs at codes 128 and 129. `cpmroman.mf` inputs it when
  `ligs>1`. The METAFONT reference runs Knuth's own `romsub.mf` at `ligs=0`
  in a second, small run.
- **Checks.** Three checks:
  - `measure_point` checks kerns and ligatures at the anchors (fontTools
    instancer, like the advances);
  - `tools/check/shaping.py` compares HarfBuzz's setting of a fixed English
    text with TeX's TFM setting;
  - `tools/check/browser_text.py` writes the browser specimen next to TeX's
    output.

**Tech Stack:** Python 3.12+, MetaPost/METAFONT/TeX (TeX Live), fontTools
4.69.1 (tfmLib, varLib.featureVars internals, varStore, otlLib.builder,
varLib.instancer), ufo2ft 3.11.0 (variable features, KernFeatureWriter),
ufoLib2, uharfbuzz (≥0.40; moved from the `evidence` extra to `dev`; it
touches no font bytes, so it is not pinned), dvipng, headless Google Chrome
(the specimen screenshot).

**Spec:** `docs/superpowers/specs/2026-12-30-browser-text-design.md`
(approved 2026-12-30). Parent: `PLAN.md` Phase 3. Runs beside
`2026-12-30-point-reduction-design.md`, on its own branch. The two collide
only on `masters.json`'s hashes, which are re-recorded at merge.

## Rulings made in this plan (for Jon)

1. **cmbx5 keeps its ligatures.** The spec says "kerns of every master at
   opsz 5 from the `ligs=1` table" and "`liga` off below opsz 5.5". But
   Knuth's cmbx5 is `ligs=2` (`sources/knuth/cmbx5.mf`: `ligs:=2`; its TFM
   has ff, fi, fl and the kerns after f). Applying the spec literally would
   put an anchor off Knuth, against Goals 1 and 5. The `ligs=1` region is
   therefore **opsz < 5.5 and wght < 550**: halfway between cmr5 and cmr6 on
   opsz (the spec's boundary), and halfway between cmr5 (400) and cmbx5
   (700) on wght. It is defined once, as `ligs_at` (Task 3).
2. **Kerns come from the master's own MetaPost TFM**, the run whose `charwd`
   gives the advances today (`engine.build_outline`: `advance = ch.wd`), not
   from METAFONT's `ref.tfm`. The spec's parenthesis says the advances come
   from `ref.tfm`; in the code, `ref.tfm` only checks them. Every master
   already has this TFM in `build/cache/<key>/cpm_<key>.tfm`. METAFONT was
   never run at the corner masters. The kern formulas are sharp
   (`k#`, `itc#`, `2u#`), so the zeroed pixel constants cannot touch them.
   During planning, the cached MetaPost TFM at cmr10 matched all 181 of
   `reference/cmr10/cmr10.tfm`'s kerns exactly. Task 3's test holds every
   anchor to it.
3. **The double quote's pixel constant goes to zero.** `sym.mf:412` has
   `x3-x1=spread+2`. The "+2" is in device pixels: 8 units at cmr10 under
   MetaPost. Ruling 26 applies, so the overlay copy has `spread+0`. The
   METAFONT reference runs Knuth's own file (+2, 2 units at 2000 px/em),
   inside the loose 6.
4. **The quotes are input only when `ligs>1`.** At `ligs<=1`, `romsub.mf`
   already draws Knuth's single quote at code 13; with ours as well, the
   glyph name `quotesingle` would appear twice. Only phase1's cmr5 check runs
   `ligs=1`; the variable font is `ligs=2` everywhere.
5. **HarfBuzz and fontTools may round differently.** This was found while
   planning. On `build/place/fixed-73.ttf` (the Phase 2 font, wdth 90–125),
   HarfBuzz's advance is one unit above fontTools' instancer (which matches
   round(TFM)) for 10 glyphs at cmbx6, cmbx10, cmbx12 and cmbxsl10. The
   cause: HarfBuzz normalizes the wdth coordinate of 115 to 9831/16384
   (OpenType's 16.16 fixed-point method), where fontTools has
   0.6 × 16384 = 9830.4. The Phase 2 exactness is fontTools'; a browser can
   be a unit off. Task 2 measures this on the committed font. If it finds
   mismatches, Jon decides before the final build (Task 12). The kerns use
   the same model as the advances (`advance_deltas` over `master_model`), so
   one decision covers both.

## Global Constraints

- Knuth's files under `sources/knuth/` are never edited. No `cm*` (or `am*`) names in `sources/overlay/`. New overlay files are `cpm*`-named and generated by `tools/space/overlay.py` (`python -m tools.space.overlay`), never hand-edited.
- UPM 2000. Anchors exact: tight 2 units (`TIGHT_UNITS`), loose 6 (`LOOSE_UNITS`) or `ref_loose`+2 (`loose_limit`). No feature vanishes. Interior: 80 units (`INTERP_UNITS`), with `measure.ACCEPTED_INTERIOR`.
- At every one of the 21 anchors: each kern pair equals Knuth's TFM kern rounded to font units, exactly, and each advance equals its rounded TFM width (Ruling 28).
- Kern pairs: every pair Knuth's TFM kerns between two glyphs the font maps or forms (f-ligatures included). Pairs on the Polish cross (code 32, `polishcross`) are left out. `a.alt` and `seven.alt` take the kerns of `a` and `seven`.
- `liga`: ff, fi, fl, ffi, ffl only, applied by default. No TeX ASCII ligatures (`--`, `---`, ` `` `, `''`, `` !` ``, `` ?` ``). The ligature glyphs stay in the font at every size.
- The `ligs=1` region (ruling 1): opsz < 5.5 and wght < 550. There `liga` is off and the masters' kerns have no kerns after f or ff.
- `'` (U+0027) and `"` (U+0022) are Knuth's straight-quote programs (`romsub.mf:18`, `sym.mf:406`), with roman parameters. They are never mapped to the curly glyphs.
- The word space stays at 500 units (1/4 em; Jon, 2026-12-28, kept 2026-12-30).
- Every existing glyph's outline and variation data (glyf, gvar, hmtx, HVAR) stays byte-identical.
- The quotes are additions: they go in `tools/space/deviations.py` `ADDITIONS`, and `notes/deviations.md` is regenerated by `python -m tools.space.deviations`, never hand-edited.
- Every figure or measurement shown to Jon comes from a committed script and is written under `notes/evidence/phase3/<study>/`; this plan's study is `browser-text`. Send visuals to Jon as soon as they exist. Dated plans and existing `notes/` files are historical records: don't rewrite them.
- The Mac build is the source of truth. Re-record the hashes in `masters.json` with `python -m tools.space.place --build-only --record`. A cold full build takes 1.5–3 h: only Task 12 builds the full font. Everywhere else use narrow, cached or per-glyph checks, and run long checks only when needed (Jon). Parallel work goes through `tools/space/pool.py`. Run the plan in the checkout whose `build/cache` is warm; a fresh worktree starts cold.
- Pinned packages (`variable.PINNED`) don't change. `exact_kerning` uses fontTools internals, so it calls `check_pinned()`.
- Tests: pytest. TeX-dependent tests are marked `tex` (`-m "not tex"` is the fast set). Tests that need HarfBuzz call `pytest.importorskip("uharfbuzz")`.
- Commits: organized, one per task, each message ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (`git commit -m "<subject>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`).

## Review Focus

1. **A browser rounds an anchor's advance or kern one unit away from fontTools** (ruling 5). A reasonable person expects TeX's widths in Chrome. Pinned by `test_spec_normalization_is_harfbuzzs` and the stop condition (Task 2), and by `compare_anchor` at all 21 anchors (Tasks 9, 12).
2. **A location inside both an `a.alt` box and the `ligs=1` box** (e.g. wght 520, opsz 5). Only the first matching FeatureVariations record applies, so `a` must become `a.alt` *and* `liga` must stay off. Pinned by `test_alt_a_and_no_ligatures_together` (Task 6).
3. **"office", "affluent".** The longest ligature must win: f f i → f_f_i, not f_f + i. Pinned by `test_liga_fea_puts_three_letter_ligatures_first` (Task 4) and `test_office_forms_ffi` (Task 6).
4. **Kerns on a glyph that `rvrn` swapped.** At cmb10, "av" is shaped with `a.alt` and must get Knuth's (a, v) kern. Pinned by `test_alt_a_keeps_the_kerns_of_a` (Task 6).
5. **f or ff before a typed straight quote** ("chief's", "off"). Knuth has no such kern (his roman has no straight quote), so the f's ear may meet the quote. Jon must see it. Pinned by `test_specimen_shows_f_before_straight_quotes` (Task 10).

---

## File Structure

| File | Responsibility |
|---|---|
| `tools/space/axes.py` (modify) | `LIGS1_OPSZ`, `LIGS1_WGHT`, `ligs_at(loc)` |
| `tools/space/generate.py` (modify) | `tfm_at(loc, forced)`; `reference_of` adds Knuth's quotes from a `ligs=0` `romsub` run |
| `tools/space/params.py` (modify) | `quote_driver_text(p, omit)` |
| `tools/space/overlay.py` (modify) | generated `sources/overlay/cpmquote.mf`; hook at `roman.mf:25` |
| `tools/build/glyphs.py` (modify) | "Straight double quotes" → U+0022 |
| `tools/build/kerning.py` (new) | TFM kerns by glyph name, the `ligs=1` rows, alternates, union, `exact_kerning`, `font_kerning` |
| `tools/build/liga.py` (new) | f-ligature sequences from a TFM, `liga` feature text, the `ligs=1` FeatureVariations records, `font_ligatures` |
| `tools/space/masters.py` (modify) | `Master.kerning`, `Master.ligatures`, filled by `masters_at` |
| `tools/build/ufo.py` (modify) | `write_ufo(..., kerning=, features=)` |
| `tools/build/variable.py` (modify) | union of kerning, the `liga` feature in every UFO, the two post-passes in `compile_designspace` |
| `tools/space/measure.py` (modify) | `text_failures` at anchors, inside `measure_point` |
| `tools/space/deviations.py` (modify) | `ADDITIONS`: `straight-quotes` |
| `tools/check/shaper_rounding.py` (new) | HarfBuzz against fontTools advances at the anchors (ruling 5) |
| `tools/check/shaping.py` (new) | `hb_setting`, `TEXT`, TeX's TFM setting, per-anchor comparison, evidence |
| `tools/check/browser_text.py` (new) | browser specimen HTML, TeX PNGs, Chrome screenshot |
| `tools/check/same_glyphs.py` (new) | per-glyph glyf/gvar/hmtx/HVAR comparison of two fonts |
| `pyproject.toml` (modify) | `uharfbuzz>=0.40` into `dev` |
| `PROVENANCE.md`, `PLAN.md` (modify) | the quotes' origin; Phase 3 status |
| `notes/evidence/phase3/browser-text/` | shaper-rounding.md, shaping.md, same-glyphs.md, specimen.html/png, tex-*.png |

Dependencies: Tasks 2, 3, 4, 5, 7 and 11 are independent. Task 6 needs 3–5.
Task 8 needs 3 and 6. Task 9 needs 3, 4 and 6. Task 10 needs 9. Task 12
needs all the others.

---

### Task 1: Commit the spec and the cmr5 evidence on a new branch

**Files:**
- Commit: `docs/superpowers/specs/2026-12-30-browser-text-design.md`, `docs/superpowers/plans/2026-12-30-browser-text.md`, `tools/check/cmr5_ligs.py`, `notes/evidence/phase3/cmr5-ligs/cmr5-ligs.md`, `notes/evidence/phase3/cmr5-ligs/cmr5-ligs.png`

- [ ] **Step 1: Branch from main** (after the rename commit has landed). Run: `git -C /Users/jonshamir/Documents/Projects/AlmostModern/computer-postmodern worktree add .claude/worktrees/browser-text -b phase3-browser-text main`. Expected: `git log -1` is the rename commit.
- [ ] **Step 2: Check the script imports.** Run: `.venv/bin/python -c "import tools.check.cmr5_ligs"`. Expected: no output. Don't re-run the script: its evidence is already the one the spec cites.
- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-12-30-browser-text-design.md docs/superpowers/plans/2026-12-30-browser-text.md \
  tools/check/cmr5_ligs.py notes/evidence/phase3/cmr5-ligs/
git commit -m "Phase 3a spec and plan: browser text; cmr5 ligature evidence" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: HarfBuzz against fontTools at the anchors (measurement, ruling 5)

**Files:**
- Create: `tools/check/shaper_rounding.py`; output `notes/evidence/phase3/browser-text/shaper-rounding.md`
- Modify: `pyproject.toml` (`dev = ["pytest>=8", "uharfbuzz>=0.40"]`)
- Test: `tests/test_shaper_rounding.py`

**Interfaces:**
- Consumes: `ANCHORS`, `fvar_location`, `instance` (measure), `chars_at`, `glyph_identity`, `reference_widths` (compare).
- Produces:
  - `spec_normalized(value: float, axis: tuple[float, float, float]) -> int`: OpenType's normalization of a user coordinate, `axis` = (min, default, max), result in F2Dot14 units (−16384..16384).
  - `@dataclass Mismatch: anchor: str; glyph: str; harfbuzz: int; fonttools: int; tfm: int`.
  - `advance_mismatches(ttf: Path) -> tuple[list[Mismatch], dict[str, tuple[tuple[int, ...], tuple[float, ...]]]]`: the mismatches, and per anchor (HarfBuzz's normalized coordinates × 16384, fontTools' unrounded normalized × 16384).
  - CLI: `python -m tools.check.shaper_rounding [--ttf PATH]` (default: the committed font, `tests/test_variable.committed_ttf()`'s search, moved into this module as `committed_ttf() -> Path | None`). Writes the evidence. Exits 0 either way: this is a measurement.

- [ ] **Step 1: Write the failing tests**

```python
def test_spec_normalization_known_values():
    assert spec_normalized(115, (90, 100, 125)) == 9831   # HarfBuzz on fixed-73.ttf (planning)
    assert spec_normalized(100, (80, 100, 135)) == 0
    assert spec_normalized(5, (5, 10, 24)) == -16384 and spec_normalized(24, (5, 10, 24)) == 16384

@pytest.mark.tex
def test_spec_normalization_is_harfbuzzs():
    hb = pytest.importorskip("uharfbuzz")
    ttf = committed_ttf()
    if ttf is None:
        pytest.skip("needs the committed font: python -m tools.space.place --build-only")
    face = hb.Face(hb.Blob.from_file_path(str(ttf)))
    axes = [(a.minValue, a.defaultValue, a.maxValue) for a in TTFont(ttf)["fvar"].axes]
    for loc in ANCHORS.values():
        at = fvar_location(loc)
        font = hb.Font(face)
        font.set_variations(vars(at))
        got = [round(c * 16384) for c in font.get_var_coords_normalized()]
        assert got == [spec_normalized(getattr(at, t), ax) for t, ax in zip(TAGS, axes)], loc
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_shaper_rounding.py -v`. Expected: ImportError.
- [ ] **Step 3: Implement.**
  - `spec_normalized`: follow OpenType's "Coordinate scales and normalization": the value and the axis triple in 16.16 fixed; (v − default) divided by (default − min) or (max − default), rounded to 16.16; then F2Dot14 as `(n + 2) >> 2` (arithmetic shift). If the HarfBuzz test disagrees, HarfBuzz is the authority: match it and say so in the docstring.
  - `advance_mismatches`, per anchor:
    - HarfBuzz's `get_glyph_h_advance(gid)` at `fvar_location`;
    - fontTools' advance from `measure.instance` (rvrn applied);
    - the TFM width from `reference_widths(font)`, by code, named through `chars_at(ANCHORS[font])`.
    - A glyph is a mismatch when HarfBuzz ≠ round(TFM).
    - Anchors run in the pool, one per job.
  - Evidence: one table row per anchor (coordinates both ways, mismatch count), then a list of the mismatches, with the command in the first line.
- [ ] **Step 4: Run the tests.** Run: `.venv/bin/pytest tests/test_shaper_rounding.py -v -m "tex or not tex"`. Expected: PASS. This needs the committed font from the build now running in this checkout; until it exists, the second test is skipped.
- [ ] **Step 5: Measure.** Run: `.venv/bin/python -m tools.check.shaper_rounding`. Expected: it writes `notes/evidence/phase3/browser-text/shaper-rounding.md`.
  - **Stop condition:** if any mismatch is listed, send the note to Jon with the choice:
    - (a) keep fontTools' arithmetic: browsers are a unit off on those glyphs, and on any kerns that fall the same way;
    - (b) compute every delta at OpenType's normalized coordinates (`master_scalars` in `tools/build/quantize.py`). That changes HVAR and gvar of existing glyphs, which the anti-goal forbids, so it needs his yes; it would be its own plan.

    Tasks 3–11 don't depend on his answer. Task 12 waits for it.
- [ ] **Step 6: Commit.** `git add tools/check/shaper_rounding.py tests/test_shaper_rounding.py pyproject.toml notes/evidence/phase3/browser-text/shaper-rounding.md` and commit as "Shaper rounding: HarfBuzz against fontTools advances at the anchors" with the trailer.

---

### Task 3: Kern pairs from each master's TFM, and the `ligs=1` region

**Files:**
- Modify: `tools/space/axes.py`, `tools/space/generate.py`
- Create: `tools/build/kerning.py` (the data half; Task 5 adds `exact_kerning`)
- Test: `tests/test_axes.py`, `tests/test_generate.py`, `tests/test_kerning.py` (new)

**Interfaces:**
- Consumes: `chars_at`, `cache_key`, `CACHE` (generate); `glyph_identity`, `alternate_name` (glyphs); `BRANCHES`; `REFERENCE` (make_reference).
- Produces:
  - `axes.LIGS1_OPSZ = 5.5`, `axes.LIGS1_WGHT = 550.0`; `axes.ligs_at(loc: Location) -> int`: 1 if `loc.opsz < LIGS1_OPSZ and loc.wght < LIGS1_WGHT`, else 2. `params_at` keeps `ligs = 2`: the glyph set is the same everywhere.
  - `generate.tfm_at(loc: Location, forced: dict[str, int] | None = None) -> Path`: the TFM MetaPost wrote in `chars_at(loc, forced)`'s run, `CACHE/<key>/cpm_<key>.tfm`; it runs `chars_at` first. `chars_at` raises `GenerationError(f"{loc}: no TFM")` when MetaPost wrote none, and does not cache that run.
  - In `tools/build/kerning.py`:
    - `Pair = tuple[str, str]`;
    - `ROMLIG_LEFT = ("f", "f_f")`: the glyphs whose kerns are in `romlig.mf:10-13`, absent with `ligs=1`;
    - `kern_units(em: float) -> int`: `round(em * UPM)`;
    - `font_names(chars: dict[int, Char]) -> dict[int, str]`: glyph names by code, without glyphs that have no code point (the Polish cross);
    - `tfm_kerning(tfm: Path, names: dict[int, str]) -> dict[Pair, int]`: the TFM's kerns between named codes, in units;
    - `ligs1(kerning: dict[Pair, int]) -> dict[Pair, int]`: without the pairs whose left glyph is in `ROMLIG_LEFT`;
    - `with_alternates(kerning: dict[Pair, int]) -> dict[Pair, int]`: plus a copy of every pair with `a` or `seven` on either side, under `a.alt` or `seven.alt`;
    - `master_kerning(loc: Location, chars: dict[int, Char], tfm: Path) -> dict[Pair, int]`: `tfm_kerning`, then `ligs1` if `ligs_at(loc) == 1`, then `with_alternates`;
    - `knuth_tfm(font: str) -> Path`: `REFERENCE/<font>/<font>.tfm`;
    - `knuth_kerning(font: str, names: dict[int, str]) -> dict[Pair, int]`: `tfm_kerning(knuth_tfm(font), names)`. For a `ligs=1` font it raises `ValueError` if a kern touches a code `romsub` reuses (`0o13`–`0o17`, `0o74`, `0o76`): those codes are other glyphs there than in `names`.
    - `kerning_union(kernings: list[dict[Pair, int]]) -> list[dict[Pair, int]]`: every dict with the union of their pairs, 0 where one had none.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_axes.py
@pytest.mark.parametrize("font", list(ANCHORS))
def test_ligs_at_is_knuths(font):
    assert ligs_at(ANCHORS[font]) == read_params(font).values["ligs"]

def test_ligs1_region():
    assert ligs_at(Location(400, 100, 5.4, 0)) == 1 and ligs_at(Location(540, 135, 5, -12)) == 1
    assert ligs_at(Location(400, 100, 5.6, 0)) == 2 and ligs_at(Location(560, 80, 5, 0)) == 2

# tests/test_kerning.py
def test_ligs1_drops_the_romlig_rows():
    k = {("f", "parenright"): 176, ("f_f", "exclam"): 176, ("A", "V"): -111}
    assert ligs1(k) == {("A", "V"): -111}

def test_with_alternates():
    k = {("a", "v"): -28, ("y", "a"): -28, ("A", "V"): -111}
    assert with_alternates(k) == {**k, ("a.alt", "v"): -28, ("y", "a.alt"): -28}

def test_kerning_union_fills_zeros():
    assert kerning_union([{("A", "V"): -1}, {("f", "parenright"): 3}]) == [
        {("A", "V"): -1, ("f", "parenright"): 0}, {("A", "V"): 0, ("f", "parenright"): 3}]

def test_tfm_kerning_leaves_out_unnamed_codes():   # reference/cmr10 (skip if absent)
    names = {c: chr(c) for c in range(65, 91)}         # A-Z only
    k = tfm_kerning(knuth_tfm("cmr10"), names)
    assert ("A", "V") in k and all(len(a) == len(b) == 1 for a, b in k)

@pytest.mark.tex
@pytest.mark.parametrize("font", list(ANCHORS))
def test_master_kerning_at_each_anchor_is_knuths(font):
    loc = ANCHORS[font]
    chars = chars_at(loc)
    want = knuth_kerning(font, font_names(chars))
    assert master_kerning(loc, chars, tfm_at(loc)) == with_alternates(want)
    assert len(want) == (169 if font == "cmr5" else 179)  # the TFM's 171/181 less the Polish cross's 2
    assert (("f", "parenright") in want) == (font != "cmr5")

# tests/test_generate.py
@pytest.mark.tex
def test_tfm_at_is_the_overlay_runs_own():
    path = tfm_at(DEFAULT)
    assert path.parent == CACHE / path.stem.removeprefix("cpm_") and path.exists()
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_axes.py tests/test_kerning.py tests/test_generate.py -v -k "ligs or kerning or tfm_at"`. Expected: ImportError.
- [ ] **Step 3: Implement** the Interfaces above. In `chars_at`, the TFM check goes before `chars.pkl` is written, so a run without a TFM leaves no marker. The kern tests need MetaPost at all 21 anchors: about 21 short runs, cached afterwards.
- [ ] **Step 4: Run the tests.** Same command with `-m "tex or not tex"`. Expected: PASS. If an anchor's MetaPost kern differs from Knuth's, stop and report: ruling 2 rests on their equality.
- [ ] **Step 5: Commit** ("Kerning data: each master's TFM kerns by name; the ligs=1 region", trailer).

---

### Task 4: The `liga` feature and the `ligs=1` FeatureVariations records

**Files:**
- Create: `tools/build/liga.py`
- Test: `tests/test_liga.py`

**Interfaces:**
- Consumes: `LIGS1_OPSZ`, `LIGS1_WGHT`, `AXES` (axes); `knuth_tfm` (kerning, for tests).
- Produces:
  - `F_LIGATURES = ("f_f", "f_i", "f_l", "f_f_i", "f_f_l")`.
  - `tfm_ligatures(tfm: Path, names: dict[int, str]) -> dict[tuple[str, ...], str]`: the TFM's `=:` ligatures whose result is in `F_LIGATURES`, chains expanded (with (f, f) → f_f and (f_f, i) → f_f_i, the sequence (f, f, i) → f_f_i). Others (the ASCII ones) are dropped.
  - `liga_fea(ligatures: dict[tuple[str, ...], str]) -> str`: `languagesystem DFLT dflt;`, `languagesystem latn dflt;`, then `feature liga { sub ... by ...; } liga;` with longer sequences first.
  - `Region = dict[str, tuple[float, float]]` (axis tag → normalized min, max; an absent axis is unconstrained).
  - `LIGS1_BOX: Region` in user coordinates: `{"opsz": (AXES["opsz"][0], LIGS1_OPSZ), "wght": (AXES["wght"][0], LIGS1_WGHT)}`.
  - `split_for_box(records: list[tuple[Region, object]], box: Region) -> list[tuple[Region, object, bool]]`: in order:
    1. each record's intersection with `box` (skipped if empty), flagged True;
    2. every record unchanged, flagged False;
    3. `box` alone with payload None, flagged True.

    First match wins in this list exactly as in the records, and every location in `box` gets the flag.
  - `add_liga_off(vf: TTFont, box: Region = LIGS1_BOX) -> None`:
    - normalizes `box` with the fvar axes (no avar);
    - turns GSUB's FeatureVariationRecords into (Region, substitution records);
    - writes `split_for_box`'s list back as records; a True one also substitutes every `liga` FeatureRecord with a Feature of no lookups (substitution records sorted by FeatureIndex);
    - does nothing if GSUB has no `liga`.
  - `font_ligatures(font: TTFont) -> dict[tuple[str, ...], str]`: the ligature substitutions of the `liga` lookups as they stand (after instancing: the matching record's).

- [ ] **Step 1: Write the failing tests**

```python
NAMES = {0o13: "f_f", 0o14: "f_i", 0o15: "f_l", 0o16: "f_f_i", 0o17: "f_f_l",
         ord("f"): "f", ord("i"): "i", ord("l"): "l"}
FIVE = {("f", "f"): "f_f", ("f", "i"): "f_i", ("f", "l"): "f_l",
        ("f", "f", "i"): "f_f_i", ("f", "f", "l"): "f_f_l"}

def test_tfm_ligatures_are_the_five():
    assert tfm_ligatures(knuth_tfm("cmr10"), NAMES) == FIVE
    assert tfm_ligatures(knuth_tfm("cmbx5"), NAMES) == FIVE

def test_cmr5_has_none():
    assert tfm_ligatures(knuth_tfm("cmr5"), NAMES) == {}

def test_liga_fea_puts_three_letter_ligatures_first():
    lines = [l.strip() for l in liga_fea(FIVE).splitlines()]
    assert lines.index("sub f f i by f_f_i;") < lines.index("sub f f by f_f;")
    assert lines.index("sub f f l by f_f_l;") < lines.index("sub f f by f_f;")
    assert sum(l.startswith("sub ") for l in lines) == 5 and "feature liga {" in lines

def test_split_for_box():
    box = {"opsz": (-1.0, -0.9), "wght": (-1.0, 0.5)}
    r1, r2 = {"wght": (0.3, 1.0)}, {"wght": (0.6, 1.0), "opsz": (-1.0, -0.5)}
    assert split_for_box([(r1, "a"), (r2, "a7")], box) == [
        ({"wght": (0.3, 0.5), "opsz": (-1.0, -0.9)}, "a", True),
        (r1, "a", False), (r2, "a7", False), (box, None, True)]
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_liga.py -v`. Expected: ImportError.
- [ ] **Step 3: Implement.** Build the records with `fontTools.varLib.featureVars` (`buildConditionTable`, `buildFeatureVariationRecord`, `buildFeatureTableSubstitutionRecord`, `buildFeatureVariations`), keeping `FeatureVariations.Version` 0x00010000. `add_liga_off` is tested end to end in Task 6.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** ("liga: the f-ligatures from the ligtable; off in the ligs=1 region", trailer).

---

### Task 5: Kerns exact at every master

**Files:**
- Modify: `tools/build/kerning.py`
- Test: `tests/test_variable.py`

**Interfaces:**
- Consumes: `advance_deltas`, `master_model`, `variation_model` (quantize); `check_pinned` (variable).
- Produces:
  - `exact_kerning(vf: TTFont, kerning: list[dict[Pair, int]], model, supports) -> None`. `kerning` is each master's UFO kerning, in the sources' order; `model` and `supports` are as `exact_variations` takes them. In place:
    1. walk every PairPos lookup of GPOS (type 2, or 9 wrapping 2; `ValueError` naming the lookup for a format-2 subtable);
    2. for each pair record whose (first, second) is a kerning pair, compute `advance_deltas([k[pair] for k in kerning], model)`;
    3. set `Value1.XAdvance` to the default delta, and `Value1.XAdvDevice` to a VariationIndex device into a new GDEF VarStore built with `OnlineVarStoreBuilder(axis tags)`, `setSupports(supports)`, `storeDeltas(deltas, round=noRound)`; None when every other delta is 0;
    4. set `ValueFormat1 |= 0x0080` on a subtable where any record has a device;
    5. `optimize()` the store and remap the devices;
    6. raise `ValueError` if some other GPOS value has a device, or a record's pair isn't in `kerning`.
  - `font_kerning(font: TTFont) -> dict[Pair, int]`: `Value1.XAdvance` of every PairPos format-1 record, as it stands (the default, or after instancing). The first lookup that holds a pair wins.

- [ ] **Step 1: Write the failing tests.** Use a helper `_kern_font(tmp_path, kerns)`, built like `_half_font`: two square glyphs `g`, `h` per `HALF_LOCS` master, `font.kerning[("g", "h")] = kerns[i]`, `compile_designspace(..., chars=NO_PAINT)`.

```python
def test_an_interior_master_kern_is_exact_on_a_half(tmp_path):
    """At the interior master the base is -20.5 (the wght master's -21,
    weighed 0.5): varLib's rounded delta, otRound(0.5) = 1, would give -19."""
    ttf, _, _ = _kern_font(tmp_path, [-20, -21, -20, -20])
    got = [font_kerning(instantiateVariableFont(TTFont(ttf), vars(loc)))[("g", "h")] for loc in HALF_LOCS]
    assert got == [-20, -21, -20, -20]

def test_without_exact_kerning_the_half_misses(tmp_path, monkeypatch):
    monkeypatch.setattr(variable, "exact_kerning", lambda *a, **k: None)
    ttf, _, _ = _kern_font(tmp_path, [-20, -21, -20, -20])
    assert font_kerning(instantiateVariableFont(TTFont(ttf), vars(HALF_LOCS[3])))[("g", "h")] != -20
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_variable.py -v -k kern`. Expected: FAIL (ImportError, or −19 at the interior master).
- [ ] **Step 3: Implement `exact_kerning` and `font_kerning`, and call `exact_kerning` in `compile_designspace`** right after `exact_variations`, with `[dict(f.kerning) for f in fonts]`. Skip the call when GPOS is absent. The second test documents that the post-pass has teeth. If it passes without the post-pass (varLib's rounding happened to agree), change the values until it fails without the post-pass.
- [ ] **Step 4: Run the tests.** Expected: PASS. Also run `.venv/bin/pytest tests/test_variable.py -v -m "not tex"` to check the other synthetic fonts.
- [ ] **Step 5: Commit** ("Kerning: deltas exact at every master, as the advances", trailer).

---

### Task 6: Kerning and `liga` in the build

**Files:**
- Modify: `tools/space/masters.py`, `tools/build/ufo.py`, `tools/build/variable.py`
- Create: `tools/check/shaping.py` (only `hb_setting`; Task 9 adds the rest)
- Test: `tests/test_ufo.py`, `tests/test_variable.py`

**Interfaces:**
- Consumes: Tasks 3–5.
- Produces:
  - `Master.kerning: dict[Pair, int] = field(default_factory=dict)` and `Master.ligatures: dict[tuple[str, ...], str] = field(default_factory=dict)`. `masters_at` fills them from `tfm_at(loc, forced=sides(False))`: `master_kerning(loc, chars, tfm)` and `tfm_ligatures(tfm, font_names(chars))`.
  - `write_ufo(..., kerning: dict[Pair, int] | None = None, features: str | None = None)`: `ufo.kerning` (values scaled by `upm / UPM` and rounded) and `ufo.features.text`.
  - `variable.check_ligatures(masters: list[Master]) -> dict[tuple[str, ...], str]`: `masters[0].ligatures`; `ValueError` naming the first master whose ligatures differ.
  - `build_variable` writes `kerning_union([m.kerning for m in masters])[i]` and `liga_fea(check_ligatures(masters))` into master i's UFO (no features when the ligatures are empty). `compile_designspace` calls `add_liga_off(vf)` after `exact_kerning`.
  - `shaping.hb_setting(ttf: Path, loc: Location, text: str) -> list[tuple[str, int]]`: HarfBuzz (liga and kern on, the default features) at `fvar_location(loc)`, at scale = UPM: (glyph name, x_advance) per glyph.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ufo.py
def test_kerning_and_features_written(tmp_path):
    write_ufo("t", [outline("The letter A", square(0, 10))], tmp_path / "t.ufo",
              kerning={("A", "A"): -56}, features="feature liga { } liga;")
    f = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert dict(f.kerning) == {("A", "A"): -56} and "liga" in f.features.text

def test_kerning_scales_with_the_upm(tmp_path):
    write_ufo("t", [outline("The letter A", square(0, 10))], tmp_path / "t.ufo", upm=1000, kerning={("A", "A"): -55})
    assert dict(ufoLib2.Font.open(tmp_path / "t.ufo").kerning) == {("A", "A"): -28}

# tests/test_variable.py (two_master_font: cmr10 and cmb10, now with kerning and liga)
@tex
def test_kerning_reaches_gpos(two_masters, two_master_font):
    for m in two_masters:
        inst = instantiateVariableFont(TTFont(two_master_font.ttf), vars(m.loc))
        got = font_kerning(inst)
        assert {p: v for p, v in got.items() if v} == {p: v for p, v in m.kerning.items() if v}

@tex
def test_office_forms_ffi(two_master_font):
    s = hb_setting(two_master_font.ttf, DEFAULT, "office (off)")
    assert [n for n, _ in s] == ["o", "f_f_i", "c", "e", "space", "parenleft", "o", "f_f", "parenright"]

@tex
@pytest.mark.parametrize("loc, formed", [
    (Location(400, 100, 5, 0), False), (Location(400, 100, 5.6, 0), True),
    (ANCHORS["cmbx5"], True), (Location(560, 100, 5, 0), True)])
def test_ligatures_off_only_in_the_ligs1_region(two_master_font, loc, formed):
    names = [n for n, _ in hb_setting(two_master_font.ttf, loc, "office")]
    assert ("f_f_i" in names) == formed and len(names) == (4 if formed else 6)

@tex
def test_alt_a_and_no_ligatures_together(two_master_font):
    assert rule_side("a", Location(520, 100, 5, 0)) != DEFAULT_SIDE["a"]
    names = [n for n, _ in hb_setting(two_master_font.ttf, Location(520, 100, 5, 0), "affable")]
    assert names == ["a.alt", "f", "f", "a.alt", "b", "l", "e"]
    names = [n for n, _ in hb_setting(two_master_font.ttf, Location(520, 100, 6, 0), "affable")]
    assert names == ["a.alt", "f_f", "a.alt", "b", "l", "e"]

@tex
def test_alt_a_keeps_the_kerns_of_a(two_masters, two_master_font):
    cmb10 = two_masters[1]
    (a, adv), _ = hb_setting(two_master_font.ttf, cmb10.loc, "av")
    width = instance(two_master_font.ttf, cmb10.loc)["a"].advance   # a.alt's outline and advance
    assert a == "a.alt" and adv == width + cmb10.kerning[("a", "v")] != width

def test_check_ligatures_names_the_odd_master():
    ms = [Master(DEFAULT, {}, {}, ligatures={("f", "i"): "f_i"}),
          Master(ANCHORS["cmb10"], {}, {}, ligatures={})]
    with pytest.raises(ValueError, match="wght=700"):
        check_ligatures(ms)
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_ufo.py tests/test_variable.py -v -m "tex or not tex" -k "kern or liga or office or alt_a or ufo"`. Expected: FAIL.
- [ ] **Step 3: Implement.** ufo2ft compiles the `kern` feature from the UFOs' kerning (its KernFeatureWriter, variable features on by default). Write the same `features.fea` into every UFO. Check that `test_build_two_master_font` and `test_rules_reach_gsub` still pass: GSUB now holds `liga` too, and its first FeatureVariations records are the `ligs=1` splits.
- [ ] **Step 4: Run the tests.** Same command. Expected: PASS. The two-master build takes about 65 s.
- [ ] **Step 5: Commit** ("Build: Knuth's kerns and the f-ligatures in the variable font", trailer).

---

### Task 7: Straight quotes from Knuth's programs

**Files:**
- Modify: `tools/space/overlay.py` (generates `sources/overlay/cpmquote.mf` and the changed `cpmroman.mf`, both committed), `tools/space/params.py`, `tools/space/generate.py`, `tools/build/glyphs.py`, `tools/space/deviations.py`, `PROVENANCE.md`, `tests/test_phase1.py`, `tests/test_generate.py`
- Regenerate: `notes/deviations.md` (`python -m tools.space.deviations`)
- Test: `tests/test_overlay.py`, `tests/test_quotes.py` (new), `tests/test_deviations.py`

**Interfaces:**
- Consumes: `render_overlay`, `HOOKS`, `_header`; `driver_text`, `knuth_prelude`; `reference_of`, `cache_key`; `check_glyph`; `make_plan`; `read_masters`, `MASTERS`.
- Produces:
  - In `overlay.py`:
    - `QUOTES_FILE = "cpmquote.mf"`;
    - `KNUTH_QUOTE_CODES: dict[int, int] = {0o15: 0o200, 0o42: 0o201}` (Knuth's `ligs=0` codes → ours);
    - `quote_text() -> str`: a two-line generated header, then `romsub.mf:18-27` with `beginchar(oct"015",` → `beginchar(oct"200",`, then `sym.mf:406-422` with `iff known straight_quotes: ` removed, `beginchar(straight_quotes,` → `beginchar(oct"201",`, and line 412's `spread+2` → `spread+0` (ruling 3). Each replacement must match once, else `ValueError`.
    - `render_overlay()` includes `QUOTES_FILE` (not in `OVERLAY_FILES`, which maps one Knuth file to one copy).
    - `HOOKS` gains `("roman.mf", 25, "if ligs<=1: input romsub; fi", "if ligs<=1: input romsub; fi if ligs>1: input cpmquote; fi")` (ruling 4).
  - `params.quote_driver_text(p: Params, omit: frozenset[str] = frozenset()) -> str`: `if unknown cmbase: input cmbase fi`, the knuth prelude, `font_identifier`, `font_size`, every parameter (with `ligs:=0;` in place of p's), `mode_setup; font_setup;`, `input romsub;`, `bye.`
  - `generate.cache_key(params, "quotes", {}, omit)` keys that driver. `reference_of(params, omit, label)` merges into its GF and widths, when `params.values["ligs"] > 1`, the chars of the `quotes` METAFONT run (cached like `ref.gf`/`ref.tfm`, as `quotes.gf`/`quotes.tfm`), renumbered by `KNUTH_QUOTE_CODES`; the run's other characters are dropped.
  - `glyphs._OTHERS["Straight double quotes"] = 0x0022` (`quotedbl`); "Straight single quote" is already U+0027 (`quotesingle`).
  - `deviations.ADDITIONS` gains `Addition("straight-quotes", ...)`. Its text names the two programs and lines, codes 128/129, and the zeroed `spread+2` (under `pixel-constants-zero`); `decided="Jon, 2026-12-30 (draw real straight quotes)"`; code: `tools/space/overlay.py (quote_text)`, `tools/build/glyphs.py`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_overlay.py
def test_quote_file_is_knuths_two_programs():
    text = render_overlay()[QUOTES_FILE].split("\n")
    romsub = (KNUTH / "romsub.mf").read_text(encoding="latin-1").split("\n")[17:27]
    sym = (KNUTH / "sym.mf").read_text(encoding="latin-1").split("\n")[405:422]
    assert text[0].startswith("% cpmquote.mf: GENERATED") and len(text) >= 2 + 10 + 17
    assert text[2:12] == [l.replace('beginchar(oct"015",', 'beginchar(oct"200",') for l in romsub]
    assert 'beginchar(oct"201",' in text[13] and "iff known" not in "\n".join(text)
    assert "x3-x1=spread+0;" in "\n".join(text) and "spread+2" not in "\n".join(text)

def test_roman_inputs_the_quotes_only_with_the_f_ligatures():
    line = render_overlay()["cpmroman.mf"].split("\n")[24]
    assert line.startswith("if ligs<=1: input romsub; fi if ligs>1: input cpmquote; fi")

# tests/test_quotes.py
def test_quote_identities():
    assert glyph_identity("Straight single quote") == ("quotesingle", 0x27)
    assert glyph_identity("Straight double quotes") == ("quotedbl", 0x22)

@pytest.mark.tex
def test_quotes_in_the_overlay_run():
    chars, u = chars_at(DEFAULT), read_params("cmr10").values["u#"] * 10   # u# in points
    assert len(chars) == 130
    assert chars[0o200].name == "Straight single quote" and chars[0o200].wd == pytest.approx(5 * u)
    assert chars[0o201].name == "Straight double quotes" and chars[0o201].wd == pytest.approx(9 * u)

@pytest.mark.tex
def test_quote_reference_is_knuths():
    gf, widths = reference_at(DEFAULT)
    assert {0o200, 0o201} <= set(gf.chars)
    assert widths[0o201] == pytest.approx(9 * 20 / 36 / 10 * UPM, abs=1e-3)   # 1000 units
    roman = reference_widths("cmr10", Path(tempfile.mkdtemp()))
    assert {c: w for c, w in widths.items() if c < 128} == pytest.approx(roman)

@pytest.mark.tex
@pytest.mark.parametrize("font", ["cmr5", "cmr10", "cmr17", "cmbx5", "cmbx12", "cmsl10", "cmbxsl10"])
def test_quotes_pass_the_anchor_checks(font):
    loc = ANCHORS[font]
    chars, (gf, widths) = chars_at(loc), reference_at(loc)
    for code in (0o200, 0o201):
        out = build_outline(chars[code])
        assert check_glyph(chars[code], out, gf.chars[code]).ok, (font, code)
        assert round(widths[code]) == round(out.advance)

@pytest.mark.tex
def test_quotes_plan_across_the_committed_masters():
    locs = [loc for loc, _ in read_masters(MASTERS)]
    chars = [c for c in run_parallel([(chars_at, (l,), {}) for l in locs], quiet=True)]
    for code in (0o200, 0o201):
        cs = [r.value[code] for r in chars]
        plan = make_plan(cs)
        assert len({build_outline(c, plan=plan).signature() for c in cs}) == 1
        assert all(tight_distance(c, build_outline(c, plan=plan)) <= TIGHT_UNITS for c in cs)

# tests/test_deviations.py
def test_straight_quotes_are_an_addition():
    (q,) = [a for a in dv.ADDITIONS if a.id == "straight-quotes"]
    assert "romsub.mf:18" in q.change and "sym.mf:406" in q.change and "spread+2" in q.change
    assert "straight-quotes" not in [d.id for d in dv.REGISTER]
```

Change `tests/test_phase1.py:414` to `assert len(rep.checks) == rep.glyphs == (128 if font == "cmr5" else 130)`. Change `test_reference_at_anchor_matches_knuth_tfm` to compare the codes below 128 and assert that 0o200 and 0o201 are present.

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_overlay.py tests/test_quotes.py tests/test_deviations.py -v -m "not tex"`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate the overlay: `.venv/bin/python -m tools.space.overlay`. Expected: it writes `sources/overlay/cpmquote.mf` and a `cpmroman.mf` that differs from before only at line 25 (`git diff --stat sources/overlay` shows two files). Add one line to `PROVENANCE.md` under the Knuth sources: `quotesingle` and `quotedbl` are Knuth's "Straight single quote" (`romsub.mf:18-27`) and "Straight double quotes" (`sym.mf:406-422`), copied by `tools/space/overlay.py` into `sources/overlay/cpmquote.mf` at codes 128 and 129.
- [ ] **Step 4: Run the narrow checks** (each settles something the full build would only find late):
  - `.venv/bin/pytest tests/test_overlay.py tests/test_quotes.py tests/test_generate.py tests/test_deviations.py -v -m "tex or not tex"`. Expected: PASS. The masters' MetaPost runs (73 × 1) go through the pool.
  - `.venv/bin/pytest tests/test_phase1.py -v -m tex -k every_glyph_passes`. Expected: PASS at cmr10, cmb10, cmr5 and cmr17.
  - If a quote fails a check or cannot be planned, stop and report to Jon with the glyph, location and numbers.
- [ ] **Step 5: Regenerate the register's page.** Run: `.venv/bin/python -m tools.space.deviations`. Expected: it rewrites `notes/deviations.md` (now with `straight-quotes` under Additions and the `cpm_*` names) and "failed runs: 0". The deviations' own measurements must be unchanged apart from that: `git diff notes/deviations.md` shows only the Additions section and the hook names. Anything else: stop and report.
- [ ] **Step 6: Commit** ("Straight quotes: Knuth's romsub and sym programs in a generated overlay file", trailer). Include `sources/overlay/`, `notes/deviations.md`, any figures it rewrote under `notes/evidence/phase2/deviations/`, and `PROVENANCE.md`.

---

### Task 8: Kerns and ligatures checked at the anchors

**Files:**
- Modify: `tools/space/measure.py`
- Test: `tests/test_measure.py`

**Interfaces:**
- Consumes: `font_kerning`, `knuth_kerning`, `knuth_tfm`, `font_names`, `with_alternates` (kerning); `tfm_ligatures`, `font_ligatures` (liga); `instantiateVariableFont`.
- Produces:
  - `text_failures(ttf: Path, loc: Location, anchor: str, chars: dict[int, Char]) -> list[str]`, for the instance at `fvar_location(loc)`:
    - for every pair in the font's or Knuth's kerning (`with_alternates(knuth_kerning(anchor, font_names(chars)))`), a failure `f"{a} {b}: kern {got} != {want} (TFM)"` where they differ (absent = 0);
    - `f"liga: {got} != {want}"` unless `font_ligatures(instance) == tfm_ligatures(knuth_tfm(anchor), font_names(chars))`.
  - `measure_point` adds `text_failures` to an anchor's failures. These aren't cached: they cost one instancing.

- [ ] **Step 1: Write the failing tests**

```python
@tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_anchor_kerns_and_ligatures_are_knuths(two_master_font, anchor):
    loc = ANCHORS[anchor]
    assert text_failures(two_master_font, loc, anchor, chars_at(loc)) == []

@tex
def test_a_kern_off_by_one_is_a_failure(two_master_font, tmp_path):
    f = TTFont(two_master_font)
    bump_kern(f, ("A", "V"), +1)          # test helper: Value1.XAdvance of the pair's record
    f.save(tmp_path / "bad.ttf")
    out = text_failures(tmp_path / "bad.ttf", DEFAULT, "cmr10", chars_at(DEFAULT))
    assert out == [f"A V: kern {-110} != {-111} (TFM)"] or (len(out) == 1 and out[0].startswith("A V: kern"))

@tex
def test_missing_ligatures_are_a_failure(two_master_font, monkeypatch):
    monkeypatch.setattr(measure, "font_ligatures", lambda font: {})
    assert any(f.startswith("liga: ") for f in text_failures(two_master_font, DEFAULT, "cmr10", chars_at(DEFAULT)))

@tex
def test_measure_point_reports_text_failures(two_master_font, monkeypatch):
    monkeypatch.setattr(measure, "text_failures", lambda *a: ["X Y: kern 1 != 0 (TFM)"])
    assert "X Y: kern 1 != 0 (TFM)" in measure_point(two_master_font, DEFAULT, anchor="cmr10").failures
```

(Replace the first assertion of the off-by-one test with the exact value once the pair's rounded kern is known. The point is one failure that names the pair.)

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_measure.py -v -m tex -k "kern or ligature or text_failures"`. Expected: ImportError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests, and the measure tests that were passing.** Run: `.venv/bin/pytest tests/test_measure.py -v -m "tex or not tex"`. Expected: PASS.
- [ ] **Step 5: Commit** ("Measure: Knuth's kerns and ligatures exact at the anchors", trailer).

---

### Task 9: HarfBuzz's setting against TeX's (Goal 5, exact)

**Files:**
- Modify: `tools/check/shaping.py`; output `notes/evidence/phase3/browser-text/shaping.md`
- Test: `tests/test_shaping.py`

**Interfaces:**
- Consumes: `hb_setting` (Task 6); `knuth_tfm`, `kern_units`, `font_names` (kerning); `chars_at`, `ANCHORS`, `SPACE_ADVANCE`; `committed_ttf` (Task 2).
- Produces:
  - `TEXT: tuple[str, ...]`, fixed:
    ```python
    TEXT = (
        "The office staff fled; fifty affluent firms shuffled off the cliff.",
        "AWAY TO VALLEY: Tokyo, Wavy Yachts, Paris. Toy boats? Fly!",
        "\u201cChief\u2019s\u201d offer (off) [if] was half-baked\u2014pages 12\u201319.",
    )
    ```
  - `OT1: dict[str, int]`: each character of `TEXT` to its code in Knuth's text fonts. ASCII letters, digits and `.,;:?!()[]-` map to themselves; ’ → 39, ‘ → 96, “ → 92, ” → 34, – → 123, — → 124.
  - `tex_setting(text: str, tfm: Path, names: dict[int, str]) -> list[tuple[str, int, float]]`: TeX's lig/kern program on one line. Per glyph: (name, round(width) + round(kern to the next glyph), the same unrounded, in units). Spaces are ("space", SPACE_ADVANCE, SPACE_ADVANCE). TeX applies `=:` ligatures left to right, re-examining the ligature with the next character, then the kern between neighbours; there is no boundary char in these fonts.
  - `@dataclass AnchorSetting: anchor: str; glyphs: int; mismatches: list[str]; worst_word: float`. `worst_word` is the largest |Σ ours − Σ TeX unrounded| over words, in units.
  - `compare_anchor(ttf: Path, anchor: str) -> AnchorSetting`: `hb_setting` of every `TEXT` line at `ANCHORS[anchor]` (".alt" stripped from names) against `tex_setting` with `knuth_tfm(anchor)` and `font_names(chars_at(ANCHORS[anchor]))`, glyph by glyph (name and advance).
  - CLI: `python -m tools.check.shaping [--ttf PATH]`: all 21 anchors in the pool. It writes the evidence (one row per anchor: glyphs, mismatches, worst word against its bound of 0.5 × parts; then every mismatch) and exits 1 on any mismatch.

- [ ] **Step 1: Write the failing tests**

```python
NAMES = {**{ord(c): c for c in "ofc"}, 0o13: "f_f", 0o16: "f_f_i", ord(")"): "parenright"}

def test_text_covers_the_ligatures_and_avoids_texs_ascii_ones():
    joined = " ".join(TEXT)
    assert all(s in joined for s in ("ff", "fi", "fl", "ffi", "ffl", "f)", "f]", "f\u2019"))
    assert not any(s in joined for s in ("--", "``", "''", "!`", "?`", "'", '"', "\u2013-"))
    assert set(joined) <= set(OT1) | {" "}

def test_tex_setting_forms_ff_and_kerns_it():
    tfm = TFM(str(knuth_tfm("cmr10")))
    s = tex_setting("off)", knuth_tfm("cmr10"), NAMES)
    assert [n for n, *_ in s] == ["o", "f_f", "parenright"]
    assert s[1][1] == kern_units(tfm.chars[0o13]["width"]) + kern_units(tfm.kerning[0o13][ord(")")])

def test_tex_setting_cmr5_forms_nothing_and_does_not_kern_f():
    s = tex_setting("off)", knuth_tfm("cmr5"), {**NAMES, ord("f"): "f"})
    assert [n for n, *_ in s] == ["o", "f", "f", "parenright"]
    assert s[2][1] == kern_units(TFM(str(knuth_tfm("cmr5"))).chars[ord("f")]["width"])

@pytest.mark.tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_two_master_font_sets_text_as_tex(two_master_font, anchor):
    pytest.importorskip("uharfbuzz")
    r = compare_anchor(two_master_font, anchor)
    assert r.mismatches == [] and r.glyphs > 150
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_shaping.py -v -m "tex or not tex"`. Expected: ImportError.
- [ ] **Step 3: Implement.** If the two-master test fails only on advances that Task 2 listed for that anchor, that is ruling 5 and not a bug here: report it in the task's summary.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** ("Shaping check: HarfBuzz's setting of English text against TeX's TFM setting", trailer).

---

### Task 10: The browser specimen next to TeX (Goal 5, visual)

**Files:**
- Create: `tools/check/browser_text.py`; outputs `notes/evidence/phase3/browser-text/specimen.html`, `specimen.png`, `tex-<font>.png`
- Test: `tests/test_browser_text.py`

**Interfaces:**
- Consumes: `TEXT` (shaping); `ANCHORS`, `INSTANCE_NAMES`, `VF_NAME`, `location_text`, `fvar_location`; `OT1`.
- Produces:
  - `SPECIMEN_FONTS = ("cmr5", "cmr10", "cmr17", "cmbx5", "cmbx12", "cmsl10")`.
  - `QUOTES_TEXT = 'Chief\'s office: don\'t say "off" or "if."'`: browser only, since TeX's fonts have no straight quotes.
  - `EM_PX = 32`: the em in CSS px, and TeX's `at 16pt` at `dvipng -D 144.54` (2 px/pt).
  - `specimen_html(woff2_url: str, fonts: tuple[str, ...] = SPECIMEN_FONTS) -> str`: a UTF-8 page. It has one `@font-face` and one block per font: its name, style and location; the `TEXT` lines in a div with `font-variation-settings: 'wght' W, 'wdth' D, 'opsz' S, 'slnt' L` (fvar values), `font-optical-sizing: none`, `font-kerning: normal`, `font-size: 32px`; `QUOTES_TEXT` under it; and `<img src="tex-<font>.png">` beside it. At the top is the note that the font's word space is 1/4 em (500 units) and TeX's about 1/3 em.
  - `tex_png(font: str, out: Path) -> Path`: plain TeX, `\font\x=<font> at 16pt`, `\raggedright`, `\parindent=0pt`, the `TEXT` lines with each non-ASCII character written as `\char<OT1 code>`, then dvipng `-D 144.54 -T tight -bg White`.
  - `screenshot(html: Path, png: Path, width: int = 1600) -> bool`: headless Chrome (`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, else `google-chrome`/`chromium` on PATH) with `--headless=new --hide-scrollbars --allow-file-access-from-files --virtual-time-budget=10000 --window-size=<width>,<height> --screenshot=<png> file://<html>`. Returns False, saying so, without Chrome.
  - CLI: `python -m tools.check.browser_text [--woff2 PATH]` (default: the committed font's WOFF2 beside `committed_ttf()`). It writes the HTML with the font URL relative to the evidence directory, then the TeX PNGs, then the screenshot.

- [ ] **Step 1: Write the failing tests**

```python
def test_specimen_html():
    html = specimen_html("font.woff2")
    assert html.count("font-variation-settings") == len(SPECIMEN_FONTS)
    assert "'opsz' 5" in html and "'wght' 700" in html and "'wdth' 115" in html
    assert all(line in html for line in TEXT) and "1/4 em" in html and "1/3 em" in html
    assert "font-optical-sizing: none" in html and "font-kerning: normal" in html
    assert all(f'src="tex-{f}.png"' in html for f in SPECIMEN_FONTS)

def test_specimen_shows_f_before_straight_quotes():
    assert "Chief's" in QUOTES_TEXT and '"off"' in QUOTES_TEXT and QUOTES_TEXT in specimen_html("font.woff2")

@pytest.mark.tex
def test_tex_png(tmp_path):
    png = tex_png("cmr10", tmp_path / "t.png")
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
```

- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_browser_text.py -v -m "tex or not tex"`. Expected: ImportError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS. Render once against the two-master font to look at the layout: `.venv/bin/python -m tools.check.browser_text --woff2 <two-master woff2>` into a scratch `--out`. Don't commit that render: it lacks the opsz masters.
- [ ] **Step 5: Commit** the script and the test only ("Browser specimen: the font in Chrome beside TeX's own setting", trailer). The evidence comes from the real font in Task 12.

---

### Task 11: Existing glyphs unchanged (anti-goal check)

**Files:**
- Create: `tools/check/same_glyphs.py`; output `notes/evidence/phase3/browser-text/same-glyphs.md`
- Test: `tests/test_same_glyphs.py`

**Interfaces:**
- Produces:
  - `@dataclass GlyphChanges: changed: list[str]; added: list[str]; removed: list[str]`.
  - `glyph_changes(old: Path, new: Path) -> GlyphChanges`, by glyph name:
    - glyf: contour end points, coordinates and flags;
    - gvar: each TupleVariation's axes and coordinates, in order;
    - hmtx: advance and left side bearing;
    - HVAR: the glyph's advance deltas, as (region axes, delta) pairs without zeros, through AdvWidthMap if present.
  - CLI: `python -m tools.check.same_glyphs OLD NEW` writes the evidence (counts; every changed, added and removed name) and exits 1 if any glyph changed or was removed.

- [ ] **Step 1: Write the failing tests** (on `two_master_font`, tex):
  - `test_a_font_against_itself`: `glyph_changes(f, f) == GlyphChanges([], [], [])`.
  - `test_a_moved_point_is_a_change`: a copy with `glyf["A"].coordinates[0]` moved by 1 unit gives `changed == ["A"]`.
  - `test_a_moved_delta_is_a_change`: a copy with one gvar coordinate of `B` changed gives `changed == ["B"]`.
  - `test_added_and_removed`: a copy without `Q` (glyph order and tables) gives `removed == ["Q"]`.
- [ ] **Step 2: Run them and see them fail.** Run: `.venv/bin/pytest tests/test_same_glyphs.py -v -m tex`. Expected: ImportError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** ("Same-glyphs check: per-glyph outline and variation data of two fonts", trailer).

---

### Task 12: The full build and its verification

**Files:**
- Modify: `sources/designspace/masters.json` (`font` only, by `--record`), `PLAN.md`
- Outputs: `notes/evidence/phase3/browser-text/` (shaping.md, same-glyphs.md, specimen.html, specimen.png, tex-*.png, build.md)

- [ ] **Step 1: Check the gate.** If Task 2 listed mismatches, go on only with Jon's answer. If he chose (b), stop: that is its own plan.
- [ ] **Step 2: Keep main's font.** Copy main's committed TTF (the one whose sha256 is main's `masters.json` `font.ttf_sha256`, from `build/place/committed-font/`) to `build/browser-text/before.ttf`. Expected: `shasum -a 256` gives main's recorded hash. If it isn't there, build it once from main with `--build-only` in a worktree that shares nothing in this branch's cache: that is the cost of the comparison.
- [ ] **Step 3: The one full build.** Run: `.venv/bin/python -m tools.space.place --build-only --record`. Expected:
  - the font builds, with the quotes planned and every other glyph's plan and outline from the cache;
  - `masters.json` gets the new sha256 and toolchain, and nothing else changes in it.

  Write its report (glyphs 135, sizes, build time) to `build.md`.
- [ ] **Step 4: Verify every test point.** Run: `.venv/bin/python -m tools.space.place --from-committed --strict`. Expected: exit 0, "133 of 133 points pass", with the anchors' kerns, ligatures and advances exact and both quotes within the tolerances. A failure that more masters can't fix goes to Jon.
- [ ] **Step 5: Run the three checks, in parallel:**
  - `.venv/bin/python -m tools.check.same_glyphs build/browser-text/before.ttf build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].ttf`. Expected: 0 changed, 0 removed, 2 added (`quotesingle`, `quotedbl`).
  - `.venv/bin/python -m tools.check.shaping`. Expected: exit 0 at all 21 anchors, or only the mismatches Jon accepted under ruling 5, listed as such.
  - `.venv/bin/python -m tools.check.browser_text`. Expected: `specimen.png`. **Send it to Jon as soon as it exists**, with `shaping.md`.
- [ ] **Step 6: The full fast test set, and the tex tests this branch touched.**
  - Run: `.venv/bin/pytest -m "not tex"`. Expected: PASS.
  - Run: `.venv/bin/pytest -m tex tests/test_variable.py::test_named_instance_advances_are_the_tfm_widths tests/test_shaper_rounding.py`. Expected: PASS, both now on the new font.
- [ ] **Step 7: PLAN.md.** Tick Phase 3's "Metrics, kerns and ligatures" box, with a line: kern and liga from each master's TFM; no f-ligatures in the ligs=1 region (opsz < 5.5, wght < 550); exact at the 21 anchors. In "Missing glyphs", say the straight quotes are done (Knuth's romsub/sym programs). Update the status line and its date.
- [ ] **Step 8: Commit** ("Phase 3a: browser text built and verified; masters.json re-recorded", trailer). Include `masters.json`, `PLAN.md` and `notes/evidence/phase3/browser-text/`.
