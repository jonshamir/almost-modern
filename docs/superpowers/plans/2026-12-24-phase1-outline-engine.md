# Phase 1: Outline Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a MetaPost run of a Computer Modern font into point-compatible
cubic outlines (one UFO per font) that match METAFONT's shapes, for the
Phase 1 glyph scope at cmr10, cmb10, cmr5 and cmr17.

**Architecture:** The MetaPost logger (`sources/overlay/almspy.mp`) tags
every painted component with its operation and ordinal. A Python engine
(`tools/geom/`) turns positive components into *pieces*: contours made of
*elements* (offset segments, joins, caps, cuts), each with a fixed segment
count. It then applies negative paint to the earlier pieces it covers, as
holes, cuts or dish cuts. Checks (`tools/check/`) rasterise the engine
output and compare it with two references: the log painted with METAFONT's
semantics (tight), and METAFONT's own bitmaps (loose).

**Tech Stack:** Python 3.12+ (CI 3.12, local 3.14), numpy, scipy (new:
`ndimage` labelling and distance transforms), fontTools, ufoLib2 (new),
pytest. MetaPost and METAFONT from TeX Live.

**Spec:** `docs/superpowers/specs/2026-12-24-phase1-outline-engine-design.md`
(approved 2026-12-24). Parent: `PLAN.md` section 5 and Phase 1.

## Global Constraints

- Never edit `sources/knuth/`. Overlays go in `sources/overlay/`.
- MetaPost: `-mem=mfplain`, `-numbersystem=scaled`, `MPINPUTS` and
  `MFINPUTS` both `sources/overlay:sources/knuth:` (as `tools/mfrun/run.py`
  does now).
- Units per em: 2000. Engine output is in font units. One unit equals one
  pixel of the METAFONT reference at 2000 px/em. MetaPost pixels convert by
  `UPM / ch.px_per_em`.
- Tolerances, converted to units at UPM 2000: tight 1 unit per 1000 em = 2.0
  units (a measured target, not yet a ceiling; spec §4); loose 3 units per
  1000 em = 6.0 units.
- Pieces are never merged or overlap-removed. No generic boolean library.
- Every segment is a cubic, lines included. A segment's type never differs
  between masters.
- UFO contour direction is PostScript: outer contours counter-clockwise,
  holes clockwise.
- Phase 1 scope (spec §Goals 5): a–z, A–Z, digits, every glyph from
  `punct.mf`, `romanp.mf` and `comlig.mf`, and Δ. Glyphs are matched across
  fonts by `cmchar` name, not by slot.
- Allowed structure difference: `The letter a` in cmb10 only.
- Tests that need TeX Live carry `pytest.mark.tex` and skip when `mpost` is
  missing (pattern in `tests/test_mfrun.py`).
- Commit at the end of every task; push to `origin main` after each task
  (standing preference). Commit messages end with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Zero-length source segments and degenerate tangents** (`z4r--z4r` in
   the `7`, `{up}` direction changes): expansion must give finite points,
   with the normal taken from the neighbouring tangent, never NaN. Test in
   Task 5.
2. **A negative item must not cut pieces painted after it.** The identity
   holds only for earlier pieces. Test in Task 7.
3. **Top dishes as well as bottom ones** (`dish_out = top y$`, unreversed
   lens; knot order differs between the two). cmr10 `I` has one of each.
   Test in Task 8.
4. **Glyphs present in only some fonts** (cmr5 has no f-ligatures and puts
   `Upward arrow` and others in slots 11–15). Signature comparison and the
   report must skip them, not crash or compare different glyphs. Test in
   Task 11.
5. **Δ's hole after UFO output**: it must stay clockwise inside a
   counter-clockwise outer contour after the round trip. Test in Task 10.

---

## File Structure

| File | Responsibility |
|---|---|
| `sources/overlay/almspy.mp` (modify) | Tag each component with op and ordinal at paint time |
| `tools/mfrun/spy.py` (modify) | `Item.op`, `Item.ordinal`; parse the new `ITEM` record |
| `tools/check/raster.py` (new) | Scanline non-zero rasteriser, pen coverage, `paint()` with METAFONT semantics |
| `tools/check/compare.py` (new) | Boundary distance, topology, vanished negatives, `GlyphCheck` |
| `tools/mfrun/raster_check.py` (modify) | Use `raster.paint`; any resolution; two-resolution report |
| `tools/geom/bezier.py` (new) | Cubic evaluation, split, flatten, offset fit, arcs, intersections |
| `tools/geom/outline.py` (new) | `Element`, `Piece`, `Outline`, signatures, polygons for rasterising |
| `tools/geom/stroke.py` (new) | Pieces from fill, filldraw, draw (incl. null pen); concave knots |
| `tools/geom/negative.py` (new) | Overlap test, holes, general cut on elements |
| `tools/geom/dish.py` (new) | Dish detection and the dish cut |
| `tools/geom/engine.py` (new) | `EngineConfig`, `build_outline(ch, cfg)` |
| `tools/build/glyphs.py` (new) | cmchar name → glyph name and Unicode; Phase 1 scope |
| `tools/build/ufo.py` (new) | Write one UFO per font |
| `tools/check/phase1.py` (new) | Four-font check, k/m sweep, report CLI |
| `notes/phase1-resolution.md`, `notes/phase1-floor-ceiling.md`, `notes/phase1-data.md` (new) | Findings and generated data |
| `.github/workflows/reference.yml` (modify) | Run the Phase 1 check |

Shared types (defined in Task 1 and Task 4, used everywhere):

```python
# tools/check/raster.py
Box = tuple[int, int, int, int]      # x0, y0, x1, y1 in pixels at resolution res
UPM = 2000
# tools/geom/bezier.py
Segs = np.ndarray                    # shape (n, 4, 2): n cubics, float64, font units
```

---

### Task 1: Rasteriser and METAFONT-semantics paint

**Files:**
- Create: `tools/check/raster.py`
- Modify: `tools/mfrun/spy.py` (add fields only), `pyproject.toml` (add `scipy>=1.13`, `ufoLib2>=0.16`), `.github/workflows/reference.yml` (add both to the `pip install` line)
- Create: `tests/conftest.py`, `tests/shapes.py`
- Test: `tests/test_raster.py`

