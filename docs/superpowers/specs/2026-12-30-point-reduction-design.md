# Phase 3: point reduction

Status: approved ordering, 2026-12-30 (Jon). Parent: PLAN.md Phase 3.
Runs in parallel with `2026-12-30-browser-text-design.md` on its own branch;
per-glyph masters come after this, because this changes how much of the
tolerance each glyph has left.

## Intent

Cut the variable roman's points and bytes without moving any anchor off
Knuth: the 73-master font is about 1 MB of WOFF2 (7.6 KB a glyph against the
2.5 KB budget). The measurement spike (`notes/phase3-point-reduction.md`,
`tools/check/point_reduction.py`) found about −27% points and −19% WOFF2 with
every anchor passing, from three steps, with TrueType kept.

## Goals

In this order, each step measured on the whole font before the next:

1. **Refit runs of cubics** at 0.25 units before curve conversion: fewer,
   longer segments. Measured −4.7% WOFF2 alone, no new failures.
2. **cu2qu tolerance per glyph**, chosen in the real build with the rounding
   repair: try 1 unit, then 0.5, then 0.25 (today every glyph is 0.25), and
   keep the loosest at which the glyph passes everywhere it is checked. Not
   above 1: at 2 units the repair strains (7–15× slower, unresolved
   defects). The spike's −15% (−19% after step 1) came from a proxy without
   the repair; the real numbers are the deliverable.
3. **Drop implied, collinear and coincident points** as a last pass. Exact
   at every master; costs nothing.

Then the k/m sweep (carried over from Phase 2), as a measurement only (my
call): the Phase 1 sweep (`tools.check.phase1 --sweep`) varies one global k
and m, but the structure plan now picks k per segment (up to
`plan.K_MAX`), so sweep m and that per-segment k limit, judged on the final
TrueType points and WOFF2 after steps 1–3 for a sample of glyphs. Report
the result to Jon; nothing is adopted without his approval (adopting a new
k or m changes every master and means a second full rebuild and
verification).

## Non-goals

- Per-glyph masters (next, after this).
- Components (up to −8.7% WOFF2, mostly captured by brotli already): later,
  if at all.
- CFF2 (fails 54 anchor checks without its own rounding repair), cubic glyf,
  VARC, IUP (makes the font larger), overlap removal in the variable font.

## Anti-goals

- Any anchor off Knuth: tight 2 / loose 6 (or ref_loose+2) at all 21, as
  measured by `tools/space/measure.py`, and no new interior failures past 80
  units beyond `measure.ACCEPTED_INTERIOR`.
- Trading determinism for size: the same inputs give the same bytes.

## Constraints

- Steps 1 and 2 change Knuth's shapes within tolerance: register them in
  `tools/space/deviations.py` (→ `notes/deviations.md`) with their measured
  effect, for the end review.
- The masters stay exact at their own locations (`exact_variations`,
  `optimizeGvar=False`, OVERLAP_SIMPLE flags), as in Phase 2.
- Report the size and the points per glyph before and after each step, and
  the build time.
- Merges with the browser-text work collide only on `masters.json`'s
  hashes, which are re-recorded at merge.
- Parallel by default; long checks only where a narrower one can't settle
  the question (Jon, 2026-12-30).

## Approaches

Measured in the spike; the order above is its recommendation. TrueType over
CFF2: the best TrueType set is smaller than CFF2 and needs no new
infrastructure (CFF2 would need its own lattice rounding and repair).

## Left to the builder

- The refit algorithm's details (the spike's `refit` is a starting point).
- How the per-glyph tolerance search is scheduled and cached.
- Where each step lives in `tools/build/`.
