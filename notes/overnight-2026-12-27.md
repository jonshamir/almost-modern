# Overnight, 2026-12-27/28

Phase 2 work done while Jon was asleep, on branch `phase-2`. Nothing went to `main`.

## Jon's decisions (2026-12-28)

| # | item | decision |
|---|---|---|
| 1 | Overshoot floor (1 unit) | pending: figure across weights requested |
| 2 | Negative parameters (`apex_o#` etc.) | pending: figure across weights requested |
| 3 | Space glyph | fixed ¼ em (500 units), plus no-break space (Task 10c) |
| 4 | Vertical metrics | TeX's strut: 1700 / −700, gap 0, all three tables; xHeight/capHeight from Knuth (Task 10c) |
| 5 | Size over budget | accepted for now |
| 6 | Reference-gap rule (ref_loose + 2) | ok |
| 7 | `cut_corners` by majority | keep |
| 8 | UPM | 2000, keep for now |
| 9 | Remote `phase-1` branch | deleted (already in main) |

Explainer: notes/evidence/phase2/decisions/review-*.png (script `tools/space/review_figures.py`).

## For Jon (morning)

1. **Overshoot floor (provisional, needs your yes or no).**
   - **What happens.** Knuth's overshoot `o#` extrapolates below 0 at wght ≳ 730, opsz 24. A serif erase guarded by `if drop>0` (cmbase.mf:71 for the i's upper serif in fi and ffi, cmbase.mf:83 for d and u) is then skipped. fi, ffi, d and u lose one painted piece at those corners, so their masters can't be made compatible.
   - **What I did.** I floored `o#` at 1 unit (of 2000) everywhere, as a registered deviation (`overshoot-floor`, notes/deviations.md). None of Knuth's 21 fonts change; their `o#` is at least 22 units.
   - **Why 1 unit, not 0.** At exactly 0 the erase comes back but has no height, so the plan still sees a different structure. Any small positive floor (0.1 to 8 units, tested) makes all four glyphs compatible. At the corner, 63 glyphs change there, by at most 7.2 units, as slivers along round strokes (Θ most). fi, ffi, d and u now plan compatibly across all 20 test masters.
   - **The alternative.** Narrow the wght/opsz box so that corner isn't reached.
   - **To revert.** Remove one register entry.
2. **Watch list: other parameters that go negative at the box corners** (not changed, for you to judge; details in notes/deviations.md):
   - `apex_o#`, down to −10.8 units at wght 800 opsz 24: the apexes of A, Δ, Λ and 4 dip below cap height, and the points of v and w lift above the baseline.
   - `apex_corr#`, down to −33 units at wght 300 wdth 90 opsz 5: the diagonals' edges cross at the apex, and the y's construction test may flip.
   - `width_adj#`, down to −27.6 units at wght 300 wdth 125 opsz 5: E, F, Γ and others get wider or narrower.
   - `stem_corr#`: negligible.
3. **No space glyph.** Knuth's text fonts have no `space` glyph (TeX makes spaces from glue), so the font has none either. A usable font needs one. Its width (e.g. Knuth's `space#` parameter, which varies with the axes) is your call, and it would go in the deviations register.
4. **Vertical metrics** (ascender, descender, line gap) are ufo2ft's defaults for now. Deriving them from Knuth's parameters (`asc_height#`, `desc_depth#`, ...) is planned but not decided.
5. **Size budget vs. exact anchors.** Task 12 estimates that keeping all 21 Knuth fonts exact needs about 2,800+ bytes of WOFF2 per glyph, over the ~2,500 budget. Per your rule, anchors win: the placement keeps adding masters until every anchor is exact, then reports the overage. The way to get back under budget is sparse masters, meaning per-glyph masters only where a glyph needs them. varLib supports that, but it isn't built. Your call whether to pursue it now or accept the overage for Phase 2.
6. **Integer rounding at the masters: fixed, at a size cost.** Rounding outline coordinates to whole units opened a pinhole in Σ, a slit between B's bowls, and pushed some bold glyphs past the 2-unit tolerance. Task 10b writes the rounded coordinates itself and checks every glyph against the paint, nudging a point to its other neighbouring integer (never more than 1 unit) where rounding opens a gap. No shape change. Cost: the font grows about **19%** (finer curve conversion plus exact deltas). Two size levers remain if the budget matters (per-glyph curve tolerance; delta optimisation at zero error). Separately, at cmr12, cmsl12 and cmbx5 Knuth's METAFONT bitmap and the MetaPost paint disagree by more than the 6-unit loose tolerance (cmr12 B, cmsl12 B, cmbx5's 15 glyphs), so no outline can pass the loose check there, Knuth's own included. That's a reference/check problem, not a font problem; I'll propose a fix after review.
7. **`cut_corners` by majority (Task 7).** Where a cut crosses near a knot, the plan keeps the corner most masters keep, not always the default's. Using the default's put fl 28.8 units off at wght 300 opsz 5 slnt −12. This is an engineering call, mentioned so you know.

## What landed

| task | what | result |
|---|---|---|
| 6b | Departures register, hairline floor, bulb cut and nick fill | reviewed; notes/deviations.md |
| P | Parallel generation (`tools/space/pool.py`) | reviewed |
| 2b | The a's foot hook reaches its advance | reviewed |
| 6 (refit) | a/7 switch rules, up to 3 boxes per glyph | disagreements with Knuth's test: a 335 → 175, 7 359 → 160 of 2,499; all anchors on Knuth's side. Figure: notes/evidence/phase2/branches.png |
| 8 | Line segments and a/7 alternates in the UFO | reviewed |
| 7 | Structure plan: decisions made once across masters | points 44,223 → 14,998 (34%); all glyphs compatible and within tolerance in 20 masters, except fi, ffi, d and u (see item 1). Figure: notes/evidence/phase2/points.png |
| 6c | Overshoot floor (1 unit) | reviewed; 63 glyphs at 2 of 31 locations change, no anchor changes |
| 9 | Masters with both a/7 constructions | reviewed |
| 10 | Variable-font build, reproducible | reviewed |
| 11 | Measurement of any point in the space | reviewed |
| 12 | Master placement loop (code) | reviewed; real run not started yet |
| 13 | Size report and figures; UPM 1000 vs 2000 | reviewed; UPM 1000 saves 15% WOFF2 but 94/256 comparisons exceed 2 units (vs 6) |

## First variable font

notes/evidence/phase2/variable-specimen.png: a two-master test build (Regular 10 + Bold 10), shaped by HarfBuzz. The `a` switches to Knuth's bold construction between wght 500 and 550, per the rule.

## In progress

- Task 10b (rounding fix) is in review. Once it merges, the real placement run starts (about 8 h), then the final figures.