**Interfaces:**
- Consumes: `Item`, `Char` from `tools/mfrun/spy.py`; `flatten`, `_dist_to_polyline` from `tools/mfrun/analysis.py`.
- Produces:
  - `Item.op: str = ""` and `Item.ordinal: int = -1` (dataclass fields with defaults; Task 3 fills them).
  - `units_per_px(ch: Char) -> float` (`UPM / ch.px_per_em`).
  - `item_polyline(it: Item, ch: Char) -> np.ndarray` (flattened path in units).
  - `winding(polys: list[np.ndarray], res: float, box: Box) -> np.ndarray[int]` (rows top to bottom, pixel centres at `((x0+i+.5)/res, (y1-j-.5)/res)`).
  - `pen_cover(poly: np.ndarray, closed: bool, r: float, res: float, box: Box) -> np.ndarray[bool]`.
  - `item_cover(it: Item, ch: Char, res: float, box: Box) -> np.ndarray[bool]` (fill region, plus pen coverage at the pen radius if the pen isn't null).
  - `glyph_box(ch: Char, res: float, margin: int = 2) -> Box`.
  - `@dataclass Painted: ink: np.ndarray[bool]; removed: dict[int, np.ndarray[bool]]`.
  - `paint(ch: Char, res: float, box: Box) -> Painted`.

- [ ] **Step 1: Write the failing tests**

```python
def test_winding_square_and_reversed_hole():
    sq = np.array([[0,0],[10,0],[10,10],[0,10],[0,0]], float)
    hole = np.array([[3,3],[3,7],[7,7],[7,3],[3,3]], float)  # reversed
    w = winding([sq, hole], res=1.0, box=(0,0,10,10))
    assert w.shape == (10, 10)
    assert (w[5,5], w[0,0]) == (0, 1)
    assert (w != 0).sum() == 100 - 16

def test_pen_cover_matches_distance():
    line = np.array([[0,0],[20,0]], float)
    c = pen_cover(line, closed=False, r=3.0, res=1.0, box=(-5,-5,25,5))
    assert c.sum() == pytest.approx(20*6 + np.pi*9, rel=0.05)

def test_paint_erase_culls_unfill_does_not():
    # two overlapping unit squares then a negative covering their overlap
    a, b, neg = square_item(0,0,10,"fill"), square_item(5,0,15,"fill"), square_item(5,0,10,"erase")
    p = paint(char_of([a, b, neg]), res=1.0, box=(0,0,15,10))
    assert not p.ink[:, 5:10].any()                 # erase: (A∪B) − L
    neg.op = "unfill"
    q = paint(char_of([a, b, neg]), res=1.0, box=(0,0,15,10))
    assert q.ink[:, 5:10].all()                     # unfill: count 2 − 1 stays ink

def test_paint_removed_mask_is_what_the_negative_cleared():
    a, neg = square_item(0,0,10,"fill"), square_item(8,0,12,"erase")
    p = paint(char_of([a, neg]), res=1.0, box=(0,0,12,10))
    assert p.removed[1].sum() == 20 and not (p.removed[1] & p.ink).any()

def test_negative_without_op_defaults_to_erase():
    ...  # same as the erase case with neg.op = ""
```

Shared test support, created here and extended by later tasks:

- `tests/shapes.py` holds the geometric test helpers.
  - `square_item(x0, y0, x1, op, y1=10)` builds a rectangle `Item(kind="fill",
    sign=-1 if op in NEG_OPS else 1, cyclic=True, knots=…, op=op)`.
  - `char_of(items)` builds `Char(code=0, …, pt=200.0, design_size=10.0)`
    (so `units_per_px == 1`) and numbers the items' ordinals in order.
  - Later tasks add cubic helpers in units: `line`, `line_segs`,
    `quarter_circle`, `square_segs(size, at=(0,0), with_zero_length_at=None)`,
    `rect_segs`, `l_shape_segs`, `dish_curve(xa, xb, depth)`,
    `lens_area_between`, `sig(piece)`.
- `tests/conftest.py` holds session-scoped fixtures, each skipped when
  `mpost`/`mf` is missing:
  - `cmr10` and `cmr5`: dicts code → `Char`, from `run_mp`;
  - `cmr10_gf`: a `GFFont` from `run_mf("cmr10", tmp, ppe=2000)`.

- [ ] **Step 2: Run** `pytest tests/test_raster.py -v`. Expected: FAIL (ImportError).

- [ ] **Step 3: Implement `tools/check/raster.py` and the two `Item` fields**

  - `winding` is a scanline fill: for each pixel row, take signed crossings
    of every polygon edge with the row's centre line and accumulate along x.
    It is vectorised over edges, not over pixels.
  - `pen_cover` evaluates `_dist_to_polyline <= r`, only on pixels inside
    each segment's bounding box grown by `r + 1/res`.
  - `paint` follows METAFONT:
    - Positive ops (`fill`, `filldraw`, `draw`, `penstroke`, `drawdot`,
      `also`, and positive `""`) add 1 over `item_cover`.
    - `unfill`, `undraw`, `unfilldraw` and `undrawdot` subtract 1.
    - `erase`, and negative `""`, set `counts = (counts >= 1)` and then
      `counts[cover] = 0`.
    - Final ink is `counts > 0`.
    - For each negative item: `removed[ordinal] = cover & ink_before &
      ~final_ink`.
  - `NEG_OPS = {"unfill", "undraw", "unfilldraw", "undrawdot", "erase"}`.
  - Install with `.venv/bin/pip install scipy ufoLib2`.

- [ ] **Step 4: Run** `pytest tests/test_raster.py -v`. Expected: 5 passed. Then `pytest`: all pass.

- [ ] **Step 5: Commit** "Rasteriser with METAFONT paint semantics" (`tools/check/raster.py tools/mfrun/spy.py pyproject.toml tests/test_raster.py`).

---

### Task 2: Explain Phase 0's open differences at two resolutions (spec §1)

**Files:**
- Modify: `tools/mfrun/raster_check.py`
- Create: `notes/phase1-resolution.md` (hand-written), `notes/phase1-resolution-data.md` (generated)
- Test: `tests/test_raster_check.py`

**Interfaces:**
- Consumes: `paint`, `glyph_box`, `units_per_px` (Task 1); `run_mf(font, outdir, ppe)` and `read_gf`.
- Produces:
  - `compare(ch: Char, g: GFChar, res: float) -> GlyphDiff`, where `res = ppe / UPM`. It is rewritten on `paint`, with the box taken from the GF box. GF pixel `(m, n)` is the unit square with lower-left corner `(m, n)` at resolution `res`.
  - `check_font(font: str, tmp: Path, ppe: float | None = None) -> list[GlyphDiff]`. `None` keeps Phase 0's native scale.
  - `classify_persistence(far_lo: int, ink_lo: int, far_hi: int, ink_hi: int) -> str`. It returns `"none"` if `far_lo == 0`, `"rounding"` if `far_hi/ink_hi <= 0.5 * far_lo/ink_lo`, and `"persistent"` otherwise.
  - CLI `python -m tools.mfrun.raster_check --two-res OUT FONTS…`. It writes, per font, the glyphs with `far > 0` at either resolution: far/ink at native scale and at 2000 px/em, plus the class.

- [ ] **Step 1: Write the failing tests**

```python
def test_classify_persistence():
    assert classify_persistence(0, 100, 0, 1600) == "none"
    assert classify_persistence(40, 10000, 30, 160000) == "rounding"
    assert classify_persistence(200, 10000, 3000, 160000) == "persistent"

@tex
def test_compare_at_2000_ppe_matches_cmr10(tmp_path):
    # same bounds as Phase 0's test, at 2000 px/em (fixtures from conftest)
    for code in map(ord, "AMHgo&"):
        d = compare(cmr10[code], cmr10_gf.chars[code], res=1.0)
        assert d.far <= 0.002 * d.ink and d.flipped < 0.06 * d.ink
```

- [ ] **Step 2: Run** `pytest tests/test_raster_check.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the signatures above. Keep `render` and Phase 0's table output working, with `ppe=None`.
- [ ] **Step 4: Run** `pytest tests/test_raster_check.py tests/test_mfrun.py -v`. Expected: PASS.
- [ ] **Step 5: Run the investigation:** `python -m tools.mfrun.raster_check --two-res notes/phase1-resolution-data.md cmr10 cmcsc10 cmti10 cmsl10`. Expected: a table for each font; cmr10 is the control.
- [ ] **Step 6: Classify each open case** (cmcsc10 `J`, cmti10 `Θ` and the other sliver glyphs, cmsl10 `h`) and write `notes/phase1-resolution.md`:
  - `rounding`: say so, with the numbers.
  - `persistent`: use superpowers:systematic-debugging. Render the
    difference with `tools/check/preview.write_png` (red/blue XOR). It ends
    in one of two ways:
    - (a) A logger bug. Fix it in `almspy.mp`/`spy.py` and add a
      regression test on that glyph to `tests/test_raster_check.py`. This
      blocks Task 3 until fixed.
    - (b) The program behaves differently at METAFONT's resolution (a
      `floor`/`ceiling`, or a branch). Record the site. It counts as
      explained, the MetaPost ideal shape is the faithful one, and it is
      carried into Task 12. It does not block.
- [ ] **Step 7: Commit** "Two-resolution check of Phase 0's open differences", with the tool, tests and both notes.

---

### Task 3: Paint-time tags in the logger

**Files:**
- Modify: `sources/overlay/almspy.mp`, `tools/mfrun/spy.py`, `tools/mfrun/spike_report.py` (if it builds `Item` positionally)
- Test: `tests/test_spy.py`, `tests/test_mfrun.py`

**Interfaces:**
- Produces: the `ITEM kind sign cyclic length op ordinal` record. `parse_spy` fills `Item.op` and `Item.ordinal`. Ops: `fill filldraw draw unfill undraw unfilldraw erase penstroke drawdot undrawdot cutdraw also`.

Mechanism (decided here): every paint macro writes its op into
`alm_op_[length currentpicture]` *before* it paints, and only if that index
is still unknown, so the outermost macro wins: `erase fill` → `erase`,
`unfill` → `unfill`, `penstroke` → `penstroke`. MetaPost's
`length <picture>` is the number of components (checked: 2, then 4 after
`addto p also p`). Wrap the macros with `let alm_fill_ = fill; def fill expr
c = alm_tag_("fill"); alm_fill_ c enddef`. Use the same pattern for
`filldraw`, `draw`, `drawdot` and `penstroke` (`text t`). For `unfill`,
`undraw`, `unfilldraw` and `undrawdot`, redefine them to tag first and then
call the wrapped base macro with `withcolor background`. `erase` (`text t`)
tags `"erase"` and then expands `t _e_` as mfplain does. At `shipit`, the
walk writes `op` (`also` when untagged, e.g. `addto … also`) and `ordinal`
(the component index), then re-declares `string alm_op_[];` for the next
character.

- [ ] **Step 1: Write the failing tests** (`tex`, cmr10, one shared run)

```python
def test_ops_and_ordinals_cmr10(cmr10):
    for ch in cmr10.values():
        assert [i.ordinal for i in ch.items] == list(range(len(ch.items)))
        assert all(i.op for i in ch.items)
    delta = cmr10[1]
    assert [(i.op, i.sign) for i in delta.items] == [("fill", 1), ("unfill", -1)]
    o = cmr10[ord("o")]
    assert [i.op for i in o.items] == ["penstroke"]
    negs = [i for ch in cmr10.values() for i in ch.items if i.sign < 0]
    assert len(negs) == 119 and sum(i.op == "erase" for i in negs) == 118
    draws = [i for ch in cmr10.values() for i in ch.items if i.op == "draw"]
    assert len(draws) == 10 and all(i.kind == "stroke" for i in draws)
    I = cmr10[ord("I")]
    assert [i.op for i in I.items if i.sign < 0] == ["erase", "erase"]
```

`cmr10` is the conftest fixture (Task 1). Also update `tests/test_spy.py`'s record fixtures to the 6-field `ITEM`.

- [ ] **Step 2: Run** `pytest tests/test_mfrun.py tests/test_spy.py -v`. Expected: FAIL (`op` empty / ValueError on the record).
- [ ] **Step 3: Implement** the macros and the parser.
- [ ] **Step 4: Run** `pytest`. Expected: all pass, including every Phase 0 test (`test_metapost_tfm_metrics_equal_metafont`, `test_spy_geometry_matches_metafont_pixels`, `test_metapost_reads_the_vendored_sources`).
- [ ] **Step 5: Commit** "Logger: tag each component with its op and ordinal at paint time".

---

### Task 4: Bézier toolkit

**Files:**
- Create: `tools/geom/bezier.py`
- Test: `tests/test_bezier.py`

**Interfaces:**
- Produces:
  - `knots_to_segs(knots: list[Knot], cyclic: bool, scale: float) -> Segs`
  - `point(s: np.ndarray, t: float | np.ndarray) -> np.ndarray`, `deriv(s, t) -> np.ndarray`, `split(s, t) -> tuple[np.ndarray, np.ndarray]`, `subseg(s, t0, t1) -> np.ndarray`
  - `flatten(segs: Segs, steps: int = 16) -> np.ndarray` (polyline, closed if the last end equals the first start)
  - `unit_tangent(s, t, fallback: np.ndarray | None = None) -> np.ndarray`. It falls back to the control polygon, then to `fallback`, when the derivative vanishes (zero-length segments).
  - `fit_offset(s, r: float, k: int) -> Segs` (offset to the right of travel by `r`, `k` cubics)
  - `arc(c: np.ndarray, r: float, a0: float, sweep: float, m: int) -> Segs` (m cubics; zero length if `r == 0` or `sweep == 0`)
  - `fit_points(pts: np.ndarray, n: int) -> Segs` (n cubics through a sampled curve, ends exact)
  - `intersect(a: Segs, b: Segs, tol: float = 1e-6) -> list[tuple[int, float, int, float]]` (segment index and t on each)

`fit_offset` method: split `s` at equal t into k parts. For each part, fix
both endpoints at the exact offset and both tangent directions at the
source's. Pick the two tangent lengths by linear least squares against 16
exact offset samples, using chord-length parameters. `arc` uses the standard
`4/3·tan(θ/4)` handle length per sub-arc.

- [ ] **Step 1: Write the failing tests**

```python
def test_offset_of_line_is_exact():
    s = line(0,0,100,0)
    o = fit_offset(s, 5.0, 2)
    assert o.shape == (2,4,2) and np.allclose(o[..., 1], -5.0)  # right of +x travel is −y

def test_offset_of_quarter_circle_within_1e3_r():
    s = quarter_circle(100.0)              # standard 4-point cubic
    o = fit_offset(s, 10.0, 2)
    p = flatten(o, 64)
    assert np.abs(np.hypot(*p.T) - 90.0).max() < 0.05  # inner side, radius 90

def test_arc_on_circle_and_zero_radius():
    a = arc(np.zeros(2), 7.0, 0.0, np.pi, 2)
    assert np.abs(np.hypot(*flatten(a, 32).T) - 7.0).max() < 7e-3
    z = arc(np.array([3.,4.]), 0.0, 0.0, 1.0, 2)
    assert z.shape == (2,4,2) and np.allclose(z, [3,4])

def test_unit_tangent_of_zero_length_segment_uses_fallback():
    s = np.array([[1,1]]*4, float)
    assert np.allclose(unit_tangent(s, 0.0, fallback=np.array([0.,1.])), [0,1])

def test_intersect_two_lines():
    (i, ta, j, tb), = intersect(line(0,0,10,10)[None], line(0,10,10,0)[None])
    assert ta == pytest.approx(.5) and tb == pytest.approx(.5)
```

- [ ] **Step 2: Run** `pytest tests/test_bezier.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `tools/geom/bezier.py`.
- [ ] **Step 4: Run** `pytest tests/test_bezier.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** "Geometry: cubic toolkit with fixed-count offsets and arcs".

---

### Task 5: Pieces from fills and pen strokes

**Files:**
- Create: `tools/geom/outline.py`, `tools/geom/stroke.py`
- Test: `tests/test_stroke.py`

**Interfaces:**
- Consumes: Task 4.
- Produces:
  - `@dataclass Element: kind: str  # "seg" | "join" | "cap" | "cut"`; `src: int` (source segment or knot index; `-1` for cuts); `segs: Segs`.
  - `@dataclass Contour: elements: list[Element]` with `segs() -> Segs` (concatenated) and `area() -> float` (signed, from `flatten`).
  - `@dataclass Piece: ordinal: int; op: str; contours: list[Contour]`.
  - `@dataclass Outline: code: int; name: str; advance: float; pieces: list[Piece]` with `signature() -> tuple`: `tuple((p.ordinal, tuple(tuple((e.kind, len(e.segs)) for e in c.elements) for c in p.contours)) for p in pieces)`.
  - `Outline.polygons(steps: int = 16) -> list[np.ndarray]` (one closed polyline per contour, for `raster.winding`).
  - `fill_piece(segs: Segs, ordinal: int, op: str) -> Piece` (one element per source segment, `kind "seg"`).
  - `filldraw_piece(segs: Segs, r: float, k: int, m: int, ordinal: int, op: str) -> Piece`. Elements alternate `seg` (k cubics, outward offset) and `join` (m cubics, round, centred on the knot). `r == 0` gives the same element list with zero-length joins.
  - `draw_piece(segs: Segs, r: float, k: int, m: int, ordinal: int, op: str) -> Piece`, for open paths: right offsets, `cap`, reversed left offsets, `cap`; joins between segments on each side. A cyclic `draw` raises `NotImplementedError("cyclic draw")`.
  - `concave_knots(segs: Segs) -> list[int]`: knots where the turn goes against the contour's orientation by more than 1e-6 rad.
  - Outward means: to the right of travel when the source contour is counter-clockwise, to the left otherwise.

- [ ] **Step 1: Write the failing tests**

```python
def test_filldraw_square_area_is_minkowski_sum():
    p = filldraw_piece(square_segs(100), r=5.0, k=2, m=2, ordinal=0, op="filldraw")
    assert abs(p.contours[0].area()) == pytest.approx(100*100 + 4*100*5 + np.pi*25, rel=1e-3)

def test_null_pen_keeps_structure():
    a = filldraw_piece(square_segs(100), 5.0, 2, 2, 0, "filldraw")
    b = filldraw_piece(square_segs(100), 0.0, 2, 2, 0, "filldraw")
    assert sig(a) == sig(b)  # same elements and counts, joins zero length in b

def test_draw_open_line_is_stadium():
    p = draw_piece(line_segs(0,0,50,0), r=4.0, k=1, m=2, ordinal=0, op="draw")
    assert abs(p.contours[0].area()) == pytest.approx(50*8 + np.pi*16, rel=1e-3)

def test_zero_length_source_segment_is_finite():
    segs = square_segs(100, with_zero_length_at=2)
    p = filldraw_piece(segs, 5.0, 2, 2, 0, "filldraw")
    assert np.isfinite(p.contours[0].segs()).all()

def test_concave_corner_does_not_punch_a_hole():
    segs = l_shape_segs()                      # one concave knot
    assert concave_knots(segs) == [3]
    p = filldraw_piece(segs, 6.0, 2, 2, 0, "filldraw")
    box = (-10, -10, 110, 110)                 # the L (0..100) plus the pen
    out = winding(Outline(0, "", 0, [p]).polygons(), 1.0, box) != 0
    true = pen_cover(flatten(segs), True, 6.0, 1.0, box) | (winding([flatten(segs)], 1.0, box) != 0)
    assert not (true & ~out).any()
```

- [ ] **Step 2: Run** `pytest tests/test_stroke.py -v`. Expected: FAIL. The concave test is expected to fail even after Step 3 if the loop reverses.
- [ ] **Step 3: Implement** `outline.py` and `stroke.py`.
- [ ] **Step 4: If `test_concave_corner_does_not_punch_a_hole` fails,** apply the spec's candidate remedy: append a contour to the piece, a full circle of radius `r` (one `join` element, 4 cubics, `src` = knot index) at each concave knot, and make the test pass. Record in the ledger whether CM needed it; Task 9's tight check on real glyphs shows that.
- [ ] **Step 5: Run** `pytest tests/test_stroke.py -v`. Expected: PASS.
- [ ] **Step 6: Commit** "Geometry: pieces from fill, filldraw and draw with fixed element counts".

---

### Task 6: Engine assembly for positive paint

**Files:**
- Create: `tools/geom/engine.py`, `tools/check/compare.py`
- Test: `tests/test_engine.py`

**Interfaces:**
- Consumes: Tasks 3–5; `raster.paint`, `glyph_box`, `units_per_px`.
- Produces:
  - `@dataclass EngineConfig: k: int = 2; m: int = 2; n_cut: int = 2; n_dish: int = 4`
  - `build_outline(ch: Char, cfg: EngineConfig = EngineConfig()) -> Outline`. It works in units with the origin at the reference point. `advance = ch.w * units_per_px(ch)`. Dispatch by `op`:
    - `fill`, `penstroke`, `drawdot`, `also` → `fill_piece`
    - `filldraw` → `filldraw_piece` with the pen radius (0 for a null pen)
    - `draw` → `draw_piece`
    - negatives: `NotImplementedError` until Task 7
  - The pen radius is `major/2` from `Item.pen_shape()`, scaled to units.
- Also produces, in `tools/check/compare.py` (created here, extended in Task 9):
  - `boundary_distance(a: np.ndarray[bool], b: np.ndarray[bool], res: float) -> float`:
    the Hausdorff distance between the two images' boundary pixels (4-neighbour
    boundary), using `scipy.ndimage.distance_transform_edt`, divided by `res`.
  - `tight_distance(ch: Char, out: Outline, res: float = 2.0) -> float`, in units:
    `boundary_distance` of `paint(ch, res, box).ink` against
    `winding(out.polygons(), res, box) != 0`, with `box = glyph_box(ch, res)`.

