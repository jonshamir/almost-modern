# Phase 2: designspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One four-axis variable roman (wght, wdth, opsz, slnt), built from
Knuth's `.mf` sources with one command. The 21 Knuth roman fonts come out
exact as named instances, and every point in between is within 80 units
(UPM 2000; Jon, 2026-12-28, it was 20) of a direct MetaPost run, but for the
four points Jon accepted past it (2026-12-29, `measure.ACCEPTED_INTERIOR`).

**Architecture:**
- **Overlay:** a generated `sources/overlay/alm*.mf` takes the pixel
  constants to zero and adds hooks that force the `a` and `7` branches.
- **Parameter space:** `tools/space/` turns any axis location into Knuth
  parameters and a driver file, then runs it (direct generation).
- **Structure plan:** `tools/geom/plan.py` decides each glyph's structure
  once across all masters, and the engine applies it.
- **Placement loop:** `tools/space/place.py` adds masters where the error
  says so.
- **Build:** `tools/build/variable.py` builds UFO masters, a designspace,
  and a variable TTF and WOFF2 via ufo2ft.

**Tech Stack:** Python 3.11+, MetaPost/METAFONT (TeX Live), numpy, scipy
(incl. `scipy.stats.qmc`), fontTools 4.69 (designspaceLib, varLib.instancer,
ttLib), ufoLib2, ufo2ft (new), brotli (new, for WOFF2), matplotlib (figures;
already used by the study tools).

**Spec:** `docs/superpowers/specs/2026-12-26-phase2-designspace-design.md`
(approved 2026-12-26). Parent: `PLAN.md` Phase 2.

## Global Constraints

- UPM 2000 (`tools.check.raster.UPM`). The UPM 1000 build is a measurement only.
- **Pixel constants go to zero.** Every "scale" row of `notes/phase1-floor-ceiling.md` §2 goes to 0, every "drop" floor or ceiling of §1 goes, and `change_width` is a no-op. "Keep" rows stay. The site list is `PATCHES` in `tools/check/pixel_variants.py`.
- `shrink_fit = 0` (already in `sources/overlay/almspy.mp`).
- **Knuth's files are never edited.** Every change lives in new files with new names in `sources/overlay/`. No `cm*` or `am*` names. Overlay names are `alm` + the Knuth file's name without `cm` (cmbase → almbase, roman → almroman).
- Tolerances:
  - tight 2 units against MetaPost's paint (`TIGHT_UNITS`);
  - loose 6 units against METAFONT at 2000 px/em (`LOOSE_UNITS`);
  - no feature may vanish;
  - **80 units** (UPM 2000) against direct generation away from the anchors (Jon, 2026-12-28; was 20);
  - at the 21 anchors, advance widths exact after rounding.
