# One designspace for roman, sans and mono?

Phase 1 review item 6, 2026-12-25. Wanted if feasible. This note sets out
what it would give, what stands in the way, and a first measurement.
Evidence: `python -m tools.check.shared_space` writes
`notes/evidence/shared-designspace/`.

## What it would give

- **New axes from Knuth's own design.** The sans and the typewriter are not
  separate drawings. They are the same programs run with different
  parameters and a few switches. One designspace could ship a serif axis
  (roman to sans), and inside the mono family a width axis (cmtt10 to
  cmvtt10, proportional typewriter). The in-between styles (slab-ish,
  semi-sans, part-monospaced) are things METAFONT always implied and
  nobody has shipped as a variable font.
- **Consistency.** Weight, width and optical size would mean the same thing
  in every style, because one mapping drives all of them.
- **One build, fewer files.** A single designspace instead of three, with
  one set of compatibility checks.

## What stands in the way

- **Structure.** Blending needs the same pieces, contours and points in
  every master. Against cmr10, cmss10 differs in 100 of 128 glyphs and
  cmtt10 in most too. The causes are Knuth's switches (`serifs`,
  `square_dots`, `hefty`, `monospace`), each a branch in the programs
  (about 140 `if serifs` tests in the roman files), not a number that can
  slide.
- **Not only serifs.** `serifs:=false` also drops the bulbs and flags on a,
  c, f, r, y, t, 2, 3, ? and the rest. A sans built from the serif branch
  gets small bulbs there.
- **Mono metrics.** Monospace changes advance widths and some
  constructions (the narrow m, the slab i). A part-monospaced instance is
  only useful if spacing stays sensible along the way.
- **Direction and risk.** Phase 1 found strokes that run the other way in
  cmss10 (S, s, $) and cmtt10 (L, T). Each needs a per-piece choice. Every
  branch forced across a wider space is another place a new master can
  flip, so the structure checks get harder.
- **Google Fonts.** A serif axis is not in their registry; it would have to
  be a custom axis or a separate build for them. Their only nearby
  precedents are Recursive's `MONO` and `CASL`.

## A first measurement

cmss10 run with the roman's switches turned back on. The serif sizes stay
cmss10's, which are already zero (`jut#`, `cap_jut#`, `beak_jut#`, `dish#`).

| driver | change from cmss10 | glyphs differing from cmr10 |
|---|---|---:|
| cmss10 | none | 100 of 128 |
| cmsxa10 | `serifs:=true` | 88 |
| cmsxb10 | also `square_dots:=false`, `hefty:=false` | 76 |
| cmsxc10 | also cmr10's `dish#` | 76 |

![cmr10, cmsxa10, cmsxb10, cmsxc10, cmss10](evidence/shared-designspace/sans-with-serifs.png)

With `serifs:=true` the sans still reads as a sans. Its serifs have zero
size, so only the terminals change. Switching the branches on reduces the
structural differences, but 76 glyphs still differ. That is where the
zero-size serifs and dishes are skipped or degenerate rather than drawn
small. Matching them means making every serif and dish piece exist at
zero size: an overlay that never skips them, and engine support for pieces
that shrink to nothing.

## Recommendation

Keep three files for 1.0, as PLAN has it, but make Phase 2's choices so that
a later merge isn't ruled out:

- Choose piece directions across masters by rule, not font by font.
- Make forced-branch overlays general (a parameter per branch), as the
  bold `a` already needs.
- Have the engine accept zero-size pieces.

Then a spike after Phase 2 can test a serif axis on a few glyphs (H, n, a,
e) before anything is committed. Inside the mono family, the cmtt10 to
cmvtt10 width axis is the cheaper win and fits Phase 6 directly.

## Spike: serif axis (2026-12-26)

Spec §5. A throwaway test: can H, n, a and e run from cmr10 to a sans
inside one designspace? Findings only, no product code. The scratch code is
in `evidence/shared-designspace/spike/` (`run_spike.py`, `count_all.py`,
`sans_gap.py`, shared code in `common.py`). It patches a scratch copy of the
zero overlay and never edits Knuth's files. Its tables are `results.md`,
`count_all.md` and `sans_gap.md` there. The axis used: t = 0 is cmr10; t = 1
is cmss10's numbers with cmr10's switches (`serifs`, `square_dots`, `hefty`);
in between, all numbers are linear per em.