- [ ] **Step 1: Write the failing tests** (`tex`)

```python
def test_boundary_distance_of_shifted_squares():
    a = np.zeros((40,40), bool); a[10:30,10:30] = True
    b = np.zeros_like(a); b[10:30,13:33] = True
    assert boundary_distance(a, b, res=1.0) == pytest.approx(3.0, abs=0.5)

@pytest.mark.parametrize("c", list("oHlI!-"))
def test_positive_only_glyphs_meet_tight_tolerance(cmr10, c):
    ch = cmr10[ord(c)]
    if any(i.sign < 0 for i in ch.items):   # drop negatives from both sides
        ch = dataclasses.replace(ch, items=[i for i in ch.items if i.sign > 0])
    assert tight_distance(ch, build_outline(ch)) <= 2.0
```

- [ ] **Step 2: Run** `pytest tests/test_engine.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `engine.py`, `compare.boundary_distance` and `compare.tight_distance`.
- [ ] **Step 4: Run** `pytest tests/test_engine.py -v`. Expected: PASS. If a glyph misses 2.0 units at the defaults, raise `k` or `m` in that test only and ledger the numbers. Task 11's sweep sets the real defaults.
- [ ] **Step 5: Commit** "Engine: outlines from positive paint, checked against the log".

---

### Task 7: Negative paint — overlap, holes, cuts

**Files:**
- Create: `tools/geom/negative.py`
- Modify: `tools/geom/engine.py`
- Test: `tests/test_negative.py`

**Interfaces:**
- Consumes: Tasks 4–6.
- Produces:
  - `overlap(piece: Piece, neg: Segs) -> tuple[bool, bool]` (`overlaps`, `contained`). It samples a 64×64 grid over the negative's bbox, as `analysis.classify_negative` does, with non-zero winding on the piece's polygons.
  - `add_hole(piece: Piece, neg: Segs) -> None`: appends a contour of the negative's segments, one `cut` element per segment, oriented opposite to the piece's outer contour.
  - `class CutError(ValueError)`.
  - `cut(contour: Contour, cutter: Segs, n: int) -> Contour`. It finds the cutter's boundary crossings with the contour, and needs exactly 2 (else `CutError`). Elements wholly inside the cutter are removed. Each element containing a crossing is truncated there and refitted to its own segment count (`arc` for joins and caps, `fit_offset`/`subseg` for segs). The cutter's stretch inside the contour is inserted as one `cut` element of `n` cubics (`fit_points` over 32 samples), keeping the contour's orientation.
  - `engine.build_outline` applies each negative item, in paint order, to every **earlier** piece it overlaps:
    - `contained` in that piece and not overlapping any other earlier piece → `add_hole`;
    - otherwise → `cut` on the contour it crosses.
    - It records `CutError`s on `Outline.unresolved: list[tuple[int, int, str]]` (negative ordinal, piece ordinal, reason) and leaves that piece uncut. Add that field to `Outline` (default empty).
    - Dish items are skipped here (Task 8).

- [ ] **Step 1: Write the failing tests**

```python
def test_hole_is_reversed_contour():
    p = fill_piece(square_segs(100), 0, "fill")
    add_hole(p, square_segs(20, at=(40,40)))
    assert len(p.contours) == 2 and p.contours[0].area() * p.contours[1].area() < 0

