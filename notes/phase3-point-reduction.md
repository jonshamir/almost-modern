# Phase 3 groundwork: cutting points and bytes

This was a measurement spike: nothing in the product changed. Every number
here comes from `python -m tools.check.point_reduction`
(tools/check/point_reduction.py). The full tables are in
[evidence/phase3/point-reduction/tables.md](evidence/phase3/point-reduction/tables.md),
and the figures sit next to them:

- `before-after.png`: points before and after the best combination.
- `woff2-by-idea.png`: WOFF2 change for every whole-font variant.
- `cu2qu-tolerance.png`: points and worst tight distance by cu2qu tolerance.

## Short answer

The build ships 22,442 points: 7,256 on-curve and 15,186 off-curve, over
133 glyphs and 72 gvar tuples. Its WOFF2 is 1,015,440 B. gvar is 97% of
the uncompressed font, and every point costs about 45 B of WOFF2. So
points are bytes.

The best set that keeps all 21 anchors passing has three steps:

1. Refit runs of cubics at 0.25 units.
2. Pick each glyph's cu2qu tolerance from 0.25, 0.5, 1 or 2: the loosest
   that passes the anchors.
3. Drop the redundant points (ideas 1 and 2).

That set gives:

- 16,450 points (−26.7%).
- gvar 1,994,904 B (−24.9%).
- WOFF2 820,520 B (−19.2%).
- 0 glyphs failing at an anchor.

This number is a floor on the saving. The proxy behind it skips the
build's repair pass, so 18 glyphs had to stay at the build's 0.25. With
the repair, most of those should go looser too (see idea 5). Components
built from the engine's shared contours could take up to 8.7% more off.

| idea | points saved | WOFF2 saved | anchors pass? |
|---|---:|---:|---|
| 1 implied on-curve | 3 | 0.05% | yes, exact |
| 2 collinear/coincident | 12 | 0.05% | yes, exact |
| 1+2 | 15 | 0.09% (940 B) | yes, exact |
| 3 IUP at tolerance 0 | 0 (4,376 deltas) | **−0.07% (grows)** | yes, exact |
| 4 union | — | — | 19 of 130 glyphs qualify, none in the sample; breaks the overlap rule |
| 5 cu2qu per glyph | 4,424 (19.7%) | 15.1% | yes (proxy; 22 glyphs held at 0.25) |
| 6 refit, then 5 | 5,976 (26.6%) | 19.2% | yes (proxy; 18 held at 0.25) |
| 7 components | 1,805–4,232 (8–19%) | 0.9–8.7% (upper bound) | exact for 1,805; the rest needs shared quantization |
| 8 CFF2 (specialize) | 4,922 (21.9%) | 17.0% | **no**: 54 failures from plain rounding |
| 10 best combination (6+5, then 1+2) | 5,992 (26.7%) | 19.2% | yes, 0 glyphs failing |

## Inputs

The inputs come from the 73-master placement of the latest phase-2 run, in
the agent-a38a417ca01c0ba25 worktree's `build/place/current`. The brief
named `build/place/trial`, but that directory does not exist. There are
two inputs:

- The 73 cubic float UFOs: the engine's outlines before cu2qu.
- The TTF built from those UFOs. It used cu2qu within 0.25 units, was
  rounded and repaired by `quantize_across`, and has every delta explicit
  (`optimizeGvar=False`).

The designspace writes slnt as −9.462322. Snapping that value to the
`ANCHORS` values makes all 21 anchors masters.

## Method

**Lossless ideas (1–3).** These are applied to the TTF itself.

- Ideas 1 and 2 are decided in delta space. A condition counts only if it
  holds exactly in the default and in every tuple's deltas, so it holds at
  every master and at every point in between.
- Each variant is compared with the baseline at all 73 masters through
  fontTools' instancer. The worst distance found is 2.3e-13 units.

**Lossy ideas (4–6).** These re-run the build's own steps on the UFOs:

1. `fonts_to_quadratic` over all 73 masters together.
2. `quantize_across`, checked against the engine's outline and each
   master's logged paint.
3. The deltas that `exact_variations` would write, spliced into the
   baseline TTF.

