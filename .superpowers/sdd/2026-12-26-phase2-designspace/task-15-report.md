# Task 15 report: wdth 80–135 and re-placement

(The write to the shared checkout's `.superpowers/sdd/…/task-15-report.md` was refused because this agent is isolated in its worktree, so this copy is at the same path inside the worktree. It is not committed.)

Status: **blocked at placement, for Jon.** The axis, the tests, the deviations
register and the branch boxes are done and committed. `place --fixed` stops
before building anything: fl and ffl can't be planned across the starting
masters. Following the brief, I did not add masters or change shapes, and I
did not commit masters.json, placement.md, phase2-data.md or placement figures.

Branch: `worktree-agent-a38a417ca01c0ba25`, commits `phase-2..1a4bffb`, five of them:

- `4e30283` wdth 80–135 (Jon, 2026-12-29): AXES, and the tests that meant the ends
- `65f4942` ACCEPTED_INTERIOR: the g at 800/90/5/−6 is no longer a test point; gone
- `a63e9d2` Deviations register measured at the 80–135 box's corners
- `2c491c1` Branches mapped over wdth 80–135: new a and 7 boxes
- `1a4bffb` Spec: the 73-master placement is of the 90–125 box; re-placement open

## 1. Each 90/125 decision

**Moved to the new ends.** Each of these meant "the end of the range". Where it
could, the code now reads the ends from `AXES`.

| where | was | now |
|---|---|---|
| `tools/space/axes.py` `AXES["wdth"]` | (90, 125) | (80, 135), citing Jon 2026-12-29 |
| `tests/test_axes.py` AXES assert | 90–125 | 80–135 |
| `tests/test_axes.py` `HEAVY_BIG` (the heavy, large corner) | 800/125/24 | 800/`AXES` max/24. `o#` doesn't depend on wdth, so the test means the same thing |
| `tests/test_axes.py` overshoot-continuity loop `(90,24),(125,24)` | wdth ends | `AXES` ends |
| `tests/test_generate.py` `HEAVY_BIG` | 800/125/24 | 800/135/24 (the corner; same `o#`) |
| `tests/test_plan.py` `CORNERS` ("the box's corners") | 90/125 | 80/135 |
| `tests/test_measure.py` clamp into the box (switch-rule instance test) | 90–125 literals | `AXES` |
| `tests/test_place.py` grid-scalar test ("wdth max, slnt min, mid wght") | 550/125/5/−12 | 550/`AXES` max/5/−12 |
| `tests/test_place.py` Sobol pin | wdth 99.88 | 95.53: the same unit sample scaled into 80–135 |
| `tests/test_variable.py` rule grid over wdth | 90…125 | 80, 90, 100, 110, 115, 120, 125, 135 (adds the ends) |
| `tests/test_variable.py` `uncovered_axis_ends` expectations and corners | 90/125 | 80/135 |
| `tests/test_variable.py` spaces test and GSUB test corner points | 800/125/… | 800/135/… |
| `tests/test_size_report.py` panel ends, specimen row | 90/125, 125 | 80/135, 135 |
| `tools/space/figures.py` `grid_rows` width row (and the slnt row) | 125 (−12) | `AXES` max (`AXES` slnt min) |
| `tools/space/deviations.py` `locations()` corners, module doc, watch-list and method text, `FOCUS` of the overshoot figure | 90/125 | `AXES` (new `_box_text()`); `tests/test_deviations.py` follows and now checks the 8 corners against `AXES` |
| `tools/space/branches.py` slant subset `(90,100,115,125)` and its report text | ends | `SUBSET_WDTH` = (`AXES` min, 100, 115, `AXES` max) |
| `tools/space/branches.py` `GRID_WDTH` | 90, 97.5, 100, 107.5, 115, 122.5, 125 | 80, 85, 90, 97.5, 100, 107.5, 115, 122.5, 125, 130, 135. I kept the old values so the old and new boxes compare point for point, and filled the new bands at a 5-unit step. `tests/test_branches.py::test_grid` follows (21 × 11 × 17) |
| PLAN.md axis ranges; the spec's axis table and decisions list | 90–125 | 80–135, citing Jon 2026-12-29 |

**Kept as "that value".** Each of these is a place where something was seen,
or the input of a figure Jon already reviewed:

- `tests/test_plan.py:184` (800, 90, 24, 0): a place where `o#` < 0 (the same at every wdth).
- `tests/test_overlay.py` 800/90/5 and 800/90/24: where the y's and g's bulb misses.
- `tests/test_generate.py` `FAILED_BEFORE_FLOOR`: Task 6's historical list. Only its comment changed ("the grid as it was then").
- `tests/test_size_report.py` fake placement results: they are inside the box either way.
- The `tests/test_measure.py` / `tests/test_place.py` accept-interior tests: they keep 800/90/5/−6 as a stand-in via monkeypatch (see §3).
- `tools/space/deviations.py` bulb-cut rationale: the "y at 800/90/5, g at 800/90/24" record is history.
- `tools/space/review_figures.py` (HEAVY, APEX_CORR_LOC, WIDTH_ADJ_LOC, `corners()`), `tools/space/decision_figures.py` and `tools/space/extrapolation.py`: they reproduce figures Jon reviewed. I only corrected the comment "least in the box", which now says "as reviewed (90–125)".

**Floors and reaches.** `apex_zero_wght`, the hairline floor and the overshoot
floor don't depend on wdth, so their reaches are unchanged. The deviations
register changed, so I regenerated it (12:49 wall):

- Each deviation has the same glyph and location counts as before: hairline 83, overshoot 63, apex 9, bulb-cut 2, bulb-nick 3, shipped 98 glyphs. The magnitudes at the corners moved; for example, the hairline floor's largest ink added went from 13682.9 to 14101.5 u².
- The watch list has the same four parameters, with the same "N of 16 box corners".
- `width_adj#` now reaches −29.4 units at 300/135/5 (was −27.6 at 125).
- `stem_corr#`, `apex_corr#` and `o#` keep their values; their extremes are now labelled at wdth 80.
- No new parameter changes sign.

## 2. Branch boxes

`python -m tools.space.branches` over 3927 slnt-0 grid points:

- Failed locations: 0.
- Slant keeps 200 of 200 pairs on their side.
- Every anchor stays on Knuth's side.

The boxes changed. New rules.json:

| glyph | box | wght | wdth | opsz |
|---|---|---|---|---|
| a | 1 | 487.5–800 | 80–103.75 | 5–13.32 |
| a | 2 | 612.5–800 | 80–118.75 | 5–24 |
| a | 3 | 687.5–800 | 80–135 | 5–11.5 |
| 7 | 1 | 300–800 | 118.75–135 | 5–9.75 |
| 7 | 2 | 300–800 | 127.5–135 | 5–24 |
| 7 | 3 | 412.5–800 | 103.75–135 | 5–7.25 |

New flips in the bands, compared with Knuth's side at the old ends:

- **7, wdth 130–135: a new region.** Knuth's 7 takes the beak extension at opsz 8.5–24 for every weight, 300–800. That is 184 grid points that differ from wdth 125, which has side 1 only at small sizes. The fit spends a whole box on it (wdth 127.5–135, all opsz).
- **7, wdth 80–85:** the small beak region at opsz 5–5.5 shrinks. 17 points go back to side 0.
- **a, wdth 80–85:** the foot reaches lower weights, down to wght 425 (41 points to side 1).
- **a, wdth 130–135:** the foot needs wght ≥ about 700 (60 points to side 0).

These are continuations of Knuth's a test (`hair#+.5stem#>1.5u#` moves with u#).

Where the rule disagrees with Knuth's side:

| glyph | whole grid (of 3927) | old (of 2499) | inside 90–125 now | inside 90–125 before |
|---|---|---|---|---|
| a | 292 | 175 | 195 | 175 |
| 7 | 274 | 160 | 219 | 160 |

Inside 90–125 the new rule moves at 242 (a) and 269 (7) grid points. Most of
that is in boxes' wdth edges: 111.25 → 103.75/118.75.

The evidence comes from the `--no-scan` run, so the committed `branches.md` says
"Structure scan: not run":

- The scan covers only Knuth's range, which the widening doesn't touch.
- Its cached signatures are stale: `tools/geom` changed after the last scan.
- I estimated about an hour to rebuild them.

I stopped the first run, which had started that scan; the rules it wrote are
byte-identical to the `--no-scan` run's. The grid figure is
`notes/evidence/phase2/branches.png`.

## 3. Placement

`python -m tools.space.place --fixed --workers 12` ran 21:52 wall and exited 2:

> stopped: the starting masters can't be planned: f_l: PlanError: The ligature fl: item 13 cuts differently … f_f_l: PlanError: The ligature ffl: item 18 cuts differently …

The failing masters are the grid masters at wght 800 wdth 80 opsz 10, at slnt 0
and −12. In them, the l's foot-serif dish erase cuts one more piece than at the
default. That erase is fl's item 13 and ffl's item 18. At heavy, narrow widths
the f's and the l's foot serifs run into one slab, and the erase (x 111–236 at
800/80/10) overlaps the f's right serif half (x 57–118).

I planned each glyph against DEFAULT alone (probe in the scratchpad, not committed):

- Fails at wght 700–800 with wdth 80–85 around opsz 8–17, and also at 800/90/12, inside the old box.
- Passes at wdth ≥ 90 for opsz 8 and 10, and at opsz 5–7 and 24.

The 90–125 placement escaped it only because no master sat in that pocket.
Figure (not committed): `/private/tmp/claude-501/s/697194649659/scratchpad/fig/fl-dish.png`.

So, against what the brief asked me to report:

- **Anchors exact:** not measured. Nothing was built, so this isn't an anchor failure or a build bug.
- **Interior points over 80 units:** not measured.
- **B/glyph against 7248:** not measured.
- **The accepted g:** 800/90/5/−6 is no longer a test point. The edge midpoints' wdth values are now 80, 107.5 and 135, and the Sobol points are rounded off it. I removed the entry. `ACCEPTED_INTERIOR` is now empty, and a new test requires every entry to be a test point. The new corner 800/80/5/−6 has not been measured, and I added no exception for it.

Options for Jon. All of them change something in the design, so I took none:

- (a) A plan or engine change that lets an erase cut a piece in some masters and only touch it in others. It would be zero-length elsewhere, like the never-delete rule for elements.
- (b) A third switch rule for fl/ffl, like the a and the 7.
- (c) A registered deviation that keeps the l's dish erase off the f's serif.
- (d) Leave the narrow heavy middle sizes out of the box (wdth min back towards 90).

## 4. Tests

- `pytest -m "not tex"` on the whole suite (after the code changes, before the evidence runs): **621 passed, 216 deselected** (31 s).
- The touched files with the TeX tests (test_axes, test_branches, test_generate, test_plan, test_deviations, test_measure, test_place, test_size_report, test_variable): **341 passed, 1 warning** (22:35). The warning is the two-master fixture's expected "no master at … wdth=80 (min), wdth=135 (max) …".
- I did not run the whole TeX suite.
- Each test change was made red first, then green: the AXES assert, `test_grid`, `test_every_accepted_interior_point_is_a_test_point`, the overshoot-focus test, and the Sobol pin.

## 5. Concerns

- **The head is now inconsistent until placement is redone.** AXES is 80–135, but `sources/designspace/masters.json`, `notes/evidence/phase2/placement.md` and `notes/phase2-data.md` are still the 90–125 placement. The committed masters don't reach wdth 80/135: the build will warn of uncovered axis ends, and the 90/125 masters are interior. CI's `place --from-committed --strict` will most likely fail on this branch, so it shouldn't merge into main as is.
- The fl/ffl pocket at 800/90/12 is inside the old box, so the shipped 90–125 font interpolates across a structure change there. The 80-unit check didn't flag it, but it's real.
- The branch scan section of `branches.md` now says "not run" (see §2).
- The `overshoot-floor-probe.md` and `apex-floor-probe.md` evidence is still from the 90–125 box's 16 corners. Those were the decision runs, so I didn't regenerate them.
- In 90–125 the switch rules now disagree with Knuth's side at more points (a 195 vs 175, 7 219 vs 160), because the fit spends boxes on the new bands. That is allowed, since between anchors the rule is compared with the forced branch.

## Round 2 (Jon chose option (a): the zero-length piece, 2026-12-29)

Status: **done.** The placement on 80–135 is built, measured and committed.

Commits on top of `1a4bffb`, ending at this report's commit:

- `160e0f9` Plan: a dish that misses a piece in some masters cuts it at zero length
- `eb76d7b` Placement on the 80–135 box: 73 masters, every anchor exact, 4 points over 80
- `11e5bb6` Spec: the 80–135 placement's results, and the zero-length dish (Jon)
- this report

### The engine and plan change

`GlyphPlan.zero_dishes` maps (dish ordinal, piece) to a place, (element, end
or start). `make_plan` adds an entry when a dish's lens cuts a piece in some
masters and leaves it untouched in the others. "Untouched" means no action
there at all, not even a failed cut. Any other mismatch still raises
PlanError.

The place is the end of the last element any cutting master's crossing
enters. If that element is a join or cap, it is the start of the next
element instead, so nothing is refitted as an arc. This puts the place
inside the stretch the cutting masters take away.

Masters the lens misses get `Action("zero", …)`. That applies
`dish.zero_dish`, which is `negative.splice_planned` (the never-delete
code) with the cut element as n_dish cubics at one point. The plan's
stretch keeps every element whole or at zero length, so the curve stays
exactly the master's own: splitting at a cubic boundary uses `subseg` at
t = 0/1, which is exact.

Zero masters take no part in the dish-tip and knot-snap decisions. Ties go
to the default if it cuts, else to the first cutting master. The cutting
masters keep the existing path unchanged. Nothing else changed: this is not
a deviation, and Knuth's shapes are untouched.

For fl and ffl, piece 8 is the f's right foot-serif half. The cutting
masters enter at element 4 (a seg) and leave at element 6 (the f-dish's cut
element). The zero place is the end of element 4.

### Tests

New TeX tests in `tests/test_plan.py`, parametrized over fl (item 13) and
ffl (item 18) at DEFAULT, 800/80/10 and 800/90/12. They were red first,
failing with "item 13 cuts differently", and are green now. They check:

- the plan exists;
- exactly one zero_dishes entry for that item;
- all three masters have equal signatures;
- the default's dish element is zero length and the narrow heavy masters' is not;
- the default's piece, with zero-length cubics stripped, is cubic for cubic its uncut contour (to 1e-9; built with the plan minus `zero_dishes`, lines and drops left out);
- every master is within TIGHT_UNITS of its own paint, and nothing is unresolved.

Results:

- `tests/test_plan.py`, `test_engine.py`, `test_dish.py`, `test_negative.py` and `test_masters.py`, with TeX: **205 passed** (19:34, run alongside the placement). This includes the existing never-delete and plan tests.
- The whole non-TeX suite: **621 passed**.

### Placement

`python -m tools.space.place --fixed --workers 12` ran 1:08:20. The steps
took: plan 1412 s, build 1773 s, measure 912 s. There were 73 masters: the
{min, default, max} grid (54) with wdth 80/100/135, plus the 19 anchors off
it.

- **Anchors:** all 21 exact; no anchor has a failure, and the worst glyph distance is 2.0 units.
- **Interior points over 80 units** (4 of 133; no masters and no exceptions added):

  | point | location | glyph | units |
  |---|---|---|---|
  | edge midpoint | wght 550 wdth 80 opsz 5 slnt 0 | percent | 82.01 |
  | edge midpoint | wght 550 wdth 80 opsz 5 slnt −12 | percent | 81.51 |
  | edge midpoint, the new corner | wght 800 wdth 80 opsz 5 slnt −6 | g | 99.77 |
  | Sobol | wght 722.45 wdth 92.21 opsz 5.81 slnt −3.33 | two | 93.69 |

  The g is the same failure Jon accepted at 800/90/5/−6 (96.47 there), now 99.77 at the moved edge.
- **Size:** WOFF2 1015440 B, **7635 B/glyph** against 7248 before (+5.3%). gvar 2654988 B.
- **Committed:** masters.json, placement.md, phase2-data.md, and the figures (error-map.png, masters.png, specimen-grid.png, size.md) from `python -m tools.space.figures --placement build/place/placement.pkl --no-upm`.

### Concerns

- The 4 interior failures are Jon's call. CI's `place --from-committed --strict` will fail on them, because `ACCEPTED_INTERIOR` is empty and the brief forbade exceptions.
- The branch structure scan in `branches.md` is still "not run" (Round 1, §2).
- The floor-probe evidence files are still from the 90–125 box (Round 1, §5).
- The zero-length dish handles only dish cuts that miss a piece outright. A plain cutter that differs in which pieces it touches, or a cut that fails in one master, still raises PlanError, as instructed.

## Round 3: Jon's four exceptions (Jon, 2026-12-29)

Jon accepted the four interior points over 80 units; per-glyph masters stay
in PLAN Phase 3.

### Code (test-first)

`measure.ACCEPTED_INTERIOR` now holds four entries, commented "Jon,
2026-12-29; per-glyph masters later (PLAN Phase 3)". Each ceiling is the
measured value rounded up to the next whole unit:

| glyph | location | measured | ceiling |
|---|---|---:|---:|
| percent | 550/80/5/−12 | 81.51 | 82 |
| percent | 550/80/5/0 | 82.01 | 83 |
| g | 800/80/5/−6 | 99.77 | 100 |
| two | 722.45/92.21/5.81/−3.33 (Sobol; the exact `Location` from `test_points()`) | 93.69 | 94 |

Test changes:

- `test_every_accepted_interior_point_is_a_test_point` is kept.
- New `test_accepted_interior_is_jons_four` pins the table.
- `test_accepted_interior_is_capped` now runs over the four real entries. For each, it checks that the measured value is accepted, and that these are not: the ceiling + 0.5, another glyph, opsz + 1, and a non-interp failure.
- `test_place::test_strict_passes_only_the_accepted_interior_point` uses the real g entry (99.77 passes, 100.5 fails) and no longer monkeypatches.

All of these were red before the entries were added.

### Re-measure

`python -m tools.space.place --from-committed --strict --workers 12` exited 0:
"133 of 133 points pass", "ok: every anchor exact, the TTF as committed".
WOFF2 1015440 B, 7635 B/glyph, unchanged. Steps: build 1448 s, measure
903 s. The measurement cache missed because its key includes the measure
code's digest, and `measure.py` changed.

### Notes

`--from-committed` writes its reports only to `build/place/committed/`; a
test enforces that. I copied those two reports over
`notes/evidence/phase2/placement.md` and `notes/phase2-data.md`, which now say
"Generated by `... --from-committed`". Against the `--fixed` versions they
differ only in that line, the counts (0 failing, 133 of 133), and the four
rows, which read "accepted by Jon: ... accepted to N (ACCEPTED_INTERIOR)".
Figures were regenerated from `build/place/placement.pkl`.

The error map's ring was drawn from `worst > INTERP_UNITS`, so the
accepted points still showed as failures. A new `figures.ring()` (tested in
`test_size_report.py`) now gives them an amber ring, and the legend reads
"over 80 units, accepted by Jon". Both percents are visible on the wdth 80
panels. The g and the two lie between the drawn planes; the title gives
the worst of those as 100. `masters.png`, `specimen-grid.png` and `size.md`
are byte-identical.

The spec's
decision bullet now has 73 masters, 7635 B/glyph (3.1×) and the four accepted
points with their ceilings. PLAN Phase 3's size line now reads 7.6 KB / 3.1×.

### Tests

- `test_measure.py` and `test_place.py` with TeX: **61 passed** (1 expected warning).
- The whole non-TeX suite: **626 passed**.

### Commits

- `1e22f47` ACCEPTED_INTERIOR entries and tests
- `cd91a89` error-map ring
- `6f61e3d` notes and error-map.png
- `e3908fe` spec and PLAN

### Concerns

- The committed notes now say "Generated by `... --from-committed`" rather than `--fixed`. A later `place --fixed` would rewrite them identically, apart from that line.
- Any change to `measure.py` invalidates the measurement cache, so a `--from-committed` run takes about 40 minutes: build 24 min, measure 15 min.
- Unchanged from Round 2: the branch structure scan is still "not run", and the floor-probe evidence is still from the 90–125 box.