def test_cut_corner_off_square():
    c = fill_piece(square_segs(100), 0, "fill").contours[0]
    out = cut(c, square_segs(40, at=(80,80)), n=2)   # cutter covers the top-right corner
    assert abs(out.area()) == pytest.approx(100*100 - 20*20, rel=1e-3)

def test_cut_needs_two_crossings():
    with pytest.raises(CutError):
        cut(fill_piece(square_segs(100),0,"fill").contours[0], square_segs(10, at=(200,200)), 2)

def test_negative_does_not_cut_later_piece():
    ch = char_of([square_item(0, 0, 50, "fill", y1=50),
                  square_item(40, 0, 60, "erase", y1=50),
                  square_item(45, 0, 100, "fill", y1=50)])
    out = build_outline(ch)
    assert abs(out.pieces[0].contours[0].area()) == pytest.approx(40*50, rel=1e-3)  # cut
    assert abs(out.pieces[1].contours[0].area()) == pytest.approx(55*50, rel=1e-3)  # untouched

@tex
def test_delta_and_seven(cmr10):
    d = build_outline(cmr10[1]);  assert len(d.pieces[0].contours) == 2 and not d.unresolved
    s = build_outline(cmr10[ord("7")]); assert not s.unresolved
    assert tight_distance(cmr10[ord("7")], s) <= 2.0