- **Anchors win over the size budget.** If they can't both hold, the anchors stay exact and the overage is reported.
- Size budget: `BUDGET_PER_GLYPH = 2500` bytes of WOFF2 per glyph for the four-axis roman.
- Overlaps stay in the variable font with the overlap flags set (`OVERLAP_SIMPLE` on every glyph's first flag byte).
- `ligs` is fixed at 2 at every location.
- Failures that more masters can't fix stop the work for Jon. Two examples: an anchor whose own direct generation fails the loose check, and a third construction flip. Don't extend `PATCHES` or add a forced branch without his decision.
- Evidence: every figure or table a note relies on comes from a committed script, into `notes/evidence/phase2/`. Send figures to Jon as soon as they exist (SendUserFile).
- Tests that need TeX Live are marked `@pytest.mark.tex` (existing marker).
- **Parallel by default** (Jon, 2026-12-26): independent work (locations, glyphs, fonts, with/without builds, figures, test files) runs concurrently on about 12 of the 14 cores, through `tools/space/pool.py`. Outline building is the expensive step; skip glyphs whose spy items didn't change.

## Review Focus

1. **Bend points.** A location exactly on an optical-size bend (a Knuth size), or between 12 and 17.28 pt for the bold, should give continuous parameters from both sides. Pinned by `test_params_continuous_at_knuth_sizes` (Task 4).
2. **Failed runs.** A location whose MetaPost run errors (extreme parameters past the ranges) should raise `GenerationError` naming the location and the first log error, not return partial glyphs. Pinned by `test_generation_error_names_location` (Task 5).
3. **Stale cache.** A cached run made before the overlay or engine changed must not be reused. Pinned by `test_cache_key_changes_with_overlay` (Task 5).
4. **Missing glyphs.** A glyph present in some masters and missing (failed to build) in another must fail the build with the glyph and master named. Pinned by `test_build_fails_on_missing_glyph` (Task 10).
5. **Instance rounding.** An anchor instance must be measured at the exact coordinate written to `fvar`: 16.16 rounding of slnt −9.4623 must not move advance widths off exact. Pinned by `test_named_instance_coordinates_round_trip` (Task 11).

---

## File Structure

| File | Responsibility |
|---|---|
| `tools/mfrun/run.py` (modify) | `run_mp(..., search=...)`: extra input dirs before overlay and Knuth |
| `tools/space/params.py` | read Knuth driver parameters, per-em `Params`, write driver text |
| `tools/space/overlay.py` | generate `sources/overlay/alm*.mf` from Knuth + zero patches + branch hooks |
| `tools/space/axes.py` | `Location`, `ANCHORS`, `params_at(loc)` |
| `tools/space/generate.py` | direct generation: location → driver → MetaPost/METAFONT, cached |
| `tools/space/branches.py` | `a`/`7` sides: Knuth's side at a location, the switch rule as boxes |
| `tools/geom/plan.py` | `GlyphPlan`, `make_plan(...)` over masters |
| `tools/geom/engine.py`, `stroke.py`, `negative.py`, `dish.py` (modify) | apply a plan: per-segment k, crossing sets, lines, drops, directions, shared snaps |
| `tools/build/ufo.py` (modify) | write line segments; alternate glyph names |
| `tools/build/variable.py` | masters → UFOs → designspace → VF TTF + WOFF2, overlap flags |
| `tools/space/measure.py` | instance outlines from the VF; anchor checks; 20-unit error |
| `tools/space/place.py` | test points, greedy add/prune, `sources/designspace/masters.json` |
| `tools/build/size_report.py` | glyf/gvar/WOFF2 sizes, UPM 1000 comparison |
| `tools/space/figures.py` | error map, specimen grid, master list figure |
| `tools/check/phase1.py` (modify) | run fonts through the overlay; every glyph checked; no exceptions |
| `tools/check/compare.py` (modify) | delete `LOOSE_EXCEPTIONS` |
| `.github/workflows/reference.yml` (modify) | Phase 2 job: build from committed masters, check |
| `notes/phase2-data.md`, `notes/evidence/phase2/` | generated reports and figures |

---

### Task 1: Parameters and driver files

**Files:**
- Modify: `tools/mfrun/run.py`
- Create: `tools/space/params.py`
- Test: `tests/test_params.py`

**Interfaces:**
- Produces:
  - `run_mp(font: str, outdir: Path, knuth: Path | None = None, overlay: Path | None = None, search: list[Path] | None = None) -> MPResult`. `search` dirs come first on `MPINPUTS`/`MFINPUTS`.
  - `@dataclass(frozen=True) Params: values: dict[str, float | bool | str]; design_size: float`. Sharp names (ending `#`) hold **per-em** values, a fraction of the design size. Others are plain numbers, booleans or strings.
  - `read_params(font: str) -> Params`: parses `name:=value;` lines and `font_size Npt#` of `sources/knuth/<font>.mf`.
  - `driver_text(p: Params, base: Literal["knuth", "overlay"], forced: dict[str, int] | None = None) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
ANCHOR_FONTS = ["cmr5","cmr6","cmr7","cmr8","cmr9","cmr10","cmr12","cmr17","cmb10",
  "cmbx5","cmbx6","cmbx7","cmbx8","cmbx9","cmbx10","cmbx12","cmsl8","cmsl9","cmsl10",
  "cmsl12","cmbxsl10"]

def test_read_params_cmr10():
    p = read_params("cmr10")
    assert p.design_size == 10
    assert p.values["u#"] == pytest.approx(20 / 36 / 10)   # per em
    assert p.values["superness"] == pytest.approx(2 ** -0.5)
    assert p.values["serifs"] is True and p.values["ligs"] == 2
    assert len(p.values) == 64 + 2  # 64 assignments + ligs, without font_identifier

def test_anchor_fonts_share_booleans():
    ps = [read_params(f) for f in ANCHOR_FONTS]
    for k, v in ps[0].values.items():
        if isinstance(v, bool):
            assert all(p.values[k] is v for p in ps), k

@pytest.mark.tex
def test_knuth_driver_reproduces_cmr10(tmp_path):
    (tmp_path / "almk10.mf").write_text(driver_text(read_params("cmr10"), "knuth"))
    ours = run_mf("almk10", tmp_path / "a", ppe=2000, search=[tmp_path])
    theirs = run_mf("cmr10", tmp_path / "b", ppe=2000)
    assert ours.gf.read_bytes()[100:] == theirs.gf.read_bytes()[100:]  # past the preamble comment
```

(Adjust the `len` assertion to the real count if `ligs` is among the 64. The point of the test is that every assignment is read and nothing more.)

- [ ] **Step 2: Run them and see them fail.** Run: `pytest tests/test_params.py -v`. Expected: ImportError.

- [ ] **Step 3: Implement.** In `run_mp`, add `search` before `overlay`/`knuth` on both search variables. In `params.py`:
  - **Values:** evaluate a value with a small evaluator that handles numbers, `a/b`, unary minus, `sqrt2`, `pt#` (×1 pt), `true`/`false` and quoted strings. Divide `#` values by the design size.
  - **Driver text, `base="knuth"`:** `if unknown cmbase: input cmbase fi`, then `font_identifier:="ALM"; font_size <ds>pt#;`, every assignment in Knuth's order (sharp values written as `<v*ds>pt#` with 10 decimals), and `generate roman`.
  - **Driver text, `base="overlay"`:** the same with `almbase` and `generate almroman`, plus `forced` as `name:=value;` lines before `generate`.

- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_params.py -v`. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "Parameter space: read Knuth's parameters, write driver files"`

---

### Task 2: The zero overlay with branch hooks

**Files:**
- Create: `tools/space/overlay.py`; generated `sources/overlay/alm*.mf` (committed)
- Test: `tests/test_overlay.py`

**Interfaces:**
- Consumes: `PATCHES` (`tools/check/pixel_variants.py`); `driver_text`, `read_params`, `run_mp(search=)` (Task 1).
- Produces:
  - `OVERLAY_FILES: dict[str, str]`: Knuth file → overlay file, for cmbase, roman and every roman part `PATCHES` touches, plus romand.
  - `render_overlay() -> dict[str, str]`: overlay file name → text.
  - `write_overlay(dest: Path = OVERLAY) -> None`.
  - Hooks, read only when known:
    - `alm_a_foot` (1 = the foot, 0 = the hook) replaces the test at `romanl.mf:38`;
    - `alm_arm_flip` (1/0) replaces the test at `cmbase.mf:110`, for the 7's second `arm` call only (`romand.mf:230`, the beak's upward extension; `:227` keeps Knuth's test, which never flips at the anchors).
  - CLI: `python -m tools.space.overlay` (rewrites the files).

- [ ] **Step 1: Write the failing tests**

```python
def test_overlay_is_regenerated_exactly():
    for name, text in render_overlay().items():
        assert (OVERLAY / name).read_text(encoding="latin-1") == text, name

def test_overlay_names_and_inputs():
    files = render_overlay()
    assert all(n.startswith("alm") and not n.startswith(("cm", "am")) for n in files)
    for text in files.values():  # no renamed part is still input under Knuth's name
        for knuth, ours in OVERLAY_FILES.items():
            assert not re.search(rf"\binput {knuth.removesuffix('.mf')}\b", text)

def test_every_patch_is_zero_in_overlay():
    files = render_overlay()
    for name, line, old, new in PATCHES:
        assert new.replace("F", "0.000000") in files[OVERLAY_FILES[name]].split("\n")[line - 1]

@pytest.mark.tex
def test_unforced_hooks_match_knuth(tmp_path):
    # with no hook set, a and 7 have the same structure as Knuth's own branch
    for font in ["cmr10", "cmb10"]:
        ours = chars_of(driver_text(read_params(font), "overlay"), tmp_path / font)
        knuth = chars_of(driver_text(read_params(font), "knuth"), tmp_path / f"k{font}")
        for code in (ord("a"), ord("7")):
            assert build_outline(ours[code]).signature() == build_outline(knuth[code]).signature()

@pytest.mark.tex
def test_forcing_arm_flip_touches_only_seven(tmp_path):
    p = read_params("cmr10")
    a = chars_of(driver_text(p, "overlay", {"alm_arm_flip": 0}), tmp_path / "a")
    b = chars_of(driver_text(p, "overlay", {"alm_arm_flip": 1}), tmp_path / "b")
    changed = {c for c in a if build_outline(a[c]).signature() != build_outline(b[c]).signature()}
    assert changed == {ord("7")}
```

(`chars_of(text, dir)` is a test helper: it writes the driver as `almtest.mf` in `dir`, runs `run_mp(search=[dir])`, and returns `{code: Char}`.)

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.

- [ ] **Step 3: Implement `render_overlay`.** For each Knuth file in `OVERLAY_FILES`:
  1. Apply every `PATCHES` row at factor 0 (reuse `make_sources`' line logic; factor this out of `pixel_variants.py` as `apply_patches(lines_by_file, factor)`).
  2. Rename `input <part>` to `input alm<part>`, and `cmbase:=1` / `unknown cmbase` to `almbase`.
  3. Insert the hooks:
     - `romanl.mf:38` becomes `if if known alm_a_foot: alm_a_foot>0 else: hair#+.5stem#>1.5u# fi:`.
     - For the 7, set a flag `alm_seven_:=1;` before the second `arm` call (`romand.mf:230`) in almromand and `alm_seven_:=0;` after it.
     - In almbase's `arm`, test `if if (known alm_arm_flip) and (alm_seven_=1): alm_arm_flip>0 else: <Knuth's test> fi:`, with `alm_seven_:=0` set at the top of almbase.
  4. Put a header comment saying the file is generated, from which Knuth file, and by which command.

  Write the files with `python -m tools.space.overlay`.

- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_overlay.py -v`. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "Overlay: pixel constants at zero, a and 7 branch hooks (generated)"`

---

### Task 3: Phase 1 checks through the overlay, every glyph, no exceptions

**Files:**
- Modify: `tools/check/phase1.py`, `tools/check/compare.py`, `tests/test_phase1.py`, `tests/test_compare.py`
- Test: `tests/test_phase1.py`

**Interfaces:**
- Consumes: Task 1 and 2.
- Produces:
  - `load_chars(font, tmp)` runs the overlay driver for `read_params(font)`.
  - `check_font` checks **every** glyph against `reference_gf(font)` (Knuth's pristine METAFONT) and fails a font if any glyph failed to build.
  - `LOOSE_EXCEPTIONS` is removed, and so is `PHASE1_SCOPE` as a gate (keep the name list only for the report's grouping, if the report uses it).

- [ ] **Step 1: Change the tests first.** In `tests/test_phase1.py`, assert that a `check_font` report for each of the four fonts has `all(c.ok for c in rep.checks.values())` and `len(rep.checks) == rep.glyphs` (every glyph is checked). Delete the tests that pin `LOOSE_EXCEPTIONS` entries. Add `test_build_error_fails_font` (monkeypatch `build_outline` to raise for one code; `main` returns nonzero and the report names the glyph).
- [ ] **Step 2: Run them and see them fail.** Run: `pytest tests/test_phase1.py -v -m tex`. Expected: FAIL (scope-only checks; exceptions present).
- [ ] **Step 3: Implement.**
  - Switch `load_chars` to the overlay driver.
  - Check all glyphs, and stop treating build errors outside the scope as silent.
  - Delete `LOOSE_EXCEPTIONS` and the code that reads it.
  - Keep `ALLOWED_FLIPS` until Task 6 replaces it.
- [ ] **Step 4: Run the four-font check.** Run: `python -m tools.check.phase1 --out /tmp/p1.md --ufo-dir build/phase1`. Expected: exit 0, every glyph ok in all four fonts. `notes/phase2-pixel-constants.md` predicts 128 of 128 in each. If any glyph fails, stop and report to Jon (Global Constraints).
- [ ] **Step 5: Commit.** `git commit -m "Checks: overlay at zero, every glyph checked, no LOOSE_EXCEPTIONS"`

---

### Task 4: Axes and `params_at`

**Files:**
- Create: `tools/space/axes.py`
- Test: `tests/test_axes.py`

**Interfaces:**
- Consumes: `Params`, `read_params` (Task 1).
- Produces:
  - `@dataclass(frozen=True) Location: wght: float; wdth: float; opsz: float; slnt: float`.
  - `DEFAULT = Location(400, 100, 10, 0)`.
  - `SLNT_SL = -math.degrees(math.atan(1/6))` (−9.4623…).
  - `AXES = {"wght": (300, 800), "wdth": (90, 125), "opsz": (5, 24), "slnt": (-12.0, 0)}` (Jon, 2026-12-26; originally the Knuth span 400–700/100–115/5–17.28/SLNT_SL).
  - `ANCHORS: dict[str, Location]`, one per Knuth font:
    - cmr<s> = (400, 100, s, 0), with cmr17 at opsz 17.28;
    - cmb10 = (700, 100, 10, 0);
    - cmbx<s> = (700, 115, s, 0);
    - cmsl<s> = (400, 100, s, SLNT_SL);
    - cmbxsl10 = (700, 115, 10, SLNT_SL).
  - `WIDTH_PARAMS = ("u#", "width_adj#", "cap_serif_fit#", "cap_jut#")`.
  - `params_at(loc: Location) -> Params`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("font", list(ANCHORS))
def test_anchor_params_are_knuths(font):
    got, want = params_at(ANCHORS[font]), read_params(font)
    assert got.design_size == pytest.approx(want.design_size)
    for k, v in want.values.items():
        if k == "ligs":
            assert got.values[k] == 2
        elif isinstance(v, float):
            assert got.values[k] == pytest.approx(v, rel=1e-12, abs=1e-15), (font, k)
        else:
            assert got.values[k] == v

def test_params_continuous_at_knuth_sizes():
    for s in (6, 7, 8, 9, 10, 12):
        for w in (400, 550, 700):
            lo, hi = params_at(Location(w, 100, s - 1e-9, 0)), params_at(Location(w, 100, s + 1e-9, 0))
            for k, v in lo.values.items():
                if isinstance(v, float):
                    assert hi.values[k] == pytest.approx(v, abs=1e-6), (s, w, k)

def test_bold_past_12pt_keeps_12pt_difference():
    r12, b12 = params_at(Location(400,100,12,0)), params_at(Location(700,100,12,0))
    r17, b17 = params_at(Location(400,100,17.28,0)), params_at(Location(700,100,17.28,0))
    for k in ("stem#", "hair#", "u#"):
        assert b17.values[k] - r17.values[k] == pytest.approx(b12.values[k] - r12.values[k])

def test_slant_and_width():
    assert params_at(Location(400,100,10,-20)).values["slant"] == pytest.approx(math.tan(math.radians(20)))
    mid = params_at(Location(400, 107.5, 10, 0)).values["u#"]
    assert mid == pytest.approx(read_params("cmr10").values["u#"] * 1.15 ** 0.5)
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.

- [ ] **Step 3: Implement `params_at` per spec §2.** Composition: opsz picks R(s), BX(s) and B(s), then weight interpolates R to B, then width multiplies `WIDTH_PARAMS` by `ratio**t`, then slant.
  - **R(s):** piecewise linear per em through Knuth's cmr sizes.
  - **BX(s):** the same through cmbx5–12. For s > 12, BX(s) = R(s) + (BX(12) − R(12)).
  - **B(s):** BX(s) with `WIDTH_PARAMS` divided by `cmbx10/cmb10` per parameter.
  - **Width:** t = (wdth − 100) / 15, and `ratio` is the same cmbx10/cmb10 ratio.
  - **Slant:** `slant = tan(−slnt°)`.
  - **Fixed values:** `ligs = 2`. Booleans are taken from cmr10. `design_size = opsz`.

  Locations outside `AXES` extrapolate linearly along the end pieces (needed in Task 15).
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_axes.py -v`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Axes: Knuth's parameters at any location"`

---

### Task 5: Direct generation, cached

**Files:**
- Create: `tools/space/generate.py`
- Test: `tests/test_generate.py`

**Interfaces:**
- Consumes: Tasks 1, 2 and 4; `parse_spy`, `run_mf`, `read_gf`, `TFM`.
- Produces:
  - `CACHE = ROOT / "build" / "cache"` (git-ignored).
  - `class GenerationError(RuntimeError)`.
  - `cache_key(params: Params, base: str, forced: dict[str, int]) -> str`: sha256 of the driver text plus the bytes of every `sources/overlay/*` file and of `almspy.mp`, 16 hex characters.
  - `chars_at(loc: Location, forced: dict[str, int] | None = None) -> dict[int, Char]`: overlay base, MetaPost.
  - `reference_at(loc: Location) -> tuple[GFFont, dict[int, float]]`: knuth base, METAFONT at 2000 px/em. Returns the GF and the TFM widths in units.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.tex
def test_cmr10_anchor_equals_phase1_overlay_run(tmp_path):
    a = chars_at(ANCHORS["cmr10"])
    b = {c.code: c for c in load_chars("cmr10", tmp_path)}  # Task 3's path
    assert {k: build_outline(c).signature() for k, c in a.items()} == \
           {k: build_outline(c).signature() for k, c in b.items()}

@pytest.mark.tex
def test_reference_at_anchor_matches_knuth_tfm():
    _, widths = reference_at(ANCHORS["cmr10"])
    assert widths == pytest.approx(reference_widths("cmr10", Path(tempfile.mkdtemp())))

def test_cache_key_changes_with_overlay(tmp_path, monkeypatch):
    p = params_at(DEFAULT)
    k1 = cache_key(p, "overlay", {})
    fake = tmp_path / "overlay"; shutil.copytree(OVERLAY, fake)
    (fake / "almbase.mf").write_text((fake / "almbase.mf").read_text() + "\n% changed\n")
    monkeypatch.setattr(generate, "OVERLAY", fake)
    assert cache_key(p, "overlay", {}) != k1

@pytest.mark.tex
def test_generation_error_names_location():
    bad = Location(4000, 100, 10, 0)
    with pytest.raises(GenerationError, match="wght=4000"):
        chars_at(bad)
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.

- [ ] **Step 3: Implement.**
  - Each location gets a directory `CACHE/<key>/` holding the driver `alm_<key>.mf`, the MetaPost output and the parsed `chars.pkl`. If `chars.pkl` exists, it is loaded and nothing is rerun.
  - The same holds for `reference_at` (`ref.gf`, `ref.tfm`).
  - Raise `GenerationError(f"{loc}: {first error}")` if the log has errors or a spy line is missing.
  - Add `build/cache/` to `.gitignore`.

  (The location in the message must read `wght=4000`. A dataclass repr gives that.)
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_generate.py -v`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Direct generation at any location, cached by sources and parameters"`

---

### Task 6: The `a` and `7` branches: Knuth's side and the switch rule

**Files:**
- Create: `tools/space/branches.py`
- Test: `tests/test_branches.py`

**Interfaces:**
- Consumes: Tasks 4 and 5.
- Produces:
  - `BRANCHES = {"a": ("alm_a_foot", ord("a")), "seven": ("alm_arm_flip", ord("7"))}`.
  - `DEFAULT_SIDE: dict[str, int]`: the hook's value at `DEFAULT` (cmr10).
  - `knuth_side(glyph: str, loc: Location) -> int`:
    - for `a`, evaluate `hair#+.5stem# > 1.5u#` on `params_at(loc)`;
    - for `seven`, generate unforced and forced both ways, and return the forced value whose `7` signature equals the unforced one.
  - `@dataclass Box: lo: Location; hi: Location`.
  - `switch_rule(glyph: str) -> list[Box]`: the boxes where the glyph takes the non-default side.
  - `rule_side(glyph, loc) -> int`.
  - `forced_for(loc) -> dict[str, int]`: what `rule_side` says, for both hooks.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("font", list(ANCHORS))
@pytest.mark.parametrize("glyph", ["a", "seven"])
def test_rule_puts_each_anchor_on_knuths_side(font, glyph):
    assert rule_side(glyph, ANCHORS[font]) == knuth_side(glyph, ANCHORS[font])

def test_a_flip_points():   # spec: about 486 at 5 pt, 559 at 10 pt, 644 at 10 pt wdth 115
    for opsz, wdth, w in ((5, 100, 486), (10, 100, 559), (10, 115, 644)):
        assert knuth_side("a", Location(w - 15, wdth, opsz, 0)) != knuth_side("a", Location(w + 15, wdth, opsz, 0))
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.
- [ ] **Step 3: Implement.**
  - **Mapping the sides.** Find Knuth's side on a grid: wght step 25, wdth step 7.5, opsz at Knuth's sizes and midpoints, slnt at both ends. Slant doesn't enter either test; confirm that on the grid.
  - **The rule.** Cover the far-side cells with as few axis-aligned boxes as reproduce every anchor's side.
  - **Commit the result.** Write the boxes to `sources/designspace/rules.json` and commit it. `switch_rule` reads that file.
  - **Grid disagreements.** Report grid points where the rule and Knuth's side differ in `notes/evidence/phase2/branches.md`. They aren't failures: between anchors, the comparison uses the forced branch.
  - **Stop condition.** If the 7 has more than two regions, or a third glyph's signature changes on the grid, stop and report to Jon.
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_branches.py -v -m tex`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Branches: a and 7 switch rules that keep every anchor on Knuth's side"`

---

### Task 7: The structure plan

**Files:**
- Create: `tools/geom/plan.py`
- Modify: `tools/geom/engine.py`, `tools/geom/stroke.py`, `tools/geom/negative.py`, `tools/geom/dish.py`, `tools/geom/outline.py`
- Test: `tests/test_plan.py`

**Interfaces:**
- Consumes: `Char`, `build_outline`, `straight`/`zero_length` (`tools/check/point_budget.py`), `fit_offset`, `crossing_segments`.
- Produces:
  - `ElementKey = tuple[int, int, int]`: piece index, contour index, element index in source order.
  - The dataclass:

    ```python
    @dataclass
    class GlyphPlan:
        k: dict[tuple[float, int], int]        # (item ordinal, segment) -> cubics
        crossing: dict[float, list[int]]        # filldraw item ordinal -> segments
        lines: set[ElementKey]
        drop: set[ElementKey]
        turn: set[tuple[int, int]]              # (piece index, contour index) turned round
        knot_snaps: dict[tuple[float, int], int]  # (cutter ordinal, crossing) -> element
        cut_corners: dict[tuple[float, int], int] # (cutter ordinal, piece index) -> knot kept sharp
        dish_tips: dict[tuple[float, int], tuple[float, float]]  # (dish ordinal, piece) -> snapped params
    ```

  - `make_plan(masters: list[Char], default: int = 0) -> GlyphPlan`: the same glyph in each master; `masters[default]` is the default location.
  - `build_outline(ch, cfg=EngineConfig(), plan: GlyphPlan | None = None) -> Outline`. Without a plan, Phase 1's behaviour is unchanged.
  - `Element.line: bool = False`.
  - Constants: `K_MAX = 4`, `K_ERROR = 0.5` units, `SNAP_WINDOW = 0.01` units.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.tex
def test_plan_keeps_masters_compatible(four_master_chars):   # fixture: {code: [Char x4]}
    for code, chs in four_master_chars.items():
        plan = make_plan(chs)
        sigs = {build_outline(c, plan=plan).signature() for c in chs}
        assert len(sigs) == 1, code
        assert {tuple(c.reversed for p in build_outline(x, plan=plan).pieces for c in p.contours)
                for x in chs} == {tuple(c.reversed for p in build_outline(chs[0], plan=plan).pieces
                                        for c in p.contours)}, code

@pytest.mark.tex
def test_plan_passes_tight_check_in_every_master(four_master_chars):
    for code, chs in four_master_chars.items():
        plan = make_plan(chs)
        for c in chs:
            assert tight_distance(c, build_outline(c, plan=plan)) <= TIGHT_UNITS, code

@pytest.mark.tex
def test_plan_saves_points(four_master_chars):
    before = sum(points(build_outline(c[0])) for c in four_master_chars.values())
    after = sum(points(build_outline(c[0], plan=make_plan(c))) for c in four_master_chars.values())
    assert after <= 0.6 * before          # notes/phase2-points.md: 56% from lines and drops alone

def test_null_pen_filldraw_gets_planned_crossing_strokes():
    real, null = crossing_filldraw(pen=10.0), crossing_filldraw(pen=0.0)  # test_engine.py's shape
    plan = make_plan([real, null])
    a, b = build_outline(real, plan=plan), build_outline(null, plan=plan)
    assert len(a.pieces) == len(b.pieces) == 1 + len(crossing_segments(segs_of(real)))
    assert a.signature() == b.signature()
```

Rename the existing test `tests/test_engine.py::test_null_pen_crossing_filldraw_gets_no_crossing_strokes` to say "without a plan"; it stays true.

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.
- [ ] **Step 3: Implement `make_plan`, rule by rule (spec §1c, `notes/phase1-carryover.md` §3–§4):**
  - **k:** for each segment of each pen item, the smallest k in 1..`K_MAX` whose `fit_offset` is within `K_ERROR` of the k = 8 offset (64 samples per cubic) in every master.
  - **crossing:** the union over masters of `crossing_segments`, applied whatever the pen size (strokes of zero area are accepted).
  - **lines and drop:** build every master with the planned k and crossings, then mark elements `straight` (0.25 units) or `zero_length` in every master.
  - **never delete (Jon, 2026-12-26):** wherever the engine removes an element today because it is degenerate (a dish or cut stretch of no length, a join of no turn, a cut sliver below the 1e-9 knot snap), it keeps it as a zero-length element instead, so every master has the same elements; test: a glyph whose dish depth or serif jut goes to 0 between two masters keeps its signature (the spike's n top-left join is the case: notes/phase2-shared-designspace.md). The plan's drop rule below then removes elements zero-length in every master.
  - **turn:** decide each contour's direction from the master with the largest |area| for it, and apply it to all. (spec §1c; cmr10's 5 has a source area of −0.60, so its own sign is noise there).
  - **knot_snaps:** a cut crossing within `SNAP_WINDOW` of a knot in any master goes on the same element in every master.
  - **cut_corners:** the corner kept sharp is the one the default master keeps, by cutter knot index.
  - **dish_tips:** boundaries within `TIP_REACH` are grouped across masters, and the dish height is recomputed at the snapped parameter.

  The engine reads the plan where each decision is made today: `_pieces` for k and crossing, `negative.splice` for snaps and corners, `dish._to_element_end` for tips, and `build_outline` for turn, lines (an element becomes one straight cubic, `line=True`) and drop.
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_plan.py tests/test_engine.py tests/test_negative.py tests/test_dish.py -v`. Expected: PASS.
- [ ] **Step 5: Measure, then commit.** Measure the savings: extend `tools/check/point_budget.py` with `--plan` to report the planned point counts, and write `notes/evidence/phase2/points.md`. Commit: `git commit -m "Structure plan: decisions made once across masters"`

---

### Task 8: UFO writing with plans and alternates

**Files:**
- Modify: `tools/build/ufo.py`, `tools/build/glyphs.py`
- Test: `tests/test_ufo.py`

**Interfaces:**
- Consumes: `Element.line` (Task 7).
- Produces:
  - `write_ufo(font, outlines, path, upm=UPM, alternates: dict[str, Outline] | None = None)`. `alternates` maps a base glyph name (`"a"`, `"seven"`) to its other-branch outline, written as `<name>.alt` with no Unicode.
  - Line elements are written as `line` points.

- [ ] **Step 1: Write the failing tests.**
  - `test_line_element_written_as_line`: an `Outline` with one `line=True` element produces a contour whose points include a `line` type and no off-curves for it.
  - `test_alternates_written`: `"a.alt"` exists and has no unicodes.
- [ ] **Step 2: Run them and see them fail.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_ufo.py -v`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "UFO: line segments and branch alternates"`

---

### Task 9: Masters and the font plan

**Files:**
- Create: `tools/space/masters.py`
- Test: `tests/test_masters.py`

**Interfaces:**
- Consumes: Tasks 5–8.
- Produces:
  - `@dataclass Master: loc: Location; chars: dict[int, Char]; alt_chars: dict[int, Char]`. `chars` is generated with the hooks at their `DEFAULT_SIDE`, `alt_chars` with both hooks on the other side. Only `a` and `7` are taken from `alt_chars`.
  - `master_at(loc) -> Master`.
  - `font_plan(masters: list[Master]) -> dict[str, GlyphPlan]`: keys are glyph names, alternates included. `masters[0]` must be at `DEFAULT`.
  - `master_outlines(m: Master, plans) -> tuple[list[Outline], dict[str, Outline]]`.

- [ ] **Step 1: Write the failing test.** `test_font_plan_compatible_over_phase1_anchors`: masters at cmr10, cmb10, cmr5 and cmr17. Every glyph, `a.alt` and `seven.alt` included, has one signature across all four. Mark it `tex`.
- [ ] **Step 2: Run it and see it fail.** Expected: ImportError.
- [ ] **Step 3: Implement.** Parallelize `master_at` over glyph builds with `ProcessPoolExecutor`, as `phase1._glyph_job` does. Delete `ALLOWED_FLIPS` from `tools/check/phase1.py`: the `a` flip is now carried by `a.alt`, and compatibility is checked by `font_plan`.
- [ ] **Step 4: Run the test.** Run: `pytest tests/test_masters.py -v -m tex`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Masters: both branches per master, one plan per glyph"`

---

### Task 10: The variable font build

**Files:**
- Create: `tools/build/variable.py`
- Modify: `pyproject.toml` (add `ufo2ft>=3.3`, `brotli>=1.1`), the CI install line
- Test: `tests/test_variable.py`

**Interfaces:**
- Consumes: Task 9; `switch_rule` (Task 6); `ANCHORS`, `AXES` (Task 4).
- Produces:
  - `@dataclass BuildReport: ttf: Path; woff2: Path; glyphs: int; glyf: int; gvar: int; woff2_bytes: int; masters: int`.
  - `build_variable(masters: list[Master], out_dir: Path, upm: int = UPM) -> BuildReport`. It writes UFOs and `AlmostModern.designspace` to `out_dir`, then `AlmostModern[wght,wdth,opsz,slnt].ttf` and `.woff2`.
  - `INSTANCE_NAMES: dict[str, str]`: anchor → style name, never with "cm" in it. For example cmr10 → "Regular 10", cmbx12 → "Bold Extended 12", cmsl10 → "Slanted 10".

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.tex
def test_build_two_master_font(tmp_path):
    rep = build_variable([master_at(DEFAULT), master_at(ANCHORS["cmb10"])], tmp_path)
    f = TTFont(rep.ttf)
    assert [a.axisTag for a in f["fvar"].axes] == ["wght", "wdth", "opsz", "slnt"]
    assert len(f["fvar"].instances) == 21
    assert "a.alt" in f.getGlyphOrder() and "GSUB" in f      # feature variations
    glyf = f["glyf"]
    assert all(glyf[g].flags[0] & 0x40 for g in f.getGlyphOrder() if glyf[g].numberOfContours > 0)

@pytest.mark.tex
def test_build_fails_on_missing_glyph(tmp_path):
    a, b = master_at(DEFAULT), master_at(ANCHORS["cmb10"])
    del b.chars[ord("Q")]
    with pytest.raises(ValueError, match=r"Q.*cmb10|cmb10.*Q|wght=700"):
        build_variable([a, b], tmp_path)
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.
- [ ] **Step 3: Implement.**
  - **Axes:** min/default/max from `AXES` and `DEFAULT`.
  - **Rules:** from `switch_rule`, substituting `a`→`a.alt` and `seven`→`seven.alt`.
  - **Named instances:** the 21 anchors.
  - **Compile:** `ufo2ft.compileVariableTTF(designspace, ...)`. It converts all masters to quadratic together, with `cubicConversionError = 1.0` units.
  - **Overlaps:** set flag 0x40 on each simple glyph's first point.
  - **WOFF2:** save with `flavor="woff2"`.
  - **Sizes:** read glyf and gvar sizes with `len(f.getTableData(tag))`.
  - **Missing glyphs:** check that every master has the same glyph set, and raise `ValueError` naming the glyph and the master's location.
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_variable.py -v -m tex`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Build: designspace and variable TTF/WOFF2 from generated masters"`

---

### Task 11: Measuring a variable font

**Files:**
- Create: `tools/space/measure.py`
- Test: `tests/test_measure.py`

**Interfaces:**
- Consumes: Tasks 5, 9 and 10; `check_glyph`, `boundary_distance`, `winding`.
- Produces:
  - `INTERP_UNITS = 20.0` (80.0 since Jon, 2026-12-28).
  - `class InstanceOutline`, duck-typing `Outline` for `check_glyph`: `name`, `code`, `advance`, `polygons(steps=64)` (quadratic contours flattened), `unresolved = []`.
  - `instance(ttf: Path, loc: Location) -> dict[str, InstanceOutline]`, using `fontTools.varLib.instancer.instantiateVariableFont` and the GSUB rule applied for `a`/`seven`.
  - `@dataclass PointResult: loc: Location; anchor: str | None; worst: float; worst_glyph: str; failures: list[str]`.
  - `measure_point(ttf, loc, anchor=None) -> PointResult`:
    - at an anchor, `check_glyph` against `chars_at(loc)` and `reference_at(loc)` for every glyph, plus exact advances (`round(tfm) == advance`);
    - elsewhere, the outline distance against direct generation with `forced_for(loc)`, which must be ≤ `INTERP_UNITS`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.tex
def test_master_location_measures_zero(two_master_font):
    r = measure_point(two_master_font, DEFAULT, anchor="cmr10")
    assert r.failures == []

def test_named_instance_coordinates_round_trip(two_master_font):
    f = TTFont(two_master_font)
    for inst in f["fvar"].instances:
        loc = Location(**{t: inst.coordinates[t] for t in ("wght","wdth","opsz","slnt")})
        assert any(abs(loc.slnt - a.slnt) < 2**-16 and abs(loc.opsz - a.opsz) < 2**-16
                   for a in ANCHORS.values())

@pytest.mark.tex
def test_anchor_advances_exact_at_fvar_coordinate(two_master_font):
    r = measure_point(two_master_font, ANCHORS["cmsl10"], anchor="cmsl10")
    assert not any("advance" in f for f in r.failures)
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.
- [ ] **Step 3: Implement.** Use the fvar-rounded coordinate for `instance()` and the exact `ANCHORS` value for `chars_at`.
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_measure.py -v`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -m "Measure: anchor checks and 20-unit error of a variable font"`

---

### Task 12: Master placement

**Files:**
- Create: `tools/space/place.py`; output `sources/designspace/masters.json` (committed)
- Test: `tests/test_place.py`

**Interfaces:**
- Consumes: Tasks 9–11.
- Produces:
  - `test_points(seed: int = 2026, n: int = 64) -> list[tuple[Location, str | None]]`: the 21 anchors, then the 16 corners and 32 edge midpoints of `AXES`, then `scipy.stats.qmc.Sobol(d=4, seed=seed)` with `n` points scaled into `AXES`.
  - `@dataclass Placement: masters: list[tuple[Location, str]]` (location and the reason it was added); `results: list[PointResult]`; `report: BuildReport`; `over_budget: bool`.
  - `place(measure=measure_point, build=build_variable, budget_per_glyph: int = 2500) -> Placement`.
  - CLI `python -m tools.space.place [--from-committed]`. It writes `masters.json`, `notes/phase2-data.md` and `notes/evidence/phase2/placement.md`.

- [ ] **Step 1: Write the failing tests.** Use a synthetic model with fake `measure` and `build`, so the loop's logic is tested without TeX:

```python
def test_place_adds_worst_until_all_pass_then_prunes():
    # fake error: distance in wght from the nearest master, scaled; fake size: 1000 bytes per master per glyph
    pl = place(measure=fake_measure, build=fake_build, budget_per_glyph=10_000)
    assert all(not r.failures for r in pl.results)
    assert len(pl.masters) == expected_minimal_count
    assert pl.masters[0][0] == DEFAULT

def test_place_stops_over_budget_with_anchors_winning():
    pl = place(measure=fake_measure, build=fake_build, budget_per_glyph=1500)
    assert pl.over_budget and all(not r.failures for r in pl.results if r.anchor)

def test_test_points_are_deterministic():
    assert test_points() == test_points()
    assert len(test_points()) == 21 + 16 + 32 + 64
```

- [ ] **Step 2: Run them and see them fail.** Expected: ImportError.
- [ ] **Step 3: Implement the loop.**
  1. Start from `DEFAULT` plus the 16 corners.
  2. Measure every test point in parallel.
  3. While any point fails, add a master at the worst failing point. Anchors come first, by worst distance.
  4. Prune: try removing each master except `DEFAULT`, last added first, and keep the removal if every point still passes.
  - Each time the master set changes, recompute `font_plan` and log, per glyph, any plan field that changed, into `placement.md` (spec §1c: drift must be visible).
  5. Over budget with every anchor passing: keep going (anchors win) and set `over_budget`.

  `--from-committed` rebuilds from `masters.json` without searching.
- [ ] **Step 4: Run the tests.** Run: `pytest tests/test_place.py -v`. Expected: PASS.
- [ ] **Step 5: Run the real placement.** Run it in the background: `python -m tools.space.place`. Expected: `masters.json` is written, every point passes, and the size is reported. Then send Jon the first specimen (Task 13's grid can wait; a quick waterfall of instances is enough). If anything can't be fixed by masters, stop and report.
- [ ] **Step 6: Commit.** Commit `masters.json`, the reports and `place.py`: `git commit -m "Placement: masters by measurement; first four-axis variable roman"`

---

### Task 13: Size, UPM and figures

**Files:**
- Create: `tools/build/size_report.py`, `tools/space/figures.py`
- Test: `tests/test_size_report.py`

**Interfaces:**
- Consumes: `build_variable` (Task 10), `Placement` (Task 12).
- Produces:
  - `size_report(rep: BuildReport) -> dict[str, float]`: keys `glyf`, `gvar`, `woff2`, `per_glyph`, `budget`, `ratio`.
  - `upm_comparison(masters) -> str` (markdown): builds at 2000 and 1000.
  - In `figures.py`:
    - `error_map(placement, path)`: wght × opsz panels at the wdth/slnt ends, colour = worst error, masters marked;
    - `specimen_grid(ttf, path)`: "Hamburgefonstiv 1234" at a grid of instances;
    - `master_figure(placement, path)`.

- [ ] **Step 1: Write the failing test.** `test_size_report_keys_and_budget`: on a fake `BuildReport`, `per_glyph == woff2 / glyphs` and `budget == 2500`.
- [ ] **Step 2: Run it and see it fail.** Expected: ImportError.
- [ ] **Step 3: Implement.** Write the outputs to `notes/evidence/phase2/` (`size.md`, `upm.md`, `error-map.png`, `specimen-grid.png`, `masters.png`). For UPM 1000, pass `upm=1000` through `write_ufo` (outline coordinates scaled by 0.5).
- [ ] **Step 4: Run.** Run: `pytest tests/test_size_report.py -v && python -m tools.space.figures`. Expected: PASS, files written. **Send the figures to Jon.**
- [ ] **Step 5: Commit.** `git commit -m "Size report, UPM 2000 vs 1000, designspace figures"`

---

### Task 14: CI

**Files:**
- Modify: `.github/workflows/reference.yml`

- [ ] **Step 1: Add a job.** Add a `designspace` job (`timeout-minutes: 180`, needs the TeX install steps) that runs `python -m tools.space.place --from-committed`. It must fail if any test point fails, or if the font built from the committed list isn't byte-identical to the one built from `masters.json` twice. It uploads the font, `notes/phase2-data.md` and the figures.
- [ ] **Step 2: Add ufo2ft and brotli** to the pip install line.
- [ ] **Step 3: Push and watch.** Push a branch and watch the run: report it to Jon, and offer to fix it if it fails. Don't poll CI unless Jon asks.
- [ ] **Step 4: Commit.** `git commit -m "CI: build and check the variable roman from the committed masters"`

---

### Task 15: Extrapolation ranges with Jon

**Files:**
- Modify: `tools/space/axes.py` (`AXES`), `sources/designspace/masters.json`

- [ ] **Step 1: Render.** Render specimens past the current ranges with `params_at` + `chars_at`: wght 300 and 800–900, wdth 90 and 125, opsz 4 and 24, slnt −14.04 (slant 1/4). Use `figures.specimen_grid` on direct generation. Send them to Jon.
- [ ] **Step 2: Stop for Jon's choice of ranges.** This is a human decision (PLAN open item 1).
- [ ] **Step 3: Set the ranges and re-place.** Set `AXES` to his ranges, then re-run Task 6's grid mapping and Task 12's placement on the wider box. Done-when is measured on this box. If the budget breaks, report the size against the range for Jon to choose.
- [ ] **Step 4: Commit.** `git commit -m "Axes: ranges chosen by eye; re-placed masters"`

---

### Task 16: Spike: a serif axis

**Files:**
- Modify: `notes/phase2-shared-designspace.md` (findings only; no product code)

- [ ] **Step 1: Run the spike.** In a scratch copy of the overlay, make the serif and dish pieces of H, n, a and e exist at zero size: never skip them on `jut#=0`/`dish#=0`, and accept zero-size pieces in the engine. Run cmr10 and cmss10-with-serifs parameters, and compare signatures.
- [ ] **Step 2: Write it up.** Record what it took and what is left, with a figure under `notes/evidence/shared-designspace/`, and a recommendation for whether the sans can join the roman's designspace.
- [ ] **Step 3: Commit.** `git commit -m "Spike: serif axis findings"`

---

### Task 17: Close Phase 2

**Files:**
- Modify: `PLAN.md` (check off the Phase 2 items, status line), `notes/phase2-data.md`, `README.md` (how to build the variable font)

- [ ] **Step 1: Check Done-when.** Verify the spec's Done-when, item by item, against `notes/phase2-data.md` and the CI run:
  - one command builds the font;
  - 21 anchors exact;
  - every test point ≤ 80 units (Jon, 2026-12-28; it was 20), but for the four in `measure.ACCEPTED_INTERIOR` (Jon, 2026-12-29);
  - no flips beyond `a`/`7`;
  - the size within budget, or the overage reported;
  - the UPM and spike write-ups exist;
  - CI is green.
- [ ] **Step 2: Update PLAN.md and README.md, and commit.** `git commit -m "Phase 2 complete"`