A re-run at the build's 0.25 gives back the TTF's own coordinates to within
2.3e-13 units. The real pipeline costs 1–13 minutes per glyph at 0.25–1,
and up to 82 minutes (percent) at 2. A whole-font pass would take about
55 minutes or more per tolerance with 6 workers, which is over the
45-minute limit. So the real pipeline ran on the sample only: 12 glyphs ×
3 tolerances took 117 minutes.

**Whole-font proxies.** Whole-font sizes come from a proxy build. It runs
the same steps on every glyph and rounds onto the same lattice, but skips
the repair pass (`quantize_across` with no references).

- At 0.25, the proxy's WOFF2 is within 0.2% of the build's.
- 18 glyphs fail at an anchor without the repair:
  B, M, Sigma, Upsilon, dotlessj, equal, f_l, g, h, j, m, n, nine,
  numbersign, oe, plus, r and u.
- Each lossy variant is therefore judged by the glyphs it adds to that list.
- In the "adaptive" fonts, each glyph takes the loosest variant that
  passes. A glyph keeps the build's own glyph when even the 0.25 proxy
  fails.

**Anchors.** `measure_points` runs at the 21 anchors, all of which are
masters. It runs every `check_glyph` check and checks the advances.
"Worst tight" is the largest tight distance over the 21 anchors, on the
check's half-unit pixel grid.

## Results by idea

### Sample glyphs

The sample holds 15.2% of the points and 12.3% of the WOFF2. "Share" is
the WOFF2 growth when the glyph is put back into a font without it.

| glyph | on | off | gvar B | WOFF2 share B | share |
|---|---:|---:|---:|---:|---:|
| H | 116 | 152 | 28,494 | 4,396 | 0.43% |
| n | 97 | 160 | 26,760 | 1,296 | 0.13% |
| a | 89 | 242 | 40,508 | 6,780 | 0.67% |
| e | 33 | 107 | 18,382 | 8,588 | 0.85% |
| g | 106 | 317 | 53,062 | 22,360 | 2.20% |
| o | 18 | 83 | 11,550 | 5,100 | 0.50% |
| s | 84 | 234 | 39,872 | 16,688 | 1.64% |
| ampersand | 91 | 222 | 41,578 | 18,596 | 1.83% |
| f_l | 115 | 190 | 33,058 | 5,492 | 0.54% |
| percent | 78 | 252 | 42,404 | 17,580 | 1.73% |
| B | 65 | 126 | 21,026 | 9,244 | 0.91% |
| m | 156 | 271 | 45,382 | 8,404 | 0.83% |

Shares are uneven. n and H are cheap because brotli finds their stems and
serifs in other glyphs. g, s, ampersand and percent are expensive because
their curves are their own.

### 1–3: lossless

| variant | dropped | WOFF2 B | change |
|---|---|---:|---:|
| 1 implied on-curve (exact midpoint in every master) | 3 | 1,014,940 | −500 |
| 2 coincident 7 + collinear 5 | 12 | 1,014,888 | −552 |
| 1+2 | 15 | 1,014,500 | −940 |
| 3 IUP at tolerance 0 | 4,376 of 1,614,862 deltas | 1,016,132 | **+692** |
| 1+2+3 | 15 points, 4,274 deltas | 1,015,836 | +396 |

- **Ideas 1 and 2 cost nothing but save almost nothing.** cu2qu already
  leaves out implied points, and the engine rarely writes collinear knots
  that stay collinear in all 73 masters.
- **IUP makes the font bigger.** Only 0.27% of the deltas can be inferred
  exactly, and they are scattered. Each tuple that leaves any out must
  carry a point-number list, and those lists cost more than the deltas
  they save. Keeping `optimizeGvar=False` is right.

### 4: overlap removal (skia-pathops union)

Only 19 of 130 glyphs come out of the union with one point structure in
all 73 masters: O, the accents, the parentheses, slash, plus, period, the
dashes, asterisk, ring and tilde. None of the sample qualifies.