```

- [ ] **Step 2: Run** `pytest tests/test_negative.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `negative.py` and the engine dispatch.
- [ ] **Step 4: Run** `pytest tests/test_negative.py tests/test_engine.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** "Engine: holes and single-piece cuts on earlier pieces".

---

### Task 8: Dish serifs

**Files:**
- Create: `tools/geom/dish.py`
- Modify: `tools/geom/engine.py`
- Test: `tests/test_dish.py`

**Interfaces:**
- Consumes: Task 7 (`cut` internals, `CutError`, `Element`).
- Produces:
  - `@dataclass Lens: tip_a: np.ndarray; tip_b: np.ndarray; curve: Segs  # 2 cubics, tip_a → tip_b; chord_y: float; below: bool`
  - `as_dish(it_segs: Segs) -> Lens | None`. A dish is a cyclic 3-segment path, two of whose knots share a y within 1e-6 units, joined by a straight segment (the chord). The third knot is off the chord. Knot order is not assumed (bottom lenses arrive reversed: `rev_`). `below` is True when the curve lies above the chord, i.e. a bottom serif.
  - `dish_cut(contour: Contour, lens: Lens, n: int) -> Contour`. It uses the same element rules as `cut`, with crossings taken against `lens.curve` only, never the chord. A lens tip within 1e-3 units of the contour counts as a crossing at that point (the zero-depth tips). It needs exactly 2 crossings, else `CutError`. The inserted `cut` element has `n` cubics fitted to `lens.curve` between the two crossings' x.
  - `engine.build_outline` routes dish items (`as_dish(...) is not None`) to `dish_cut` on every earlier piece they overlap, falling back to `cut` (with the event listed in `unresolved` as `"dish→cut"`) on `CutError`.

