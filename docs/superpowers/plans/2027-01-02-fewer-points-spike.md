# Fewer points: a test of three fitting techniques

A measurement spike. Nothing in the product changes. K_MAX stays at 4 and m
at 1 (Jon, 2027-01-02).

**Goal.** On the 12 sample glyphs (`tools.check.point_reduction.SAMPLE`),
measure how many points and bytes each technique below would save, judged
the way the build judges a glyph, before any of them goes into the build.

**Baseline.** The current font: 2,535 TrueType points on the sample
(`notes/evidence/phase3/point-reduction/steps/drop.json`, the k/m sweep's
current row).

## Not rerun

The Phase 3 groundwork spike (`notes/phase3-point-reduction.md`) already
measured two of the ideas raised on 2027-01-01:

- **IUP at tolerance 0** (idea 3). The font grows by 692 B. Only 0.27% of the
  deltas can be inferred, and the point lists cost more than the deltas
  they save. The point reduction does not change that mechanism.
- **Whole-glyph overlap union** (idea 4). Only 19 of 130 glyphs keep one
  point structure across the 73 masters, and none of the sample does. H
  comes out in 62 structures.

## Variants

**A. One quadratic spline per smooth run.** This replaces the refit and
cu2qu. A run is the refit's run (`tools.build.refit`): consecutive cubics
between corners or lines, smooth in every master. Fit each run directly as
one TrueType quadratic spline: off-curve points with implied on-curve
points between them, and no on-curve point at the old cubic joins.

- The first and last off-curve points lie on the run's end tangents.
- Use the fewest off-curve points that fit within the tolerance in every
  master, with the same count in all 73 masters.
- Tolerances are 2, 1, 0.5 and 0.25 units, measured against the engine's
  cubics. 2 is looser than the build's cap of 1 (Jon, 2027-01-02: "try to
  increase the threshold to see how much it helps").

**B. Cubic refit with free split points (Levien-style).** This replaces the
refit's greedy merges, which may split only at existing knots. Cover each
run with the fewest cubics that fit within the refit tolerance in every
master: 0.25 (the build's), 0.5 and 1.

- Splits may fall anywhere on the run, placed per master.
- Pieces join with tangent continuity.
- The count is the same in all masters.
- cu2qu then runs at each glyph's tolerance, as now.

**C. Merge overlapping contour pairs where all masters agree.** Unite two
overlapping contours (skia-pathops) only if their union has one point
structure in all 73 masters: the same contours, segment kinds and point
counts, after aligning start points to master 0. Repeat greedily until no
pair merges. Glyphs with no qualifying pair are left as they are.

## Stages

1. **Float screen.** No rounding and no judge: minutes. Count each
   variant's points on the sample before rounding, against the current
   pipeline's floats at the same stage:
   - A: at each tolerance;
   - B: at each refit tolerance, then cu2qu at the committed per-glyph
     tolerances, and at 2 for the loosest case;
   - the current refit at 0.5 and 1 too, so the looser thresholds are
     also measured without a new fitter;
   - C: the pairs and glyphs that qualify, and their points.

   A variant that saves under 3% of the sample's points stops here.
2. **Judged run, survivors only.** About 10 min per variant with 12
   workers, longer where 2 is tried (capped by the 15-minute rule).
   - Run the build's own job: `tools.build.convert.convert_glyph` with the
     replaced steps swapped in by `mock.patch`, as km_sweep does. This
     includes the rounding with its repair.
   - Then the per-glyph tolerance search (`tools.space.tolerance.choose`),
     then the redundant-point drop.
   - The search tries the loosest screened tolerance first, 2 included. The
     groundwork spike found the repair slow at 2 (up to 82 min for
     percent), so a job that runs past 15 min at one tolerance counts as
     a fail at it and the search moves tighter.
   - Pass rule (km_sweep's): no anchor check fails, and no glyph has more
     rounding defects than it has now.
   - Report points, each glyph's gvar bytes, and the whole-font WOFF2 after
     splicing the sample in. The WOFF2 gets brotli's caveat: a sample-only
     splice can move it either way.
3. **Evidence.**
   - The script: `tools/check/fewer_points.py`.
   - Its outputs: `notes/evidence/phase3/fewer-points/` (.md, .json and a
     .png).
   - A before-and-after figure of H, o, s and g, sent to Jon.

## Rules

- Product code is unchanged, and the hooks are mock patches.
- The spike keeps its own quantize cache in `build/fewer-points/`. It never
  reads or writes the build's cache.
- Jobs run in parallel through the pool with 12 workers.
- One heavy job at a time (P14).
- skia-pathops is installed in `.venv` for C only. It is not a build
  dependency.
- Every variant must stay compatible across the 73 masters, or it fails.
- Adopting A or B would change shapes, so it would get a deviations entry.
- Adopting C would break the rule that overlaps stay in the variable font,
  for the glyphs it merges. That needs Jon's ruling first.
- Follow-up only if B helps: fit the engine's exact offsets rather than its
  cubics.
- Not in scope: sparse (per-glyph) masters, which needs its own design.

## Execution

- The work happens in a worktree on branch `fewer-points-spike`.
- One implementer subagent (opus, since the fitting is numerical) writes
  the script, with a few tests:
  - A: a run that is already one quadratic spline comes back with its own
    point count.
  - B: one cubic split in two comes back as one.
  - C: two disjoint contours are not merged.
  - Masters that end up with different counts raise an error.
- One sonnet review.
- Then the controller runs stage 1, reports it, and runs stage 2 on the
  survivors.
