# A 1,000 grid, a 6-unit tolerance, and dropped deltas: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the variable roman on a 1,000 grid, at most 6 units from
Knuth in total, with inferable deltas dropped, and show Jon the real size and
what it looks like.

**Architecture:** The engine and its check stay at 2,000 per em
(`raster.UPM`, the check frame). The font's grid is `FONT_UPM = 1000`, passed
through the build's existing `upm=` parameters, and its limits live in one
new module. Each glyph gets the loosest curve tolerance and the loosest delta
tolerance at which all 73 masters pass the font's check.

**Tech Stack:** Python 3.12+, fontTools 4.69.1 (cu2qu, varLib, `varLib.iup`),
ufo2ft 3.11.0, numpy, scipy, pytest, matplotlib; all pinned in
`variable.PINNED`.

**Spec:** `docs/superpowers/specs/2027-01-02-grid-1000-tolerance-design.md`

## Global Constraints

- **Units.** "New unit" = 1/1,000 em; "check unit" = 1/2,000 em, the frame
  of `tools/check/raster.py`. Limits, tables and messages are in new units.
  One new unit is 2 check units.
- `raster.UPM` stays 2000. `tools/check/compare.py`, `tools/geom/`,
  `tools/space/axes.py` and `sources/knuth/` are not edited.
- Distance at most 6 in total.
- Thickness change at most `max(2, 5% of the stroke's thickness)`, judged at
  each place by the reference's thickness there (Jon, 2027-01-02).
- Between Knuth's fonts at most 46, or the accepted ceilings 47, 47.5, 53, 56:
  the old ones plus 6, because the fitting tolerance adds on top of the
  interpolation error (Jon, 2027-01-02).
- No limit is changed to make a glyph pass. Stop and report instead.
- Advances and kerns at every master: Knuth's, rounded once to 1/1,000 em.
- **Runs.** One heavy job at a time; 12 workers. First
  `pgrep -fl "tools\.(space|check|build)\.|pytest"`: if something else is
  running, wait, and don't stop it. Review each run for whether it can be
  skipped or narrowed. No whole-font tuning sweep.
- Every number or figure for Jon comes from a committed script, with output
  under `notes/evidence/phase3/grid-1000/`.
- The Mac build is the source of truth. No push and no merge to main without
  asking Jon.
- `py` below is `PYTHONPATH=. /Users/jonshamir/Documents/Projects/AlmostModern/computer-postmodern/.venv/bin/python`,
  run from the worktree's root. Fast suite: `py -m pytest -m "not tex" -q`.
- Commit messages end with the attribution line the session gives.

**Cache costs.** What an edit invalidates:

| edited | redone in the next build |
|---|---|
| `compare.py`, `kerning.py`, `space/masters.py` | plans and outlines (about 20 min), and all below |
| `quantize.py`, `convert.py`, `refit.py`, `limits.py` | every glyph's fit and rounding (about 21 min at today's settings) |
| `measure.py` | the 133 test points (1.5 to 18 min) |
| `variable.py`, `thin.py`, the JSON tables | the compile only (under 1 min), plus any glyph at a new tolerance |

So `kerning.py` and `masters.py` are edited only in Task 2, and `limits.py`, `quantize.py`,
`convert.py` and `refit.py` are finished before Task 6.

## Review Focus

- **A pinhole the repair closed, reopened by a dropped delta at a master that
  is not one of Knuth's fonts.** Expected: the glyph gets a tighter setting.
  Task 5, `test_a_reopened_pinhole_tightens_the_drop`.
- **A hairline inside the distance limit that has nearly vanished.**
  Expected: it fails, also beside a stem whose 5% is larger. Task 1,
  `test_a_hairline_thinned_within_the_distance_fails` and
  `test_a_hairline_keeps_its_own_limit_beside_a_stem`.