- [ ] **Step 1: Write the failing tests**

```python
def test_dish_detection_either_knot_order(cmr10):
    I = cmr10[ord("I")]
    lenses = [as_dish(knots_to_segs(i.knots, True, units_per_px(I))) for i in I.items if i.sign < 0]
    assert all(lenses) and sorted(l.below for l in lenses) == [False, True]

def test_dish_cut_on_flat_base():
    c = fill_piece(rect_segs(0, 0, 100, 30), 0, "fill").contours[0]
    lens = Lens(tip_a=np.array([-10., 0]), tip_b=np.array([110., 0]),
                curve=dish_curve(-10, 110, depth=2.0), chord_y=0.0, below=True)
    out = dish_cut(c, lens, n=4)
    assert abs(out.area()) == pytest.approx(100*30 - lens_area_between(lens, 0, 100), rel=1e-3)

def test_dish_cut_touching_tip_counts_as_crossing():
    c = fill_piece(rect_segs(0, 0, 50, 10), 0, "fill").contours[0]   # piece starts at the tip
    lens = Lens(np.array([0., 0]), np.array([120., 0]), dish_curve(0, 120, 2.0), 0.0, True)
    assert dish_cut(c, lens, 4) is not None

@tex
@pytest.mark.parametrize("c", list("HIilnm"))
def test_dished_glyphs_meet_tight_tolerance(cmr10, c):
    ch = cmr10[ord(c)]; out = build_outline(ch)
    assert not out.unresolved
    assert tight_distance(ch, out) <= 2.0
```

- [ ] **Step 2: Run** `pytest tests/test_dish.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `dish.py` and the engine routing.
- [ ] **Step 4: Run** `pytest tests/test_dish.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** "Engine: dish serifs as per-piece cuts along the base".

---

### Task 9: Checks — loose reference, topology, vanished features

**Files:**
- Modify: `tools/check/compare.py`
- Test: `tests/test_compare.py`