The other glyphs come out in 3 to 73 structures across the masters. For
example, H has 62 and s has 55: the intersections appear, vanish and
reorder as the stems move. pathops fails outright on f_l at one master.
Uniting every glyph's default master would cut the cubic points by 20%
(17,520 → 13,986). Over the 19 glyphs that qualify, the cut is 1.8%
(338 → 332).

Union also breaks the phase-2 rule that overlaps stay in the variable font.
**Not worth pursuing.** A variable font cannot remove overlaps that change
topology across its masters, which is why variable fonts ship with their
overlaps and the overlap flag.

### 5: cu2qu tolerance

On the sample, through the real pipeline with repair, spliced into the
baseline:

| tolerance | sample points | change | sample glyphs failing |
|---|---:|---:|---|
| 0.25 (build) | 3,404 | | none |
| 0.5 | 2,929 | −14.0% | none |
| 1 | 2,626 | −22.9% | none |
| 2 | 2,462 | −27.7% | percent (2.50), B (4.53) |

Whole font, proxy, WOFF2 change against the proxy at 0.25:

| proxy | points | WOFF2 | glyphs added to the 18 |
|---|---:|---:|---:|
| 0.5 | −13.5% | −10.7% | 1 |
| 1 | −21.9% | −18.2% | 5 |
| 2 | −26.7% | −22.6% | 10 |
| adaptive (loosest that passes) | −19.7% | −14.9% | 0 |

In the adaptive font, 101 glyphs passed at 2, 5 at 1 and 2 at 0.5. The
other 22 stayed at 0.25.

**The 2-unit budget.** The figures are worst values per glyph over the 21
anchors, on the half-unit grid.

- The engine's own cubic outline (E) has a median of 0.5, a 90th
  percentile of 0.71 and a worst of 1.80. The worst glyphs are equal,
  numbersign, percent and plus, with slash at 1.58.
- The build (T) has a median of 1.12 and a worst of 2.0. So cu2qu at 0.25
  plus the lattice rounding adds T − E: median +0.21, 90th percentile
  +0.71, max +1.5.
- 6 glyphs have under 0.5 units of headroom left, 57 have 0.5–1 and 53
  have 1–1.5.