![H n a e from t = 0 to 1, and Knuth's cmss10](evidence/shared-designspace/serif-axis-spike.png)

### 1. Which branches decide the structure

| glyph | cmr10 against cmss10 | cmr10 against cmsxa10 (`serifs:=true`) |
|---|---|---|
| H | `romanu.mf:230` `if serifs`: four `dish_serif`s (:233–236), 8 serif pieces and 4 dishes. 11 pieces against 3. | `cmbase.mf:54` `if dish>0`: at `dish#=0` the erase is skipped, so the stems keep a straight base where cmr10's have a dish cut. |
| n | `romanl.mf:429` `if serifs`: `sloped_serif.l` and two `dish_serif`s (:433–434). 9 pieces against 4. `cmbase.mf:548` `stem_shift#` (position only). | `cmbase.mf:54` as for H. Also, with `tiny#=0`, the corner join at the top left of the stem is eaten by the sloped serif's cut. That is a zero-size pen, not a branch. |
| a | `romanl.mf:18` `if serifs`: `bulb` (two pieces) against `term` (:22–25, one piece). `romanl.mf:37` `if serifs`: hook or foot against a plain stem (:52–55). `romanl.mf:38`: foot against hook. Sans numbers pick the foot (28 + 14 > 30). | `cmbase.mf:128` in `bulb`: `subpath(0, t)` to where the near-circle meets the link. At sans numbers `flare#` (25/36) is less than `hair#` (28/36), so they never meet, t = 0, and the bulb loses a segment. Also `romanl.mf:38` flips to the foot. |
| e | `romanl.mf:157` `if serifs`: left bowl and terminal as one stroke against bowl plus a separate `term` stroke (:162–167). 3 pieces against 4. `romanl.mf:146` (numbers only). | Same structure already. |

Inside `serif` there is one more trap. `cmbase.mf:36` `if jut<0` picks the
side from the sign of `jut`, but the left serif is passed `-left_jut`. At
`jut#=0` that is `-0 = 0`, so the left serif takes the right-hand branch.
It is drawn on the stem's right half and cannot shrink onto the left edge.
The structure is the same, but the geometry cannot interpolate.

### 2. What makes them the same

All four reach the same signature as cmr10, and t = 0 still reproduces
cmr10 exactly (0.000 units). It takes:

- **Overlay patches** (`common.S2`, against the zero overlay's line numbers):
  - `cmbase.mf:36/52/63`: `dish_serif` and `nodish_serif` tell `serif` which side it is on (`alm_left_`), instead of the sign of `jut`;
  - `cmbase.mf:54` `if dish>0` → `>=0`, and `cmbase.mf:71/83` `if drop>0` → `>=0`: the erases always happen;
  - `cmbase.mf:128`: the bulb's arc is written with explicit controls, so at t = 0 it stays one segment, of zero length.
- **A forced branch:** the a's hook (`alm_a_foot=0`, the overlay's existing hook) all along the axis.
- **Floors at 1e-4 em** (0.2 units) on `dish#`, `jut#`, `cap_jut#` and `tiny#`. These stand in for engine work. A dish of zero depth is a lens of zero area, which `dish.as_dish` and `negative.overlap` don't see. A zero jut puts the lens tips exactly on the stem's corners, so noise decides whether a sliver of base survives. A zero `tiny` gives corners of radius 0, and the cuts eat them. `crisp#` must not be floored: it is 0 in cmr10 too, and flooring it breaks H.
- **Engine: never delete an element, shrink it.** A cut that removes an element in one master is given that element back at zero length, where it vanished (`common.pad`). The n's top-left join needs this from t = 0.625 on. Even with `tiny#` floored, the sloped serif's cut there crosses the side below the corner arc, not the arc itself. This is the structure plan's "joins zero-length in every master are dropped" run the other way: an element that exists in any master is kept in all of them.

The proper engine versions, not tried: a zero-depth lens becomes a flat cut
of `n_dish` cubics on the base; lens tips on a corner snap the same way in
every master; and padding goes into the structure plan.

**All 128 glyphs** (`count_all.md`), comparing the sans end with cmr10:

| | same | + zero-length joins | + other zero-length elements | pieces or contours differ |
|---|---:|---:|---:|---:|
| cmsxb10 (switches only) | 52 | 3 | 34 | 39 |
| spike's sans end | 83 | 16 | 24 | 5 |

The 5 left (6, 9, Q, g, r) differ only in their crossing strokes, the
extra draw pieces of self-crossing filldraws. Spec §1c already takes the
union of those over masters. Most of the 24 are the `arm` branch
(`cmbase.mf:110`, E F L T Z z 7 and Greek caps): it flips at sans numbers
(`beak_jut#=0`, `beak_darkness=0`), so `alm_arm_flip` would have to cover
every arm, not only the 7's. That is inferred from the pattern: in E F L Z z
2 5 7, Ξ Σ Ω Æ Œ the arm piece loses two elements. It was not checked glyph
by glyph. Most of the rest are diagonals with dish cuts (A V W Y v w y Δ Λ)
whose cut keeps a different run of edges, the same corner problem as H's.
So structurally the sans end can join: with the structure plan, a general
arm hook and the corner fix, every glyph should be compatible. That last
step is a prediction, not measured.

### 3. In-between shapes

The shapes are sensible all along (figure above). The serifs and dishes
shrink into the stems, and the bulbs shrink. Direct generation against a
linear blend of masters, measured on the visible outline (font units, UPM
2000; Phase 2's tolerance between anchors is 20):

| glyph | masters t = 0, 1 | masters t = 0, .5, 1 |
|---|---:|---:|
| H | 14 | 8 |
| n | 12 | 8 |
| a | 14 | 10 |
| e | 8 | 6 |

The worst point is t ≈ 0.375 in every glyph. In H and n the likely cause
is that `bracket#` (20/36 → 0) falls below `slab#` (11/36 → 23/36) at
t ≈ 0.28. From there `serif`'s clamp `if y@1>y@2` (`cmbase.mf:29/33`)
holds, which puts a kink in the path. Inside the ink, the hidden
serif contours are up to 45 units off. That is invisible with overlap
flags, but it means the visible margin depends on the pieces overlapping.

![direct generation against blends of 2 and 3 masters](evidence/shared-designspace/serif-axis-spike-blend.png)

### 4. What's left

- **The sans end is not Knuth's cmss10.** It keeps the serif branches'
  constructions at sans numbers. Measured on the visible outline against
  cmss10 itself: H 0 units, n 16 (the `stem_shift#` of `cmbase.mf:548`),
  e 85 (the roman's terminal), a 188 (bulb and hook instead of the sans
  terminal and plain stem; the advance is 28 units narrower too, from
  `romanl.mf:16`). That line repeats the foot test in `adjust_fit`, and
  `alm_a_foot` doesn't reach it, which matters for Phase 2's a rule too.
  Over all 128 glyphs (`sans_gap.md`): 42 are within 20 units of cmss10,
  30 are 20–60 off (mostly the dots, round here because `square_dots` is
  cmr10's), and 56 are more than 60 off. Those 56 are the glyphs with
  bulbs, flags and sans terminals (a c e f j r s t y 2 3 5 6 7 9 ? C G J S
  and so on), the arms and beaks (E F K R Y), and the diagonals (v x X N).
  14 advance widths differ. Reaching Knuth's sans there needs
  either an alternate glyph swapped by a feature-variation rule along the
  axis (a jump, like the a and 7 rules), or a superset construction that
  draws both terminals with one shrunk to zero inside the other (not
  tried; it means rewriting each terminal).
- **Other switches.** `hefty` only chooses between two numbers
  (`cmbase.mf:568`, `romanl.mf:66` and others), so it can become a
  per-axis mix. `square_dots` (`cmbase.mf:140/147/165`) gives 4 lines
  against 4 curves on the same knots. That probably blends, since a line
  is a cubic with its controls on the chord, but the squarish dot also
  adds a `pos$'`. Not tried; it affects i j ! ; : . , and the accents.
  `monospace` stays out (the mono family).
- **Effort for all 128** (a rough guess). About 2–3 days on top of Phase 2: the engine
  changes above (zero-depth lens, corner snaps, padding in the structure
  plan), a general `arm` hook, then a placement run on a 5-axis box. Add
  1–2 days per terminal family if the sans end has to be Knuth's own
  terminals.
- **Point and size cost.** The default master (cmr10) carries no extra
  points: the zero-size pieces are its own serifs. The cost is gvar. Every
  sans-side master stores deltas for all the roman's points. For these
  four glyphs that is 1914 points against 912 in a separate cmss10 file
  (H 672 against 108). A serif axis needs at least one master at the sans
  end per opsz and weight region the sans should cover. A midpoint master
  helps where the visible margin is tight (14 → 8 units). With Phase 2
  already expecting 15–17 masters, a rough guess (not measured) is 30–60%
  more gvar.
  That likely breaks the 2.5 KB/glyph budget unless the sans side is
  sparse, say only at 10 pt regular.

### 5. Recommendation

**Not in 1.0. Possible after 1.0, as a "serif" axis whose sans end is
Knuth's sans numbers drawn with the roman's constructions** (a sans with
roman terminals, between cmsxb10 and cmss10), plus feature-variation
alternates for the bulb and terminal glyphs if the end must match cmss10.
Phase 2 can keep this open at no cost by building what it needs anyway:
- the structure plan pads elements instead of dropping them;
- the engine accepts zero-depth dishes and corner-tip lenses;
- forced-branch hooks are general (every `arm`, the side of `serif`).

The spike's overlay patches are all branch-forcing of the kind §1b already
does. Knuth's sans as a separate file (Phase 6) stays the exact one.

## Spike re-run against the structure plan (2026-12-29)

Task 16, at phase-2 14dd568, after the variable roman builds. The first
spike above predates the structure plan (Task 7), so it made its masters
compatible with its own padding and with floors on four serif sizes. This
run gives the same two ends of H, n, a and e (t = 0 is cmr10; t = 1 is
cmss10's numbers with cmr10's switches) to Phase 2's own
`tools.geom.plan.make_plan`, in stages, and asks what is still missing.
Script: `evidence/shared-designspace/spike/plan_spike.py`, with a throwaway
engine rule in `spike/zero_dish.py` (monkeypatched inside the spike's own
processes; nothing in `tools/` changes). Table: `spike/plan_spike.md`. As
before, only a scratch copy of the overlay is patched. Every stage's t = 0
is still cmr10 exactly (same signature, 0 units).

![One structure plan from cmr10 to the sans end](evidence/shared-designspace/serif-axis-plan.png)

### What the product plan now does by itself

| stage (t = 0 and t = 1 as masters) | H | n | a | e |
|---|---|---|---|---|
| cmsxb10 (switches only) | refused | refused | refused | plans |
| + overlay patches (serif side, erase at 0, bulb arc) | refused | refused | refused | plans |
| + a's hook forced | refused | refused | plans | plans |
| + floor on `dish#` only (0.2 units) | plans | plans | plans | plans |
| + floors on `jut#`, `cap_jut#`, `tiny#` only | refused | refused | plans | plans |
| + engine reads a zero-depth lens, no floors | refused | refused | plans | plans |
| + ... and never as a hole, no floors | plans | plans | plans | plans |

The same results hold with a third master at t = 0.5.

- **Never-delete is done.** The first spike needed its own padding (the
  n's top-left join) and floors on `jut#`, `cap_jut#` and `tiny#` (corner
  noise, radius-0 corners). The plan's `stretches` (Task 7) now keep every
  element any master keeps. With only `dish#` floored, all four glyphs plan.
  At t = 1, with no floors at all, the planned outlines carry 24 (H), 21 (n),
  2 (a) and 8 (e) zero-length elements. These are the serifs' joins and
  edges, the dish cuts and the bulb's arc. They are the red rings in the
  figure.
- **The one engine gap is a zero-depth dish.** At `dish#=0` the erase
  (forced on by `>=0`) is a lens with no area. `dish.as_dish` wants its middle
  knot off the chord, and `negative.overlap` finds no samples inside it, so
  the sans end makes no cut where cmr10 makes one. `make_plan` then refuses:
  "item 5 cuts differently". This is Task 7's "never-delete at exactly 0
  doesn't work". `zero_dish.py` tries two rules:
  - a flat 3-segment lens is read as a lens 0.2 units deep, bulging into the ink;
  - such a lens is never a hole.

  The second rule is needed because at `jut#=0` the lens tips sit exactly on
  the stem's corners. The whole lens then samples as ink, and the stem
  piece would read it as a hole (H item 5, piece 0; n item 8, piece 1).
  With both rules, all four glyphs plan with no floors. A product version
  would also lay the cut back onto the chord, so its depth is exactly 0.
  Phase 2 already took the other route for the same problem on the main
  line: `o#` is floored at 1 unit (`overshoot-floor`) because "at exactly 0
  the erase comes back but has no height". A `dish#` floor of a fraction of
  a unit at the sans end would do the same job here with no engine change,
  as a registered deviation.
- **The bulb now errors at sans numbers.** The y fix (almbase.mf:128) looks
  for the cut on the link's extension when the near-circle misses the link.
  It stops with `bulb: no cut` if neither is found. At sans numbers
  (`flare#` < `hair#`) neither exists, in 21 characters: a c f j y, 2 3 5 6 9,
  ? > $ and the f-ligatures and other codes listed in `plan_spike.md`. The
  serif axis needs that case to fall back to a cut at the arc's start, with
  the arc kept as one zero-length segment. The spike's patch does this. It
  touches nothing where a cut exists, so the roman box is not affected.
- **Branch forcing is unchanged.** The a still needs its hook forced
  (`alm_a_foot`) along the whole axis. Since Task 2b that hook also reaches
  `adjust_fit` (romanl.mf:16), so the advance follows it. The `arm` hook is
  still the 7's alone (`alm_seven_`, almbase.mf:110). The first spike's §2
  needs it for every arm (E F L T Z z and the Greek caps); not re-tested
  here.
- **Interpolation is fine.** With masters at t = 0, 0.5 and 1, built with one
  plan, the linear blend lies within 2–10 units of the planned direct
  build at t = 0.25 and 0.75. That is well inside the 80-unit tolerance.

### Which pieces match, and which still differ

Knuth's cmss10 against cmr10 differs in pieces, not just points: H has 3
pieces against 11, n 4 against 9, a 4 against 6 and e 4 against 3. The
`if serifs` branches draw serifs and dish erases in the roman only. In the
sans they draw a `term` instead of the a's bulb, a plain stem instead of
its hook or foot, and a separate terminal stroke on the e. Turning
cmr10's switches back on and taking the steps above makes all four
compatible with cmr10. What remains is not structure but shape: the sans
end is a roman-construction sans, not cmss10. Measured on the visible
outline in the first spike: H 0 units, n 16, e 85, a 188.
`serifs:=false` also removes the bulbs and flags. The sans end keeps them
as small bulbs; the figure's a shows this. The sans also has its own stem
and terminal shapes, and `stem_shift#` moves the n's stem.

### Recommendation (updated)

**Not in 1.0; unchanged.** The structural cost is lower than the first
spike estimated. Phase 2 built never-delete and Task 2b's a fix. For these
four glyphs, what is left is:
- a zero-depth dish: two engine rules (about half a day), or a sub-unit
  `dish#` floor at the sans end (about an hour, registered);
- the bulb's no-cut fallback in the overlay (one line);
- the `arm` hook made general (every arm, not only the 7's).

The real costs are elsewhere. One is size: the roman is already at
7.2 KB WOFF2 per glyph (7.6 KB with Task 15's wider width) against a 2.5 KB
budget. A sans side adds a master
per weight and size region, and its gvar carries every serif point. The
other is that the sans end is not Knuth's cmss10: matching it needs
alternates or rewritten terminals, the 1–2 days per terminal family
estimated above. So the sans stays a separate file (Phase 6). Revisit a
serif axis after per-glyph masters (PLAN Phase 3) bring the size down.
It would be a "roman-construction sans" axis with a sparse sans side
(say 10 pt regular only). The bulb fallback costs nothing in the roman and
could go in whenever the overlay is next touched. The zero-depth dish rule
is worth adding only with the axis.