**Interfaces:**
- Consumes: Tasks 1, 6–8; `read_gf`, the `reference/` layout, `run_mf`.
- Produces:
  - `TIGHT_UNITS = 2.0`, `LOOSE_UNITS = 6.0`, `TIGHT_RES = 2.0`, `LOOSE_RES = 1.0`.
  - `topology(img: np.ndarray[bool]) -> tuple[int, int]` (components with 8-connectivity; holes = background components with 4-connectivity not touching the border).
  - `vanished(ch: Char, out: Outline, res: float = TIGHT_RES) -> list[int]`: ordinals of negative items whose `removed` mask, eroded by `ceil(TIGHT_UNITS*res)` px, still has ink in the engine raster.
  - `@dataclass GlyphCheck: name: str; tight: float; loose: float; topo_ok: bool; vanished: list[int]; unresolved: list; ok: bool`
  - `check_glyph(ch: Char, out: Outline, gf: GFChar | None) -> GlyphCheck`. Loose is the engine raster at `LOOSE_RES` against the GF bitmap at 2000 px/em (box from the GF box), and topology is compared against both references. `gf=None` skips the loose part (reported as `nan`, not ok).
  - `reference_gf(font: str, tmp: Path) -> GFFont`: `reference/<font>/<font>.gf` if present, else `run_mf(font, tmp, ppe=2000)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_topology_counts_holes():
    img = np.zeros((20,20), bool); img[2:18,2:18] = True; img[6:14,6:14] = False
    assert topology(img) == (1, 1)

def test_vanished_flags_missing_dish(cmr10):
    ch = cmr10[ord("I")]
    out = build_outline(ch)
    assert vanished(ch, out) == []
    assert vanished(ch, outline_without_negatives(ch)) == [i.ordinal for i in ch.items if i.sign < 0]

@tex
@pytest.mark.parametrize("c", list("HIilnm"))
def test_dished_glyphs_keep_their_dish(cmr10, c):
    ch = cmr10[ord(c)]
    assert vanished(ch, build_outline(ch)) == []

@tex
def test_check_glyph_cmr10_H(cmr10, cmr10_gf):
    g = check_glyph(cmr10[ord("H")], build_outline(cmr10[ord("H")]), cmr10_gf.chars[ord("H")])
    assert g.ok and g.loose <= LOOSE_UNITS and g.tight <= TIGHT_UNITS
```

`outline_without_negatives(ch)` is a test helper: `build_outline` of `ch` with its negative items removed. This is the anti-goal case: distances small, dish gone.

- [ ] **Step 2: Run** `pytest tests/test_compare.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions above.
- [ ] **Step 4: Run** `pytest`. Expected: all pass.
- [ ] **Step 5: Commit** "Checks: loose METAFONT reference, topology, no vanishing features".

---

### Task 10: Glyph identities and UFO output

**Files:**
- Create: `tools/build/glyphs.py`, `tools/build/ufo.py`
- Test: `tests/test_ufo.py`

**Interfaces:**
- Produces:
  - `glyph_identity(cmchar: str) -> tuple[str, int | None]` (glyph name, Unicode). `KeyError` on an unknown name.
  - `PHASE1_SCOPE: frozenset[str]` (cmchar names; exactly 91).
  - `write_ufo(font: str, outlines: list[Outline], path: Path, upm: int = UPM) -> None`.

Identity rules:
- `"The letter X"` → X, and `"The numeral N"` → N. Glyph names come from `fontTools.agl.UV2AGL`, else `uniXXXX`.
- Explicit table, cmchar name → code point:
  - Greek capitals: Gamma 0393, Delta 0394, Theta 0398, Lambda 039B, Xi 039E, Pi 03A0, Sigma 03A3, Upsilon 03A5, Phi 03A6, Psi 03A8, Omega 03A9.
  - Ligatures: ff FB00, fi FB01, fl FB02, ffi FB03, ffl FB04.
  - Dotless letters: i 0131, j 0237.
  - Accents: Grave 0060, Acute 00B4, Hachek (check) 02C7, Breve 02D8, Macron (bar) 00AF, Scandinavian circle 02DA, Cedilla 00B8, Circumflex (hat) 02C6, Dot 02D9, Long Hungarian umlaut 02DD, Tilde (squiggle) 02DC, Umlaut (double dot) 00A8.
  - Specials: German letter es-zet (sharp s) 00DF, The ligature ae 00E6, oe 0153, AE 00C6, OE 0152, Scandinavian letter o/slash 00F8, O/slash 00D8.
  - Quotes: Closing quotes 201D, Opening quotes 201C, Apostrophe 2019, Reverse apostrophe 2018.
  - Spanish open exclamation point 00A1, Spanish open question mark 00BF.
  - Dashes: En dash 2013, Em dash 2014.
  - ASCII: Exclamation point, Hash mark (number sign), Dollar sign, Per cent sign, Ampersand, Left/Right parenthesis, Asterisk, Plus sign, Comma, Hyphen 002D, Period, Virgule (slash), Colon, Semicolon, Equals sign, Question mark, At sign, Left/Right bracket.
  - cmr5's extras: Upward arrow 2191, Downward arrow 2193, Straight single quote 0027, Less than sign 003C, Greater than sign 003E.
- `Cross for Polish l and L` → (`"polishcross"`, None).
- Scope: the 52 letters, 10 numerals, the 19 `punct.mf` names, the 4 `romanp.mf` names (Dollar sign, Ampersand, Question mark, Spanish open question mark), the 5 `comlig.mf` names (Closing quotes, Hyphen, Opening quotes, En dash, Em dash), and `Uppercase Greek Delta`: 91 in all.

UFO: ufoLib2 `Font`. `info.unitsPerEm = 2000`, `familyName = "Almost Modern"`, `styleName = font`. Each segment is written as a `curve` point with two off-curves. Contour identifiers are `f"p{piece.ordinal}c{j}"`. Orientation is PostScript: reverse any outer contour with negative area, and any hole with positive area. Glyph `width = round(advance)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_identities():
    assert glyph_identity("The letter a") == ("a", 0x61)
    assert glyph_identity("Uppercase Greek Delta") == ("Delta", 0x394)   # AGL name
    assert glyph_identity("Cross for Polish l and L") == ("polishcross", None)
    assert len(PHASE1_SCOPE) == 91

@tex
def test_every_cmr10_and_cmr5_name_has_an_identity(cmr10, cmr5):
    for ch in [*cmr10.values(), *cmr5.values()]:
        glyph_identity(ch.name)