- For H and o at 0.25 (the re-run that reproduces the build), E is 0.5, Q
  (cu2qu's floats) is 0.5 and T is 1.0. Rounding takes the larger share of
  the budget at the build's tolerance.
- At 0.5 and above, Q reaches 3.0 for the worst sample glyph, and the
  repair brings T back to 2.0.

The budget does not add up linearly. Errors in different directions and
the half-unit grid mean that 101 glyphs pass at 2 even though E + 2 > 2.
Measuring each glyph is the only way to know.

At 2, the repair struggled. It ended with unresolved points for several
glyphs (the script's `left` count: n 925, e 1,444, m 1,831, percent
1,565, against 0–8 at 1). Their run times grew 7–15 times. **One unit is
the practical top tolerance for the real build.** Above it, most of the
gain comes from glyphs the repair barely holds.

**The repair is worth more than the proxy shows.** With the repair, g, n,
m, f_l and B all pass at 1 or 2. In the proxy they fail even at 0.25 and
stay there. A per-glyph search in the real build should beat the adaptive
proxy.

### 6: refitting runs of cubics

This merges consecutive cubics when one cubic with the run's end tangents
fits the run within the tolerance. It runs before cu2qu, and a run only
merges if it does so in all 73 masters.

- On the sample (rough, 3 glyphs, real pipeline): H loses 40 of its 116
  knots (268 → 188 TT points, −30%; worst tight still 1.0). Those are the
  serif brackets, which the engine draws as runs of short pieces. o
  loses none. s loses 3 at a 0.5 tolerance.
- Whole font, proxy at 0.25: 922 knots merged, points −7.9%, WOFF2 −4.7%,
  and no glyph added to the 18. A 0.5 tolerance adds only 76 more merges.
- Refit then per-glyph cu2qu: points −26.6%, WOFF2 −19.0% against the
  proxy, and 0 glyphs failing. Refit followed by cu2qu at a fixed
  tolerance gives −23.0% at 1 (5 glyphs added to the 18) and −27.5% at 2
  (10 added).

The refit is a shape change, so it belongs in the deviations register. At
0.25 units it is an eighth of the anchors' 2-unit tolerance.

### 7: shared components

The font's 727 contours were sorted into classes. A class holds contours
of the same shape in every master, up to a translation that may vary by
master, and optionally a half-turn or mirror.

| source | classes | contours | glyphs | points saved | gvar saved | WOFF2, copies deleted |
|---|---:|---:|---:|---:|---:|---:|
| font integers (exact today) | 53 | 128 | 38 | 1,805 | 6.9% | −0.9% |
| engine floats, translation | 98 | 261 | 70 | 3,717 | 14.6% | |
| engine floats, any transform | 103 | 287 | 75 | 4,232 | 16.7% | −8.7% |

- The half-turns add 41 classes.
- Mirrors add only 6, in equal, plus, numbersign and six/nine. The slant
  axis is a shear, and a shear destroys mirror symmetry. A half-turn
  survives it, and it keeps the winding.
- Brotli already removes the exact copies (1,805 points but only 0.9%).
- The engine-float copies are not equal in the font, because each copy
  is rounded on its own. The "copies deleted" figure is an upper bound: it
  leaves out component records, helper glyphs and the per-master offset
  deltas.
- Quantizing each class once would recover most of this through brotli
  alone, even without components.

### 8: CFF2 or TrueType

The CFF2 font was built by `ufo2ft.compileVariableCFF2` from the same 73
cubic UFOs. It has no cu2qu, so it keeps 17,520 points (7,248 on-curve and
10,272 off-curve), 21.9% fewer than the TrueType build.

| build | outline tables B | WOFF2 B | change |
|---|---:|---:|---:|
| TrueType glyf + gvar (the build) | 2,715,680 | 1,015,440 | |
| CFF2, specialized charstrings | 3,566,640 | 842,504 | −17.0% |
| CFF2, subroutinized | 2,115,548 | 953,136 | −6.1% |
| TrueType, best combination (for comparison) | 2,041,448 | 820,520 | −19.2% |

- **Subroutinizing makes the WOFF2 worse.** It shrinks the raw table by
  41%, but it hides from brotli the repetition that brotli would find on
  its own.
- **CFF2 fails the anchors as built: 54 failures in 34 glyphs.**
  - 28 are advances off by one unit (Gamma, L, M, D, s, OE and others).
  - 20 are tight failures, 2.06–2.55 for most, but g reaches 58.6 and
    f_l 18.0.
  - 6 are loose failures.
  - The TrueType build passes because `quantize_across` puts every master
    on one integer lattice and repairs against the engine. ufo2ft rounds
    each master on its own.
  - The g and f_l failures are the same ones the TT proxy shows without
    the repair. So the failures come from rounding, not from the format.
- To use CFF2, the build would need a CFF2 counterpart of
  `quantize_across` and its repair, plus a check of HVAR advances.
- Before any repair, CFF2 at zero approximation is within 3% of the best
  TrueType set's WOFF2. CFF2 with the refit (idea 6) might beat it.
- Support: CFF2 variable fonts render in current major browsers and
  operating systems. glyf + gvar is still the more widely tested path,
  especially in older toolchains, PDF embedding and some office software.

**Verdict.** Stay with TrueType for Phase 3. The TrueType set measured
here wins on WOFF2 without new infrastructure. Revisit CFF2 only if the
cu2qu tolerance becomes the limit on quality. CFF2 has no approximation
step, and so no cu2qu error.

### 9: cubic glyf and VARC

Two newer formats exist, but neither is widely supported yet:

- glyf with cubic curves (in fontTools and the boring-expansion
  proposals).
- The variable composites table, VARC. It allows components with varying
  transforms.

Neither can ship to browsers today. Watch them: VARC would make idea 7
work fully, half-turns and per-master offsets included.

### 10: the combination

| variant | points | gvar B | WOFF2 B | change | glyphs failing |
|---|---:|---:|---:|---:|---|
| build | 22,442 | 2,654,988 | 1,015,440 | | 0 |
| lossless 1+2 | 22,427 | 2,653,666 | 1,014,500 | −0.1% | 0 |
| adaptive cu2qu, then 1+2 | 18,002 | 2,130,036 | 861,300 | −15.2% | 0 |
| refit 0.25 + adaptive cu2qu, then 1+2 | 16,450 | 1,994,904 | 820,520 | −19.2% | 0 |

- No glyph in the sample is united (idea 4), so union adds nothing to the
  combination.
- The sample-only splice (cu2qu per glyph, then 1+2) changes the font's
  WOFF2 by only −0.3%. That is not the real gain: see the caveat on
  brotli below.
- The best combination's fonts were measured again at all 21 anchors
  afterwards, and no glyph fails. The figure shows H, o, g and s:
  - H loses its serif runs: 268 → 148 points.
  - o halves: 101 → 54.
  - s drops to 219.
  - g is one of the 18 held at 0.25, so it is unchanged.

## Caveats

- **Brotli confounding.** Splicing only the sample changes the font's
  WOFF2 in either direction. For example, the H, o and s refit made the
  font 2.5 KB *bigger*: those glyphs stopped matching their neighbours'
  byte patterns. Only whole-font numbers count. That is why the proxies
  exist.
- **The proxy has no repair.** Its absolute sizes are within 0.2% of the
  build at 0.25. Its pass and fail calls are conservative: 18 glyphs fail
  even at 0.25, and the build passes them all.
- **Masters only.** The 21 anchors are masters. Between masters, the font
  interpolates, as in phase 2. The lossless ideas are exact everywhere. The
  lossy ones are checked only at the anchors.
- **WOFF2 sizes were not stable at first.** Each save stamped
  `head.modified`, which moved brotli's output by up to 700 B. The script
  now saves without the timestamp, and every size here comes from that
  version.
- **Shape deviations.** Ideas 5 and 6 change Knuth's shapes, within the
  anchors' tolerance. If they land in Phase 3, they go in
  notes/deviations.md with their measured effect.
- **Component offsets** would be integers per master, so a component's
  position would round once per master. That is no worse than today's
  per-point rounding, but the paint check must still pass.

## Recommended order for Phase 3

1. **Refit runs of cubics at 0.25** (idea 6) before cu2qu. It gives −4.7%
   WOFF2 alone with no new anchor failures, and it is cheap (seconds per
   glyph). It also helps every later step and CFF2.
2. **A per-glyph cu2qu tolerance, searched in the real build** (idea 5):
   try 1, then 0.5, then 0.25 against the anchors, with the repair. The
   proxy gives −15% (−19% after step 1) as a floor.
   - Cap the tolerance at 1 unless a glyph's repair finishes cleanly at 2.
   - Expect about 2 glyph builds per glyph, so 1–2 hours with 6 workers
     for the whole font.
3. **Drop implied, collinear and coincident points** (ideas 1 and 2) as a
   last pass. It is exact and saves −0.1%.
4. **Quantize each class of engine-equal contours once, then make them
   components** (idea 7). The upper bound is −8.7% WOFF2.
   - Do the shared quantization first: brotli takes most of the gain from
     it alone.
   - Members of a class must share one cu2qu tolerance and one refit.
5. **Keep TrueType** (idea 8). Measure CFF2 again only after steps 1–2, if
   quality needs a smaller cu2qu error.
6. **Skip** IUP (it makes the font bigger), union (incompatible across the
   masters, and it breaks the overlap rule) and CFF2 subroutinization.

## Reproducing

```
PYTHONPATH=. .venv/bin/python -m tools.check.point_reduction \
  --src <placement dir with the 73 UFOs, designspace and TTF> \
  --stage baseline budget lossless cu2qu union refit proxy components cff2 combo report \
  --workers 6
```

- The union stage needs `skia-pathops`, which is not in the project venv.
- Intermediate fonts and JSON go to `build/point-reduction/`.
- The figures and `tables.md` go to `notes/evidence/phase3/point-reduction/`.
- The cu2qu stage alone takes about 2 hours with 6 workers.
- Real-pipeline glyph builds are cached in `build/point-reduction/quantize/`.