- **A width exactly on a half unit** (cmbx12's 562.5). Expected: the font
  and the check round it the same way. Task 2,
  `test_widths_round_alike_at_every_anchor`.
- **A glyph that fails at the tightest setting.** Expected: the search exits
  non-zero and names it; no table is written. Task 4,
  `test_a_glyph_failing_everywhere_is_named_and_nothing_is_written`.
- **Today's 2,000 font given to the new tools**, as every before-and-after
  figure does. Expected: the same real distances. Task 1,
  `test_the_same_font_on_either_grid_measures_alike`.

---

## File Structure

| file | change | responsibility |
|---|---|---|
| `tools/check/limits.py` | create | `FONT_UPM`, the font's limits, frame conversion |
| `tools/check/thickness.py` | create | the stroke-thickness comparison, on bitmaps |
| `tools/check/font_masters.py` | create | the built font at all 73 masters, and between them |
| `tools/check/grid_figures.py` | create | before-and-after figures and the size report |
| `tools/build/thin.py` | create | dropping deltas of one glyph |
| `tools/space/drops.py` | create | each glyph's drop tolerance |
| `sources/designspace/deltas.json` | create | the drop table (un-ignore in `.gitignore`) |
| `tools/space/measure.py` | modify | scaling to the check frame, new limits, thickness |
| `tools/build/quantize.py` | modify | limits, repair, topology |
| `tools/build/variable.py`, `ufo.py`, `kerning.py` | modify | grid, tables, dropped deltas |
| `tools/space/tolerance.py` | modify | choices, judge at every master, `--glyphs` |
| `sources/designspace/cu2qu.json` | regenerate | the fit table |

The controller's order is kept; its step 3 is split into Tasks 3 (repair) and
4 (fit), because a reviewer could accept one and reject the other.

---

### Task 1: The font's limits and the thickness check

**Files:**
- Create: `tools/check/limits.py`, `tools/check/thickness.py`,
  `tools/check/font_masters.py`
- Modify: `tools/space/measure.py` (`INTERP_UNITS`, `ACCEPTED_INTERIOR`,
  `InstanceOutline`, `instance`, `interior_distance`, `anchor_ref`,
  `anchor_check`, `_check_failures`, `_anchor_job`, `point_key`),
  `tools/build/size_report.py` (`_distances`: drop its own scaling)
- Test: `tests/test_thickness.py`, `tests/test_font_masters.py`,
  `tests/test_measure.py`

**Interfaces:**
- Consumes: `compare`'s `topology`, `boundary_distance`, `GlyphCheck`;
  `raster.UPM`, `glyph_box`, `paint`, `winding`.
- Produces:

```python
# tools/check/limits.py
FONT_UPM = 1000
CHECK_PER_UNIT = UPM / FONT_UPM          # 2.0
EDGE_UNITS, LOOSE_LIMIT_UNITS = 6.0, 8.0
THICKNESS_UNITS, THICKNESS_SHARE = 2.0, 0.05
def thickness_limit(thickness: float) -> float   # max(2, 5%), new units
@dataclass(frozen=True)
class Limits:                            # new units
    edge: float; loose: float; far: float; thickness: bool
ENGINE = Limits(1.0, 3.0, 1.0, False)     # compare.check_glyph's own
FONT = Limits(EDGE_UNITS, LOOSE_LIMIT_UNITS, EDGE_UNITS, True)
# tools/check/thickness.py
@dataclass(frozen=True)
class Change: amount: float; thickness: float; limit: float   # at the place that uses most of its limit
def stroke_change(ref: np.ndarray, img: np.ndarray, res: float, reach: float,
                  limit: Callable[[float], float]) -> tuple[Change, Change]   # thinned, thickened
# tools/space/measure.py
class FontCheck(GlyphCheck): thinned: Change; thickened: Change   # new units
def anchor_ref(ch, gf, limits: Limits = FONT) -> AnchorRef
def anchor_check(ch, out, ref, limits: Limits = FONT) -> FontCheck
def master_failures(name: str, ch: Char, out, ref: AnchorRef) -> list[str]
# tools/check/font_masters.py
def check_masters(ttf: Path, glyphs: Iterable[str] | None = None, workers: int | None = None) -> list[MasterRow]
@dataclass
class MasterRow: loc: Location; glyph: str; edge: float; thinned: Change; thickened: Change; failures: list[str]
```

- [ ] **Step 1: Make the worktree**

```bash
cd /Users/jonshamir/Documents/Projects/AlmostModern/computer-postmodern
git worktree add .claude/worktrees/grid-1000 -b grid-1000 fewer-points-spike
mkdir -p .claude/worktrees/grid-1000/build
ln -s "$PWD/build/cache" .claude/worktrees/grid-1000/build/cache
cp docs/superpowers/specs/2027-01-02-grid-1000-tolerance-design.md .claude/worktrees/grid-1000/docs/superpowers/specs/
cp docs/superpowers/plans/2027-01-02-grid-1000-tolerance.md .claude/worktrees/grid-1000/docs/superpowers/plans/
```

The caches are keyed by content, so sharing them is safe. Run the fast suite:
all pass. Commit the two documents.

- [ ] **Step 2: Write the failing thickness tests** in `tests/test_thickness.py`

`bar(w, dx=0, deg=0)`: a bar `w` check units wide, moved `dx` check units
across its length, turned `deg`, drawn at 2 px per check unit in an 800 px
square. `both(a, b)` is `stroke_change(a, b, res=4.0, reach=6.0,
limit=thickness_limit)` (4 px per new unit), and `change(a, b)` is its two
`amount`s times 2, in check units.

```python
@pytest.mark.parametrize("deg", [0, 14, 45])
def test_a_thinned_stroke_is_measured(deg):
    thinned, thickened = change(bar(22, deg=deg), bar(16, deg=deg))
    assert thinned == pytest.approx(6, abs=0.5) and thickened == 0

def test_a_thickened_stroke_is_measured():
    assert change(bar(22), bar(28)) == (0, pytest.approx(6, abs=0.5))

@pytest.mark.parametrize("deg", [0, 14, 45])
def test_a_shifted_stroke_has_not_thinned(deg):       # 5 new units
    assert max(change(bar(22, deg=deg), bar(22, dx=10, deg=deg))) < 0.5

def test_a_shifted_taper_has_not_thinned():           # half-width 60 + 0.1 y
    assert max(change(wedge(), wedge(dx=10))) < 0.5

def test_a_thick_stem_is_measured_too():
    assert change(bar(178), bar(172))[0] == pytest.approx(6, abs=0.5)

@pytest.mark.parametrize("new, ok", [(172, True), (188, True), (170, False), (190, False)])
def test_a_90_unit_stem_may_change_by_4_and_not_by_5(new, ok):
    worst = max(both(bar(180), bar(new)), key=lambda c: c.amount)
    assert worst.limit == pytest.approx(4.5, abs=0.1)
    assert (worst.amount <= worst.limit) is ok

def test_a_hairline_keeps_its_own_limit_beside_a_stem():
    # one image: a 90-unit stem thinned by 4 (allowed), and, 30 units away,
    # an 11-unit hairline thinned by 3 (not)
    thinned, _ = both(stem_and_hairline(180, 22), stem_and_hairline(172, 16))
    assert thinned.limit == 2 and thinned.amount == pytest.approx(3, abs=0.3)

def test_empty_images_do_not_fail():
    assert change(EMPTY, EMPTY) == (0, 0)
```

- [ ] **Step 3: Run** `py -m pytest tests/test_thickness.py -q`.
  Expected: FAIL, `No module named 'tools.check.thickness'`.

- [ ] **Step 4: Implement `stroke_change`**

For thinning, with `da`, `db` the distance transforms of `ref` and `img`:
the middle-line pixels are ink with `hypot(*np.gradient(da)) < RIDGE` and
`da > 1`, `RIDGE = 0.7`. The result is the largest
`2 * (da[p] - max(db over the disc of radius reach * res at p)) / res`, at
least 0, where "largest" means relative to the limit at `p`. The thickness
that sets the limit is always the reference's: `2 * da[p] / res` for thinning,
twice the disc's largest reference distance, over `res`, for thickening. Look the disc up by index offsets, 2,000 middle-line pixels at a
time, not with a filter over the whole image. Thickening is the same with the
images swapped.

- [ ] **Step 5: Run again.** Expected: PASS, under 10 s.

- [ ] **Step 6: Write the failing check tests** in `tests/test_measure.py`

```python
def test_font_limits():
    assert (FONT.edge, FONT.loose, FONT.far, FONT.thickness) == (6, 8, 6, True)
    assert [thickness_limit(t) for t in (11, 40, 90)] == [2, 2, 4.5]
    assert INTERP_UNITS == 46.0
    assert sorted(ACCEPTED_INTERIOR.values()) == [47.0, 47.5, 53.0, 56.0]
```

- Change `test_anchor_check_is_check_glyph` to pass `ENGINE` to `anchor_ref`
  and `anchor_check`, and keep its assertions. It proves the engine's check
  is unchanged.
- `test_a_hairline_thinned_within_the_distance_fails`: a hand-made `Char`
  (`tests/shapes.py`) painting a bar 22 check units wide; the outline is the
  same bar 16 wide. Assert `tight <= 6`, `thinned.amount == approx(3, abs=0.3)`,
  `thinned.limit == 2`, not `ok`, and that `_check_failures` has one line,
  starting `"bar: thinned"` and ending `"> 2"`.
- `test_a_stroke_shifted_five_units_passes`: the bar moved 10 check units;
  assert `master_failures(...) == []`.
- `test_a_speck_keeps_its_size`: a hole of 4 by 4 px at `TIGHT_RES` inside
  the bar fails topology; one of 3 by 3 px does not.
- `test_a_missing_cut_deeper_than_the_limit_is_found`: a removal 16 check
  units deep, left inked, is in `vanished`; the same removal with its edge
  moved 4 check units is not.
- `test_the_same_font_on_either_grid_measures_alike` (tex, `two_master_font`):
  save a copy through `fontTools.ttLib.scaleUpem.scale_upem(font, 1000)`; at
  the default master, each glyph's `interior_distance` in the two differs by
  at most 1.0 new unit, and `instance(...)[g].upem` is 2000 and 1000.
- In the four rows of `ACCEPTED`, halve the measured distance, and set the
  ceilings to 47 (percent, slnt −12), 47.5 (percent, slnt 0), 56 (g) and 53
  (two).

- [ ] **Step 7: Run** `py -m pytest tests/test_measure.py -q`. Expected: the
  new tests FAIL (`cannot import name 'FONT'`).

- [ ] **Step 8: Implement in `limits.py` and `measure.py`**

- `instance()` multiplies contours by `UPM / head.unitsPerEm`; `advance`
  stays in the font's units; `InstanceOutline` gains `upem: int`. The advance
  check becomes `round(tfm * out.upem / UPM) == out.advance`.
- The comment on `INTERP_UNITS` and `ACCEPTED_INTERIOR` gives Jon's decision of
  2027-01-02 and its reason.
- `interior_distance`, `PointResult.worst`, `distances` and all messages are
  in new units.
- `anchor_ref`'s "far" band is `limits.far`; the speck size stays
  `compare.TIGHT_UNITS`.
- The loose limit is `limits.loose`, or `ref_loose + limits.edge` where
  `ref_loose` is over 3 new units. Write it in `measure.py`;
  `compare.loose_limit` stays as it is.
- `master_failures` is distance, thickness, topology at `TIGHT_RES`, missing
  cuts and unresolved, without METAFONT's bitmap.
- `point_key` covers `FONT`, `INTERP_UNITS` and the thickness module.

- [ ] **Step 9: Run** `py -m pytest tests/test_measure.py tests/test_thickness.py -q`,
  then the fast suite. Expected: PASS; update `tests/test_size_report.py` for
  the removed scaling.

- [ ] **Step 10: Write `check_masters` and its test**

`tests/test_font_masters.py::test_rows_cover_every_master_and_name_failures`:
with `instance` and the masters' paint replaced by two hand-made masters, one
with the thinned bar: two rows, one with a `thinned` failure.

The masters are `place.read_masters()`; the paint comes from `masters_at`
(generate's cache). One pool job per master. CLI:
`py -m tools.check.font_masters --ttf PATH [--glyphs H,n,...] [--out FILE.md]`.
It writes, per glyph, the worst distance and the worst thickness change and
where, then the failures, and exits 1 if there are any.

- [ ] **Step 11: Measure today's font on the 12 sample glyphs**

```bash
py -m tools.check.font_masters \
  --ttf "/Users/jonshamir/Documents/Projects/AlmostModern/computer-postmodern/.claude/worktrees/point-reduction/build/place/current/ComputerPostmodern[wght,wdth,opsz,slnt].ttf" \
  --glyphs H,n,a,e,g,o,s,ampersand,f_l,percent,B,m \
  --out notes/evidence/phase3/grid-1000/masters-today-sample.md
```

Expected: no failures. Distances near 1 or below; the thickness column is how
much of its limit today's font already uses. If anything fails, the check
or the limit is wrong: stop and report.

- [ ] **Step 12: Commit** `check: the font's own limits, and a stroke-thickness check`

---

### Task 2: The 1,000 grid

**Files:**
- Modify: `tools/build/ufo.py`, `tools/build/kerning.py`,
  `tools/build/variable.py`, `tools/build/quantize.py` (constants only),
  `tools/space/masters.py` (`Master.kerning`), `tools/space/tolerance.py`
  (`outline`, `read_src`), `tools/space/measure.py` (`text_failures`),
  `tools/space/clipping.py`, `tools/check/shaping.py`,
  `tools/check/browser_text.py`, `tools/check/shaper_rounding.py`,
  `tools/space/tolerance_figures.py`, `sources/designspace/cu2qu.json`
- Test: `tests/test_ufo.py`, `test_kerning.py`, `test_variable.py`,
  `test_shaping.py`, `test_tolerance.py`, `test_quantize.py`

**Interfaces:**
- Consumes: `FONT_UPM`, `CHECK_PER_UNIT`.
- Produces: `write_ufo`, `build_variable`, `compile_designspace` and
  `quantize_fonts` with `upm: int = FONT_UPM`;
  `kern_units(em: float, upm: int) -> int`;
  `Master.kerning: dict[Pair, float]` in em, and `write_ufo(kerning=...)` in
  em; `read_src(src, masters=None, upm: int | None = None) -> Source`, which
  scales the UFOs' cubics to `upm`; `tolerance.outline(points, on, upm)`, in
  the check frame.

- [ ] **Step 1: Write the failing tests**

- `test_kerning.py`: `[kern_units(k, 1000) for k in ...] == [-56, -56, -28]`
  where the test now has `[-111, -111, -56]`, and
  `kern_units(54.6 / 2000, 1000) == 27`, which rounding twice makes 28.
- `test_kerning.py::test_widths_round_alike_at_every_anchor` (tex): for each
  of `ANCHORS`, for every character, `round(ch.wd / ch.design_size * 1000) ==
  round(tfm_width_in_em * 1000)`, with Python's `round` on both sides. (A
  trial of this on the cached runs found no disagreement in 2,730.)
- `test_variable.py`: `unitsPerEm == 1000`; space advance 250; ascender 850,
  descender −350, `sxHeight` 431, `sCapHeight` 683; bounds −350 to 850.
- `test_tolerance.py::test_read_src_scales_to_the_grid`: with `upm=1000` a
  point at (100, 51) in a 2,000 UFO reads (50.0, 25.5) and
  `source.upm == 1000`; `outline(points, on, 1000)` gives (100, 51) back.
- `test_ufo.py`: default grid 1000; kerning passed in em.

- [ ] **Step 2: Run** `py -m pytest tests/test_ufo.py tests/test_kerning.py tests/test_tolerance.py -q`.
  Expected: the changed tests FAIL.

- [ ] **Step 3: Implement**

- Change the build's defaults to `FONT_UPM`. `kerning.py` takes `upm` as an
  argument and must not import `limits.py`: that would put the limits in the
  engine's cache key.
- Kerns travel in em. They are rounded once, in `write_ufo`; `text_failures`
  and `shaping.py` round Knuth's value the same way.
- `SPACE_ADVANCE, ASCENDER, DESCENDER = 250, 850, -350`, per 1,000;
  `clipping.py` and `shaping.py` follow.
- Keep the fit's real size for now: `CUBIC_ERROR_UNITS = REFIT_UNITS = 0.125`,
  `TOLERANCE_CHOICES = (0.5, 0.25, 0.125)`; halve every value in `cu2qu.json`.
- `QUANT_UNITS = 4.0`. The `limit` of `defects()` and `repair()` is now in
  new units, converted by `CHECK_PER_UNIT` inside `defects()`; the rule against the paint uses it too, in place of
  `TIGHT_UNITS`. At 1.5 check units it would flag plain rounding (1.41).
- Evidence tools about the 2,000 build are frozen: pass `upm=UPM` explicitly
  in `tools/build/rounding.py`, `tools/build/size_report.py` (`BUILDS`),
  `tools/check/km_sweep.py`, `tools/check/point_reduction.py` and the spike's
  `tools/check/fewer_points*.py`, `tolerance_ladder.py`, `size_estimates.py`.
  Find other users with `grep -rnE "\bUPM\b|2000" tools tests`, and say in the
  commit message which you left and why.

- [ ] **Step 4: Run** the fast suite, then
  `py -m pytest tests/test_variable.py tests/test_kerning.py tests/test_shaping.py tests/test_measure.py -m tex -q`.
  Expected: PASS, including `test_rounding_left_no_defect`,
  `test_masters_exact_in_the_ttf` (masters are still exact here) and the
  advances and kerns at the two masters.

- [ ] **Step 5: Commit** `build: the font's grid is 1,000 units per em`

---

### Task 3: The repair

**Files:**
- Modify: `tools/build/quantize.py`
- Test: `tests/test_quantize.py`

**Interfaces:**
- Consumes: `QUANT_UNITS = 4.0`, `CHECK_PER_UNIT`.
- Produces: `WINDOW = 32.0`, `REACH = 8.0` (new units);
  `topology_defects(ref: np.ndarray, img: np.ndarray, res: float) -> np.ndarray`
  (mask, same shape); `quantize_glyph` and `quantize_across` keep their
  signatures.

- [ ] **Step 1: Write the failing tests**

- `test_a_pinhole_near_an_edge_is_a_topology_defect`: a solid bar against the
  same bar with a 4 by 4 px hole 3 px from its edge: the mask is the hole;
  with a 3 by 3 px hole it is empty.
- `test_a_filled_counter_and_a_severed_stroke_are_topology_defects`: a ring
  against a disc, and a bar against the same bar cut through by 4 px: both
  masks are non-empty.
- `test_a_moved_edge_is_no_topology_defect`: the bar moved 10 px: empty.
- `test_repair_reaches_a_long_curve_from_its_control_points`: one quadratic
  with chord 400 and a control point 100 from the curve, rounded so that its
  middle misses by more than the limit at `limit=0.5`: `repair` returns 0
  defect pixels. (Today's `_reach` finds no point to move.)
- `test_repair_never_ends_worse_than_rounding`: with `defects` replaced so
  that any move adds a defect outside the scored window, `repair` returns the
  plainly rounded points.
- `test_the_paint_is_made_once_per_glyph_and_master`: `quantize_glyph` with a
  counting `reference` on a case with at least two spots: one call for each
  entry of `RESOLUTIONS` that reads it, not one per spot.
- Change `test_a_retracted_wedge_tip_is_a_defect` to move the tip by 12 check
  units. In `test_repair_reaches_the_ends_of_long_edges`,
  `test_the_slit_of_a_slanted_crotch_is_repaired` and the sigma tests, pass
  the old limit explicitly (`limit=1.5 / CHECK_PER_UNIT`), so that they still
  test the mechanism they were written for.

- [ ] **Step 2: Run** `py -m pytest tests/test_quantize.py -q`. Expected: the
  new tests FAIL.

- [ ] **Step 3: Implement**

- `topology_defects`: label ink (8-connected) and background (4-connected)
  in both images; keep pieces of at least the speck size
  (`compare.topology`'s) and ignore background that touches the border. A
  piece with no overlap with a same-kind piece in the other image, and a
  piece overlapping two or more in the other image (split or merged), are
  defects; the mask is the lone piece, or the pixels where the two images
  differ inside the split or merged piece. `defects()` joins the mask in at
  both resolutions, at any `limit`.
- `_reach` measures from the spot to the flattened curve pieces a point
  controls (its own off-curve piece, or the pieces either side of an
  on-curve point).
- The window is the spot plus `WINDOW`, joined with the extent of the curves
  the points within `REACH` control.
- The reference's ink, edges and distance transforms are made once per glyph
  and master on the whole glyph's box, and cropped for a window. After a spot,
  re-check that window only; check the whole glyph once at the end, and give
  new spots one more round. Return the plainly rounded points if the final
  count is higher than theirs.

- [ ] **Step 4: Run** `py -m pytest tests/test_quantize.py tests/test_convert.py -q`.
  Expected: PASS.

- [ ] **Step 5: Time the worst known case.** `o` at a tolerance of 1 new unit
  (2 old) took over 40 minutes before. Run `convert_glyph` for `o` at
  `err=refit=1.0`, `upm=1000`, from `read_src(..., upm=1000)` of today's
  build, through a short script kept in the scratchpad. Expected: under 3
  minutes, 0 defects left. If it is slower, profile it and fix the cause
  before going on; Task 4 depends on it.

- [ ] **Step 6: Commit** `quantize: a repair for longer curves, and topology judged on its own`

---

### Task 4: Each glyph's fit

**Files:**
- Modify: `tools/build/variable.py` (`TOLERANCE_CHOICES`,
  `CUBIC_ERROR_UNITS`; `REFIT_UNITS` removed; `_quantize`),
  `tools/build/quantize.py` (`quantize_fonts` passes each glyph's tolerance as
  its refit tolerance), `tools/space/tolerance.py`
- Create: `notes/evidence/phase3/grid-1000/fit-sample.md` (generated)
- Test: `tests/test_tolerance.py`, `tests/test_variable.py`

**Interfaces:**
- Consumes: `master_failures`, `anchor_check`, `anchor_ref`, `read_src(upm=)`,
  `outline(points, on, upm)`.
- Produces: `TOLERANCE_CHOICES = (1.5, 1.0, 0.5, 0.25, 0.125)`, one value per
  glyph for both refit and cu2qu; `CUBIC_ERROR_UNITS = 0.125`;
  `judge(name, result, on, chars, checks, refs, upm) -> list[str]` with
  `chars: list[Char | None]`, one per master; CLI
  `py -m tools.space.tolerance [--src DIR] [--glyphs A,B] [--workers N] [--evidence FILE]`,
  reading `--src` at `upm=FONT_UPM`, whatever grid its UFOs are on.

- [ ] **Step 1: Write the failing tests** in `tests/test_tolerance.py`

- `test_candidates_and_floor_are_the_builds`:
  `CANDIDATES == (1.5, 1.0, 0.5, 0.25)` and `FLOOR == 0.125`.
- `test_one_value_sets_refit_and_cu2qu`: `cached_convert` replaced by a
  recorder; `try_tolerance(..., 1.0, ...)` passes 1.0 for both.
- `test_judge_checks_every_master`: three masters, none of them Knuth's, the
  second a thinned bar: exactly one failure, naming master 1 and `thinned`.
- `test_a_glyph_failing_everywhere_is_named_and_nothing_is_written`: every
  tolerance fails for `x`: `main` returns 1, prints `x` and its failures at
  0.125, and the table file is unchanged. (Today the floor is never judged;
  now it is.)
- `test_glyphs_limits_the_search_and_writes_no_table`: with `--glyphs H,o`
  only those are tried, and the result is printed.

- [ ] **Step 2: Run** `py -m pytest tests/test_tolerance.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement.** The references for the 73 masters are made once
  per glyph (`anchor_ref(ch, None)`), not once per tolerance.

- [ ] **Step 4: Run** the fast suite. Expected: PASS
  (`test_compile_refits_and_stays_exact` changes its constant).

- [ ] **Step 5: Measure the sample**

```bash
py -m tools.space.tolerance --src /Users/jonshamir/Documents/Projects/AlmostModern/computer-postmodern/.claude/worktrees/point-reduction/build/place/current \
  --glyphs H,n,a,e,g,o,s,ampersand,f_l,percent,B,m --workers 12 \
  --evidence notes/evidence/phase3/grid-1000/fit-sample.md
```

(`--evidence` names the markdown written.) Time: to be seen; the spike's run
at today's repair took 25 minutes. The report gives, per glyph and tolerance,
points, worst distance, worst thickness change and **which check failed**.

- [ ] **Step 6: Settle the values by this rule**

- If no glyph passes at 1.5, drop 1.5 from the choices. If at least 10 of 12
  pass at 1.5, also try 2.0, and keep it only if it saves 3% of the sample's
  points or more.
- Report how often thickness, and not distance, is what refuses a setting:
  per tolerance, the tries refused by thickness alone, by distance alone, by
  both, and by another check; and for thickness alone, the glyph, the
  stroke's thickness, the change and its limit. The limit stays as it is.

- [ ] **Step 7: Commit** `fit: one tolerance per glyph for refit and cu2qu, judged at every master`

---

### Task 5: Dropped deltas

**Files:**
- Create: `tools/build/thin.py`, `tools/space/drops.py`,
  `sources/designspace/deltas.json`
- Modify: `tools/build/variable.py` (`exact_variations`,
  `compile_designspace`, `master_deviations`), `.gitignore`
  (`!sources/designspace/deltas.json`)
- Test: `tests/test_thin.py`, `tests/test_drops.py`, `tests/test_variable.py`

**Interfaces:**
- Consumes: `master_failures`, `Source`, `cached_convert`, `drop_glyph`.
- Produces:

```python
# tools/build/thin.py
DROP_CHOICES: tuple[float | None, ...] = (2.0, 1.5, 1.0, None)   # new units; None: keep every delta
def thin_glyph(masters: np.ndarray, phantoms: np.ndarray, ends: list[int], model: Model,
               supports: list[dict], tol: float | None) -> tuple[list[TupleVariation], np.ndarray]
# masters (P, n, 2) and phantoms (P, 4, 2) deltas by model position;
# returns the tuples and the (P, n, 2) coordinates a renderer gets at each master, in the sources' order
# tools/build/variable.py
DROPS = ROOT / "sources/designspace/deltas.json"
def committed_drops(path: Path = DROPS) -> dict[str, float | None]
def exact_variations(vf, fonts, model, supports, drops: Mapping[str, float | None] | None = None) -> None
def compile_designspace(..., drops: Mapping[str, float | None] | None = None)   # None: the committed table; {}: drop nothing
# tools/space/drops.py
def search_drops(src: Path, workers: int | None = None, names=None) -> dict[str, DropChoice]
```

- [ ] **Step 1: Write the failing tests** in `tests/test_thin.py`

- `test_none_gives_every_master_back`: with `tol=None` the coordinates equal
  the masters, and the tuples equal `deltas_by_position`'s rows.
- `test_each_master_is_within_the_tolerance_and_rounding`: 20 points on a
  circle, 5 masters with seeded random offsets up to 40, `tol=2`: no
  coordinate is more than `2 + 0.5 + 1e-9` off at any master, and fewer
  deltas are stored than with `None`.
- `test_later_masters_correct_earlier_errors`: three masters whose third
  region has weight 1 on the second: the third's error is not larger than
  `tol + 0.5`. (Without correction it adds up to more; assert that too, by
  computing the uncorrected sum in the test.)
- `test_dropping_is_kept_only_where_it_packs_smaller`: two contours of two
  points: the tuple has no `None`.
- `test_phantom_deltas_are_never_dropped`.

In `tests/test_variable.py`:

- Rename `test_masters_exact_in_the_ttf` to
  `test_masters_exact_without_dropped_deltas`, and pass `drops={}`.
- `test_masters_stay_within_the_drop_tolerance`: at 2.0 for all glyphs,
  `master_deviations` is at most 2.5 per coordinate for outlines, and 0 for
  advances and kerns.

- [ ] **Step 2: Run** them. Expected: FAIL, no module `tools.build.thin`.

- [ ] **Step 3: Implement `thin_glyph`** from `thin` and the corrected branch
  of `process` in `tools/check/size_estimates.py`. For each position in
  order: `base` = the weighed sum of earlier rows *as a renderer gets them*;
  the delta is `otRound(master - base)`; drop; store the row
  `iup_delta` gives back. Wire it into `exact_variations`; `HVAR` and
  `exact_kerning` do not change.

- [ ] **Step 4: Run** `py -m pytest tests/test_thin.py tests/test_variable.py -q`.
  Expected: PASS.

- [ ] **Step 5: Write the search's failing tests** in `tests/test_drops.py`

- `test_a_reopened_pinhole_tightens_the_drop`: the checker replaced by one
  that reports topology at a master that is not Knuth's for 2.0 and 1.5: the
  choice is 1.0, with that failure as its reason.
- `test_a_glyph_failing_without_drops_is_an_error`: failing at `None` too:
  the CLI exits 1, names it and writes nothing (the fault is in the fit).
- `test_the_table_round_trips`: `None` is written as `null`.

- [ ] **Step 6: Implement `tools/space/drops.py`.** One pool job per glyph:
  the quantized masters at the glyph's fit (`cached_convert`), `drop_glyph`,
  then `thin_glyph` at each choice, `master_failures` at all 73 masters and
  `anchor_check` at the 21 fonts, until one passes. CLI
  `py -m tools.space.drops [--src DIR] [--glyphs A,B] [--workers N] [--evidence FILE]`;
  without `--glyphs` it writes `deltas.json` (glyph, value, reason).

- [ ] **Step 7: Measure the sample** with the command of Task 4, Step 5, with
  `tools.space.drops` and `--evidence notes/evidence/phase3/grid-1000/drops-sample.md`.
  The report gives per glyph the choice, worst distance, worst thickness
  change, and packed `gvar` bytes with and without dropping. Expected: no
  glyph fails at `null`.

- [ ] **Step 8: Settle the shares.** For the sample, compare total `gvar`
  bytes of the table as chosen with one where every fit is one step tighter
  (a tighter fit can allow a looser drop). If the tighter fits give fewer
  bytes, drop the loosest entry of `TOLERANCE_CHOICES`. One comparison, no
  sweep. Record both totals in `drops-sample.md`.

- [ ] **Step 9: Commit** `build: drop inferable deltas, per glyph, checked at every master`

---

### Task 6: The whole font, and what Jon sees

**Files:**
- Create: `tools/check/grid_figures.py`
- Modify: `tools/check/font_masters.py` (between masters),
  `sources/designspace/cu2qu.json`, `deltas.json`, `masters.json`
- Test: `tests/test_font_masters.py`, `tests/test_grid_figures.py`

**Interfaces:**
- Consumes: everything above; `measure_points`' distances by glyph and place;
  `size_estimates.places` (200 places, seed 0)
  and `outline_error`.
- Produces: `check_between(ttf: Path, plain: Path, workers=None) -> list[BetweenRow]`
  (`BetweenRow`: place, glyph, distance); CLI flag `--plain TTF`,
  and `--make-plain TTF`, which compiles the built font's own designspace with
  `drops={}` to that path and exits;
  `py -m tools.check.grid_figures --before TTF --after TTF`.

- [ ] **Step 1: Write the failing tests**

- `test_between_measures_only_the_dropped_deltas`: a font against itself: 0
  everywhere. With one delta of a point changed by 8 units: a row near 8 that
  is listed as over 6.
- `test_figures_pick_the_measured_worst`: given rows with known maxima, the
  figure's cases are, at the masters, the worst distance and the worst
  thickness change (relative to its limit); between fonts, all four places of
  `ACCEPTED_INTERIOR`, then the four largest distances under the general
  limit, one per glyph. An accepted place is included even where it is now
  under 46.

- [ ] **Step 2: Run** them (FAIL), implement, run again (PASS), commit
  `check: the built font between its masters, and the before-and-after figures`.

- [ ] **Step 3: Choose every glyph's fit** (one heavy job; 67 minutes at the
  old settings). Check first that nothing else is running.

```bash
py -m tools.space.tolerance --src <today's build, as in Task 4> --workers 12 \
  --evidence notes/evidence/phase3/grid-1000/fit.md 2>&1 | tee build/fit.log
```

Expected: exit 0 and a table of 130 glyphs. The results are in the quantize
cache, so the next build reuses them. If a glyph fails at 0.125, stop and
report it.

- [ ] **Step 4: Choose every glyph's drops**: `py -m tools.space.drops` with
  the same arguments and `--evidence notes/evidence/phase3/grid-1000/drops.md`.
  Expected: exit 0.

- [ ] **Step 5: Build and record**

```bash
py -m tools.space.place --build-only --record 2>&1 | tee build/build.log
```

About 20 minutes of planning (Task 2's edits), then the compile. The font is
in `build/place/committed-font/`. Then the same font without dropped deltas:
`py -m tools.check.font_masters --ttf <built font> --make-plain build/place/plain.ttf`.

- [ ] **Step 6: Verify**

```bash
py -m tools.check.font_masters --ttf <built font> --plain build/place/plain.ttf \
  --out notes/evidence/phase3/grid-1000/masters.md
py -m tools.check.shaping --ttf <built font>
```

Expected: every glyph passes at 73 masters; nothing over 6 between; text
sets as Knuth's TFMs do, to 1/1,000 em. A glyph that fails goes one step
tighter in `deltas.json`, then in `cu2qu.json`, with the reason recorded; go
back to Step 5.

- [ ] **Step 7: The one cold build.** The cache directory is shared with other
  worktrees, so leave it alone and give this run its own, with the engine's
  results linked in and the fits and measurements empty:

```bash
C="$(readlink build/cache)"; mkdir build/cache-cold
for d in "$C"/*; do case "$(basename "$d")" in quantize|measure) ;; *) ln -s "$d" build/cache-cold/;; esac; done
rm build/cache && ln -s "$PWD/build/cache-cold" build/cache   # a link, not the cache
py -m tools.space.place --from-committed --strict 2>&1 | tee build/strict.log
```

Afterwards point `build/cache` back at `$C`. Expected: 133 of 133 points
pass, and the sha256 equals the recorded one. A
place between Knuth's fonts within 46, or within its raised ceiling, passes.
Past those, **do not raise anything**: try one tighter setting for that glyph
(Step 6's rule); if it still fails, list glyph, place, before and after, and
stop for Jon.

- [ ] **Step 8: Figures and sizes**

`py -m tools.check.grid_figures --before <today's TTF> --after <built TTF>`
writes to `notes/evidence/phase3/grid-1000/`:

- `size.md`: bytes of the two WOFF2 files, `glyf` and `gvar`, points, and the
  same for `plain.ttf`; before is 837,828 B.
- `text-16.png`, `text-32.png`: one paragraph at 16 and 32 px, before above
  after, at cmr10, cmr17, cmbx10 and one place between masters.
- `large.png`: large letters, before and after overlaid.
- `worst-between.png`: the worst cases between Knuth's fonts: the four accepted
  places, and the four largest distances under the general limit. Each is
  drawn large against Knuth's shape made directly at that place, and set in a
  word at 16 and 32 px, before and after, with the measured distance before
  and after and its limit.
- `worst-masters.png`: the same for the worst distance and the worst thickness
  change at the masters; the thickness case also gives the stroke's thickness
  and its limit.
- `worst.md`: the numbers in both figures.
- `tighter.md`: every glyph not at the loosest fit or drop setting, with the
  check that refused the looser one.

Look at every picture before sending it. Check that the letters are upright,
complete and labelled with the right font. **Send Jon `worst-between.png` and
`worst-masters.png` as soon as they exist**, before the rest of the task is
done: he raised the limit on the condition of seeing them.

- [ ] **Step 9: Commit** `font: 1,000 grid, 6-unit tolerance, dropped deltas`
  (tables, `masters.json`, evidence).

---

### Task 7: The records

**Files:**
- Modify: `PLAN.md` (lines 45, 53, 93–99, 304–305, 365–367, 565, and a Phase 3
  entry), `tools/space/deviations.py` (`BUILD_DEVIATIONS`),
  `tools/check/point_steps.py` (`STEPS`), docstrings of `ufo.py`,
  `variable.py`, `quantize.py`, `measure.py`
- Create: `notes/phase3-grid-1000.md`
- Regenerate: `notes/deviations.md`
- Test: `tests/test_deviations.py`, `tests/test_point_steps.py`

**Interfaces:**
- Consumes: the evidence of Task 6.
- Produces: the register's entries `grid-1000` and `dropped-deltas`; the
  point step `"grid"`.

- [ ] **Step 1: Write the failing test** in `tests/test_deviations.py`:
  `{"grid-1000", "dropped-deltas"} <= {d.id for d in BUILD_DEVIATIONS}`, and no text in
  `BUILD_DEVIATIONS` contains `"UPM 2000"`.

- [ ] **Step 2: Run** it: FAIL. Add `"grid"` to `STEPS`, run
  `py -m tools.check.point_steps record grid`, add the two entries, and
  restate `refit-cubics` and `cu2qu-per-glyph` in new units. Run again: PASS.

- [ ] **Step 3: Regenerate the register**: `py -m tools.space.deviations`
  (about 8 minutes). Never edit `notes/deviations.md` by hand. Expected: each
  new entry shows its measured effect at the 21 fonts.

- [ ] **Step 4: Update the prose.** The widths promise everywhere becomes
  "Knuth's, to the nearest 1/1,000 em". Docstrings that say a master is exact
  in the font say instead: exact before dropped deltas, within tolerance after;
  advances and kerns exact. `PLAN.md` states Jon's five decisions (the spec's
  Intent) with the date, and its between-fonts limit becomes 46, with the
  reason. `notes/phase3-grid-1000.md` states what was decided, what
  was measured, the glyphs on tighter settings, and where the evidence is.
  Dated specs and notes stay as they are. Check with
  `grep -rnE "UPM 2000|2,?000 units|exact after rounding" PLAN.md README.md tools`:
  every hit is about the check frame or a frozen tool.

- [ ] **Step 5: Run** `py -m pytest -q` once, with the tex tests, nothing
  else running. Expected: PASS.

- [ ] **Step 6: Commit** `docs: the 1,000 grid and the 6-unit tolerance, recorded`.
  Give Jon the size, the figures (the worst cases again among them),
  `tighter.md` and anything stopped for him.
  Ask before pushing or merging.