@tex
def test_ufo_round_trip_delta_orientation(tmp_path, cmr10):
    write_ufo("cmr10", [build_outline(cmr10[1])], tmp_path / "t.ufo")
    g = ufoLib2.Font.open(tmp_path / "t.ufo")["Delta"]
    areas = [signed_area(c) for c in g]          # fontTools AreaPen per contour
    assert len(areas) == 2 and max(areas) > 0 > min(areas)
    assert g.width == round(build_outline(cmr10[1]).advance)
```

- [ ] **Step 2: Run** `pytest tests/test_ufo.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `glyphs.py` and `ufo.py`.
- [ ] **Step 4: Run** `pytest tests/test_ufo.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** "UFO output with glyph identities and the Phase 1 scope".

---

### Task 11: Four-font check, k/m sweep, report, CI

**Files:**
- Create: `tools/check/phase1.py`, `notes/phase1-data.md` (generated)
- Modify: `.github/workflows/reference.yml`, `PLAN.md` (Phase 1 checkboxes)
- Test: `tests/test_phase1.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `FONTS = ["cmr10", "cmb10", "cmr5", "cmr17"]`, `ALLOWED_FLIPS = {("cmb10", "The letter a")}`
  - `@dataclass FontReport: font: str; checks: dict[str, GlyphCheck]; signatures: dict[str, tuple]; zero_length: int; overlapping_contours: int; ufo: Path`
  - `check_font(font: str, cfg: EngineConfig, tmp: Path, out_dir: Path) -> FontReport` (the whole font goes into the UFO; only `PHASE1_SCOPE` gets `GlyphCheck`s)
  - `signature_flips(reports: list[FontReport]) -> list[tuple[str, str]]`: (font, name) pairs whose signature differs from cmr10's, for names in scope that are present in both fonts, minus `ALLOWED_FLIPS`.
  - `sweep(fonts: list[str], ks: list[int], ms: list[int], tmp: Path) -> list[tuple[int, int, float, int]]`: (k, m, worst tight distance in scope, total point count).
  - CLI: `python -m tools.check.phase1 [--sweep] [--out notes/phase1-data.md] [--ufo-dir build/phase1]`. It exits 1 if any in-scope glyph is not `ok` or any flip remains.

- [ ] **Step 1: Write the failing tests**

```python
def test_signature_flips_skip_missing_and_allowed():
    # fake_report(font, {name: signature}) builds a FontReport with only signatures
    r10 = fake_report("cmr10", {"The ligature ff": SIG_A, "The letter a": SIG_A})
    r5  = fake_report("cmr5",  {"Upward arrow": SIG_B})                 # no ff in cmr5
    rb  = fake_report("cmb10", {"The ligature ff": SIG_A, "The letter a": SIG_B})
    assert signature_flips([r10, r5, rb]) == []

@tex
def test_cmr10_scope_passes(tmp_path):
    rep = check_font("cmr10", EngineConfig(), tmp_path, tmp_path / "ufo")
    bad = {n: c for n, c in rep.checks.items() if not c.ok}
    assert bad == {}
```

- [ ] **Step 2: Run** `pytest tests/test_phase1.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `phase1.py`. The report lists, per font:
  - worst and median tight and loose distances, and the glyphs that fail;
  - `unresolved` events, flips, zero-length segment and overlapping-contour counts;
  - the concave-corner remedy count, if Task 5 added one.
- [ ] **Step 4: Run the sweep** `python -m tools.check.phase1 --sweep --out notes/phase1-data.md` with `ks=[1,2,3,4]`, `ms=[1,2,3]` on cmr5 and cmr10. Set `EngineConfig`'s defaults to the smallest (k, m), by total point count, that meets `TIGHT_UNITS`. If none does, stop: the tolerance is the maintainer's call (spec §4). Report the sweep table and wait.
- [ ] **Step 5: Run** `python -m tools.check.phase1 --out notes/phase1-data.md`. Expected: exit 0, all 91 scope glyphs ok at all four fonts, and no flips besides cmb10 `a`. Fix failures under superpowers:systematic-debugging. A failure the engine can't meet within the spec is a ruling to ledger and report, not a tolerance change.
- [ ] **Step 6: CI.** In `reference.yml`, after the reference build step, add `python -m tools.check.phase1 --out phase1-data.md --ufo-dir build/phase1`, and upload `phase1-data.md` and `build/phase1` as an artifact named `phase1`.
- [ ] **Step 7: Run** `pytest`. Expected: all pass.
- [ ] **Step 8: Commit** "Phase 1 check across cmr10, cmb10, cmr5 and cmr17, in CI". Then push, and watch the run with `gh run watch`. Expected: green.

---

### Task 12: `floor`/`ceiling` audit (spec §6)

**Files:**
- Create: `notes/phase1-floor-ceiling.md`
- Test: `tests/test_floor_ceiling_audit.py`

**Interfaces:**
- Produces: a notes table with one row per call site: `| file:line | expression | effect | can change shape or branch as parameters move? | Phase 2 action |`. Plus any sites carried from Task 2's outcome (b).

- [ ] **Step 1: Write the failing test**

```python
IN_SCOPE = ["cmbase", "roman", "romanu", "romanl", "greeku", "romand", "romanp",
            "romspl", "romspu", "punct", "accent", "romlig", "comlig", "romsub"]

def test_audit_covers_every_site():
    sites = {f"{f}.mf:{n}" for f in IN_SCOPE
             for n, line in enumerate((KNUTH / f"{f}.mf").read_text().splitlines(), 1)
             if re.search(r"\b(floor|ceiling)\b", line.split("%")[0])}
    assert len(sites) == 15
    rows = set(re.findall(r"^\| `?(\w+\.mf:\d+)`? \|", AUDIT.read_text(), re.M))
    assert rows == sites
```

- [ ] **Step 2: Run** `pytest tests/test_floor_ceiling_audit.py -v`. Expected: FAIL (no notes file).
- [ ] **Step 3: Write the audit.** For each site, read the macro and its callers. Say what is rounded, and whether a change in parameters can move the result across an integer step in a way that changes a shape's structure (a branch, a knot count) rather than only its size. Mark those for Phase 2's structure scan.
- [ ] **Step 4: Run** `pytest tests/test_floor_ceiling_audit.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** "Audit of floor/ceiling sites in the roman programs". Tick the Phase 1 boxes in `PLAN.md` that are now done, in the same commit, and push.
