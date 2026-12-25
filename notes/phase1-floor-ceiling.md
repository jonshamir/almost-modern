# Phase 1: the floor/ceiling audit (spec §6)

Phase 2 interpolates between masters. Rounding in a glyph program is safe
when it only changes a size, and unsafe when it changes the structure: a
branch taken, or the number of knots. This note lists every `floor` and
`ceiling` call in the programs in scope (§1), the literal pixel constants
(§2), and the rounding macros that are identities under mfplain (§3). §4
explains each glyph whose logged MetaPost paint is more than LOOSE_UNITS
(6.0) from METAFONT's bitmap at 2000 px/em, and proposes the
`LOOSE_EXCEPTIONS` table for Task 11.

The grid. MetaPost's mfplain fixes the pixel at 1/49.8 pt, whatever the
mode. That is 4.016 units at UPM 2000 for the 10 pt fonts, 8.032 units for
cmr5 and 2.324 units for cmr17. The METAFONT reference at 2000 px/em has a
pixel of 1 unit in every font. `floor` and `ceiling` are primitives in both
programs, so each one rounds to its own program's grid. A literal `+1` is
1/49.8 pt in MetaPost and 1/2000 em in the reference.

Programs in scope: cmbase, roman, romanu, romanl, greeku, romand, romanp,
romspl, romspu, punct, accent, romlig, comlig, romsub
(`tests/test_floor_ceiling_audit.py`).

## 1. floor and ceiling call sites

There are **16 sites, not 15**. Spec §6 counts 15 (cmbase 8). It misses
`2ceiling` at cmbase.mf:303: the search `\b(floor|ceiling)\b` finds no word
boundary between `2` and `ceiling`. To METAFONT they are two tokens. The
test matches a call when no letter or underscore is next to the name.

Columns: what is rounded, how far it moves at each grid, and whether a
change of parameters can carry it across an integer step in a way that
changes structure. Measured moves are in units at UPM 2000: MetaPost (MP)
vs the METAFONT reference (MF). They are for cmr10 / cmb10 / cmr5 / cmr17,
from each font's parameters. **Structure scan** marks the sites for Phase
2's structure-signature scan.

| file:line | expression | effect | can change shape or branch as parameters move? | Phase 2 action |
|---|---|---|---|---|
| `cmbase.mf:148` | `comma_join_:=max(fine.breadth,floor .7dot_size)` | Width of the square-dot comma tail at its join, in whole pixels. Only in the `square_dots` branch of `comma`. | Size only: a `max` of two widths, with no branch that depends on it. Not run in the four fonts (`square_dots:=false`). It is true only in cmss\*, cmff10, cmfi10 and cminch. | None for the roman designspace. A sans master would drop the floor. |
| `cmbase.mf:149` | `comma_bot_:=max(fine.breadth,floor .5dot_size)` | Width of the square-dot comma tail at its bottom; as above. | Size only; not run (`square_dots` false). | As above. |
| `cmbase.mf:166` | `comma_join_:=max(fine.breadth,floor .7dot_size)` | `ammoc` (reversed comma), square-dot branch; as above. | Size only; not run. | As above. |
| `cmbase.mf:167` | `comma_top_:=max(fine.breadth,floor .5dot_size)` | `ammoc`, square-dot branch; as above. | Size only; not run. | As above. |
| `cmbase.mf:303` | `spread:=2ceiling(spread#*hppp/2)+eps` (`compute_spread`) | Distance between the bars of `#` (punct.mf:45) and `=` (punct.mf:202), rounded up to an even number of pixels. MP +6.07 / +5.35 / +8.32 / +0.26; MF +0.50 / +1.56 / +0.39 / +1.00. The bars sit at `math_axis ± spread/2`, so each bar moves half of that. | Size only: a staircase in bar position. `#`'s branch (punct.mf:58) depends on x, not on spread. Missed by the spec's count. | Drop the rounding (`spread#*hppp`). Otherwise an interpolated instance and one generated directly can differ by up to 2 MP px. |
| `cmbase.mf:502` | `change_width`: `if r+shrink_fit-l=floor(charwd*hppp): w:=w+1;r:=r+1; else: w:=w-1;r:=r-1; fi` | Called when `odd(w-stem')` in i (romanl.mf:299), l (romanl.mf:387) and dotless i (romspl.mf:14). In MP, `r+shrink_fit-l` is exactly `charwd*hppp` (`hround` is the identity), which is not an integer, so the test fails and the glyph always narrows by 1 MP px. Logged: cmr10's i, l and dotless i have w = 137.34 px against charwd·pt = 138.34; cmr5's 99.30 against 100.30; cmb10's do not narrow. cmr17's are 2.32 units narrower. Everything placed from `w` (`.5w`, the dot) moves 0.5 px, so the outline sits half a MetaPost pixel off centre (2.0 units cmr10, 4.0 cmr5, 1.2 cmr17). The advance is not affected: since Ruling 28 the engine takes it from the TFM width (charwd), not from `w`, and the Phase 1 check asserts it. | **Structure scan.** This is a branch. `odd` rounds its argument, so the call flips as `w-stem'` crosses a half-integer, and the outcome already differs between cmr10 and cmb10. It changes `w`, not the paths or the knot count. | Make `change_width` a no-op in the overlay. The parity fix is a raster fit, and the ideal shape has none. This also gives w = charwd, which centres the outline in its advance again. |
| `cmbase.mf:533` | `rule_thickness:=ceiling(rule_thickness#*hppp)` | `rule.nib` and the thickness of `#`, `%`, `[`, `]` and `=`, rounded up to whole pixels. MP +0.32 / +0.48 / +0.45 / +0.28; MF ≤ +1.00. | Size only: no test reads it. `wd#` and the italic corrections use the sharp value. | Drop the rounding. |
| `cmbase.mf:534` | `heavy_rule_thickness:=ceiling(3rule_thickness#*hppp)` | Not used by any program in scope (math fonts only). | No. | None. |
| `cmbase.mf:605` | `for x=u*(1+floor(l/u)) step u until r-1:` (`makebox`) | Proof-sheet rules only. It runs only with `proofing>0`, and the replay mode sets `proofing:=0` (tools/mfrun/run.py). | No: never runs. | None. |
| `romanu.mf:612` | `x4l-x1l=floor(x4l-x1l+.5(x5r+mid_corr-x4r))` (W) | Fixes the diagonals' common run (`x2-x1=x4-x3=…`) so that `x4l-x1l` is a whole number of pixels. This moves the inner strokes by up to 1 px. It causes cmr5 W's reference gap (§4): 10.00 → 1.41 units without the floor. | **Structure scan (conditional).** The move feeds the crotch points z23, z45 and z67 and the notch tests `if y45<upper_notch` and `if y67>`/`y23>cap_notch_cut` (romanu.mf:617–624), which add or drop two knots. In the four fonts the tests cannot fire, because `cap_notch_cut#` is the design size (upper_notch < 0). A master with a small notch_cut would be at risk. | Drop the floor. The equation then reads `x5r+mid_corr=x4r`, the ideal the comment states. |
| `romanl.mf:331` | `rt x7l=floor .75u` (j, serif branch) | The bulb's right edge. MP −3.01 / −3.01 / −7.78 / −1.67; MF ≥ −0.37. It causes cmr5 j's reference gap (§4). | Size only. `bulb` and `x5r:=max(x,.5[x6r,x5])` pick values; the knots are the same. | Drop the floor. |
| `romanl.mf:683` | `x4l-x1l=floor(x4l-x1l+.5(x5r+mid_corr-x4r))` (w) | As in W: the inner strokes move by up to 1 px. | **Structure scan (conditional)**, as in W: notch tests at romanl.mf:688–695, which cannot fire while `notch_cut#` is the design size. | Drop the floor. |
| `romspl.mf:34` | `rt x7l=floor .75u` (dotless j) | As in j. | Size only. | Drop the floor. |
| `punct.mf:74` | `bot y3r=floor(if monospace: .7 else: .5 fi asc_height)` (%) | Bottom of the upper bowl. MP −3.68 / −3.68 / −3.68 / −1.86; MF −0.44. | Size only. | Drop the floor. |
| `punct.mf:256` | `rt x4=rt x6=ceiling(w-.4u)+eps` ([) | Right ends of the bars. MP +2.95 / +2.52 / +3.68 / +0.45; MF ≤ +0.89. This and the `-1` at punct.mf:252 cause cmr5 ['s reference gap. | Size only. | Drop the ceiling. |
| `punct.mf:275` | `lft x4=lft x6=floor .4u-eps` (]) | Left ends of the bars. MP −0.27 / −0.27 / −7.36 / −2.29; MF ≥ −0.80. This and the `+1` at punct.mf:271 cause cmr5 ]'s reference gap. | Size only. | Drop the floor. |

Summary: of the 16 sites, 10 run in the four fonts. Three are marked for
the structure scan: `change_width` (cmbase.mf:502), a branch whose outcome
already differs between masters, and the W and w floors (romanu.mf:612,
romanl.mf:683). The floors reach a knot count only when notch_cut is below
the glyph height. Every other site changes a size or a position. Most move
it by at most one MetaPost pixel; `2ceiling` at cmbase.mf:303 rounds the
spread up to an even number of pixels, so it can move it by up to two
(measured: +6.07 units, 1.5 MP px, in cmr10; +8.32 units in cmr5).

"Drop" cannot mean editing `sources/knuth/`. There are three ways to do it
in Phase 2, none tried here:

- a renamed overlay copy of the program, as PLAN.md already plans for
  flipping programs;
- an overlay redefinition of a macro (`change_width`, `compute_spread`);
- running the replay on a finer grid, so that every pixel quantity in §1
  and §2 becomes about 1 unit, as in the reference. METAFONT runs at
  2000 px/em within its 4096 limit, so MetaPost's `scaled` numbers
  probably would too.

The patch runs in §4 replace the constants with their 2000 px/em values,
which is what the third way would give, and they close every gap.

## 2. Literal pixel constants (Ruling 6)

These are a second kind of site: a literal number of pixels added to a
pixel quantity. Task 2 found the first few (notes/phase1-resolution.md).
To keep them out of §1's site count, the sites below are written as
`file.mf` and a line number.

**The search** is `python -m tools.check.pixel_literals` (`--list` prints
every hit with its category). It reads the 14 files in scope with comments
(`%` to the end of the line, outside strings) removed. With `N =
(\d+(\.\d+)?|\.\d+)` and `T = (?![\w#\[(./\d])`, so that the literal is
not a coefficient (`.5u`, `2vair`), a sharp value, a mediation, a call, a
fraction or part of a longer number, there are four patterns:

1. a signed literal, `[+-]\s*N T` (for example `h+1`, `-.9`, `+.5`);
2. a literal followed by a sign, `(?<![\w.#'\])@$])N\s*[+-]` (for
   example `1+vround`);
3. a comparison with a literal, `[<>]=?\s*N T`;
4. the same with the literal first, `(?<![\w.#'\])@$])N\s*[<>]`.

The patterns find 350 literals (379 pattern matches: a literal that two
patterns find, such as the `1` of `+.5u+1<=`, counts once). `eps` (0.00049
px) does not match, and was left out on purpose. Each literal goes to the
first of these categories that it fits, in this order, and none is left
over (`tests/test_floor_ceiling_audit.py` checks both, and these counts):

- 160: a pen angle in degrees: the second argument of `pos`/`penpos`
- 15: an angle in degrees elsewhere (`theta`, `angle`, `rotated`, `direction`)
- 135: a row of the §1 or §2 table
- 7: proof marks, cmbase.mf:605–616 (`makebox`/`maketicks`), run only with `proofing>0`
- 7: a `ligs` level test
- 11: a test against 0, a sign and not a pixel threshold
- 8: cmbase.mf:316–430, the math delimiter macros, which no program in scope calls
- 4: a loop bound or a label list
- 2: a dimensionless ratio (`gamma_`, `superness`)
- 1: a sharp (pt) value

Examples. Pen angles: `,-90)`, `,-180)`, `,-100)`, `theta+90)` and
`angle(z2-z1)+90)` as the second argument. Other angles: `theta=angle(…)+90`,
`theta_:=angle(…)-90`, `rotated (angle(…)-90)`, `theta=90-angle(…)` and
romanl.mf:108's `>75`. Tests against 0: `if jut<0`, `if dish>0`, `if y_<0`,
`if charic<0`, `if b<=0`, romanl.mf:606. `ligs`: roman.mf:6, 23–25 and
accent.mf's `iff ligs>0`. Loops and labels: punct.mf:134, 140. Ratios:
cmbase.mf:234 `1+gamma_*gamma_`, romand.mf:279 `superness-.5`. Sharp:
romsub.mf:20, `+.5 … flare#`, an italic correction. A row is a line that a
§1 or §2 row names (`pixel_literals.audit_rows`); the two hits of
cmbase.mf:605, a §1 site in `makebox`, count as a row, so proof marks have
7 of the 9 hits in 605–616. Angles are tried first, so a pen angle on a
row's line is not counted as the row.

One §2 row is not a hit: the W and w notch jogs (romanu.mf 617–624,
romanl.mf 688–695) are `+.5left`, a coefficient of a direction, which the
patterns leave out. It was found by reading the notch branches.

The rows below therefore hold every pixel literal the patterns find, and
the notch jogs. Sans-only and monospace-only branches are included and marked "keep".

Recommendations: **scale** means k pixels of the 2000 px/em reference
(k units at UPM 2000), which matches the loose reference and keeps every
jog a non-zero segment. **zero** means remove the constant, which is right
where its only purpose is raster fitting. **keep** means it has no effect
in the roman designspace, so leave it alone.

| site | expression | effect | can change shape or branch as parameters move? | Phase 2 action |
|---|---|---|---|---|
| `cmbase.mf` 594 | `shrink_fit:=1+hround(2letter_fit#*hppp)-2letter_fit` | Every glyph is drawn 1 px narrower (Task 2, Ruling 5). | Size only. | zero (already done: the overlay sets `shrink_fit:=0`) |
| `cmbase.mf` 502–503 | `w:=w+1` / `w:=w-1` (`change_width`) | See §1. | Branch (see §1). | zero (no-op `change_width`) |
| `cmbase.mf` 522 | `if $<3: $:=3` for notch_cut, cap_notch_cut | A minimum notch depth of 3 px. Has no effect: both are the design size in the four fonts. | It feeds the notch branches (knots) in W, w, M, N and 4, but only for a master with a tiny notch_cut. | scale |
| `cmbase.mf` 532 | `fudged$:=fudged$+1` (loop) | Never iterates in MP. `hround` is the identity, so `fudged$>.9fudge*$` holds at once. | No. | zero (already in effect) |
| `cmbase.mf` 422 | `good.x(w+.5)` (`big_sqrt`) | Math fonts only. | No. | keep |
| `romanu.mf` 47 | `middle_weight=.6vair+.5` (B) | The middle strokes of both lobes are 0.5 px heavier. In the narrow wedge where the lobes meet, the extra weight moves the wedge's tip a long way. This causes the cmr10, cmb10 and cmr5 B reference gaps (§4). | Size only. | scale |
| `romanu.mf` 174 | `y0=good.y(.1[bar_height,x_height]+1)` (G) | Height of the stem and serif. Causes the cmr5 G gap. | Size only. | scale |
| `romanu.mf` 510 | `bot y1=vround 2/3h+1; top y8=vround 1/3h-1` (S) | Heights of the barbs. Causes the cmr5 S gap. | Size only. | scale |
| `romanu.mf` 344, 346, 380, 382 | `(x1'+1,upper_notch)`, `(x3'-1,…)`, `(x4'-1,lower_notch)` (M, N) | Width of the jog inside the notch branches. Has no effect: the notch tests do not fire in the four fonts. | The jog is inside a branch that adds knots, but the tests themselves have no pixel constant. | keep |
| `romanu.mf` 349 | `(x0+.5,lower_notch)--(x0-.5,lower_notch)` (M) | As above. | As above. | keep |
| `romanu.mf` 617–624; `romanl.mf` 688–695 | `(x45,upper_notch)+.5left` … (W, w notches) | As above. The patch run confirms they play no part in cmr5 W. | As above. | keep |
| serif-clearance tests | `if rt x…r+cap_jut+.5u+1<=lft x…l-cap_jut` and the like: `romanu.mf` 36–37 A, 231–232 H, 299–300 K, 588–589 V, 633–636 W, 672–675 X, 707–708 Y; `romanl.mf` 286–287 h, 374–375 k, 411–412 m, 431–432 n, 658–659 v, 704–707 w, 742–745 x, 787–788 y; `greeku.mf` 88–89 Λ, 139–140 Π; `romspu.mf` 48–49 Æ; `+.5u+2` in `romlig.mf` 26–27, 52–53, 85–86, 111–112, 151–152 | Keep the inner serifs at least 1 px apart (2 px in ligatures), else shorten them. | A branch, but value only. Both branches give the same paths, and `inner_jut` is continuous at the switch (the solved value equals `jut` there). The constant moves the switch point by 1 MP px. | scale |
| `romanl.mf` 20 (a), 94 (c); `romspl.mf` 113 (æ) | `y1=min(bh+.5flare+2vair+2, …)` | Bulb height: 2 px higher. Causes the cmr10 a, æ and c gaps. | Value only (a `min`). | scale |
| `romanl.mf` 97 (c), 158 (e); `romspl.mf` 96 (æ), 150 (œ) | `y5=max(good.y(.5bar_height-.9), …)` | Height of the lower terminal: 0.9 px lower. Causes the cmr5 c and e gaps. | Value only (a `max`). | scale |
| `romanl.mf` 183; `romlig.mf` 24 | `lft x2l=hround(w-.75u+.5)` (f, ff) | A rounding aid for METAFONT. In MP it moves the bulb by 0.5 px. | Size only. | scale |
| `romanl.mf` 187; `romlig.mf` 32, 63, 89, 123, 157 | `lft x3=hround .5u-1` (f bar) | The bar's left end, 1 px further out. Causes the cmr5 f gap. | Size only. | scale |
| `romanl.mf` 183, 189 | `hround(w-.5u)+1`, `.75u+1` | Monospace branches only. | No. | keep |
| `romanl.mf` 226 | `bot y13r=-d-oo-1` (g) | The loop's bottom, 1 px lower (Task 2). Causes the cmr5 g gap. | Size only. | scale |
| `romanl.mf` 261, 267 | `bot y9r=-d-o-1` (variant g) | `variant_g` is false in the four fonts. | No. | keep |
| `romanl.mf` 305 | `x3=x1-.5` (i, sans branch) | Only when `serifs` is false. | No. | keep |
| `romanl.mf` 306 (i), 325 (j) | `top y4r=h+1` | Top of the dot, 1 px higher. Causes the cmr5 i and j gaps. | Size only. `if bot y4l-top y1<slab` (romanl.mf 307, 326) then reassigns `y4l`, a value. | scale |
| `romanl.mf` 519 | `rt x5r=hround(w-.5u+.5)` (r, serif branch) | The bulb, 0.5 px further right; the same kind as romanl.mf 183. It runs in all four fonts. Set to its reference size, it takes cmr5 r's loose gap from 5.10 to 3.16 units. | Size only. | scale |
| `romanu.mf` 209 | `top y0=1+vround .35[bar_height,x_height]` (G, sans branch) | Only when `serifs` is false. | No. | keep |
| `romlig.mf` 57 (fi), 117 (ffi) | `x13=x11-.5`, `x23=x21-.5`; `top y14r=min(…)+1`, `top y24r=min(…)+1` | The dot's position and height, sans branch only (`else:` of `if serifs`). romlig is also not loaded when `ligs<=1` (cmr5). | No. | keep |
| `romspl.mf` 40 | `top y4r=min(2x_height,h+1)` (dotless j) | Sans branch only. | No. | keep |
| `romspl.mf` 66 | `lft x8r=min(hround(stem_edge+.5u+1),…)` (ß) | Position of the ß's lower right side. | Value only (a `min`). | scale |
| `romspl.mf` 75 | `y8l:=good.y(y8l+.5)` (ß, sans branch) | Only when `serifs` is false. | No. | keep |
| `greeku.mf` 59 | `lft x5=w-rt x6=hround(x2l+u)+1` (Θ) | The bar's serifs, 1 px further in (Task 2). | Size only. | scale |
| `romand.mf` 39 | `(x4l,h+o+1)` (1) | Top edge of an `erase` region that lies above the ink. | No visible effect. | keep |
| `romand.mf` 121 | `top y5r=vround(5/18[slab,h-light_stem]+1 …)` (4) | The bar, 1 px higher. Causes the cmr5 4 gap. | Size only. | scale |
| `romand.mf` 131 | `if y0<h-cut: … (x1l-1,h-cut)` (4) | A jog in a branch that adds a knot. `cut=.75notch_cut`, so the branch does not run in the four fonts. | The branch adds knots but has no pixel constant; the jog is 1 px. | keep |
| `romand.mf` 210 | `hround(x5-.5)` (6) | Sans branch only. | No. | keep |
| `romanp.mf` 91 (?), 112 (¿); `punct.mf` 20 (!), 36 (¡) | `bot y6=1+.25[…]`, `top y6=…-1`, `bot y2=…+1`, `top y2=…-1` | The end of the stem nearest the dot, 1 px further from it. Causes the cmr5 !, ¡, ? and ¿ gaps. | Size only. | scale |
| `punct.mf` 58–61 | `if x5>x6+1: (good.x(x15+.5),y1)--(good.x(x15-.5),y1)…` (#) | Jogs of ±0.5 px where each diagonal crosses a bar; part of the cmr5 # gap. | **Structure scan.** `x5>x6+1` adds four knots per diagonal, with a 1 px threshold. It holds by far: x5−x6 is about 4.5u minus the pen radius in every CM font. | scale |
| `punct.mf` 226 | `good.y(.1[y10,y8]-.5)` (@) | Half a pixel lower. | Size only. | scale |
| `punct.mf` 252 ([), 271 (]) | `hround(2.5u-.5side_thickness)-1-eps`, `…+1+eps` | The stem, 1 px further out. Causes the cmr5 bracket gaps, together with punct.mf:256 and 275. | Size only. | scale |
| `accent.mf` 88 | `hround min(hair,u+.5)`, `vround min(vair,(h-x_height)/6+.5)` (ring) | Inside a `min`. | Value only. | scale |
| `accent.mf` 108 | `top y1=-o-2` (cedilla, sans branch) | Only when `serifs` is false. | No. | keep |
| `accent.mf` 154, 209 | `top y2r=h+1` (dot accent, umlaut) | 1 px higher (Task 2: dot accent). | Size only. | scale |

None of these constants changes a knot count in the four fonts. Two need
the structure scan: `#`'s `x5>x6+1`, whose threshold is far away, and
notch_cut's 3 px minimum, which has no effect here. The rest are size and
position.

Task 2's outcome (b) sites (notes/phase1-resolution.md, "What remains at
2000 px/em") are all covered: cmbase.mf:594, 303 and 533–534; romanl.mf:226,
286 and 374; greeku.mf:59; accent.mf:154; punct.mf:252, 256 and 275.

## 3. Rounding macros that mfplain makes identities

Summary only. Counts are in the programs in scope, comments left out:

- `hround` 451, `vround` 136, `good.x` 44, `good.y` 61, `Vround` 17;
- `define_whole_pixels` 2, `define_whole_vertical_pixels` 1,
  `define_whole_blacker_pixels` 10, `define_whole_vertical_blacker_pixels`
  1, `define_corrected_pixels` 1;
- `lowres_fix` 5 calls; `round` 0.

Under mfplain every one of these is the identity at any resolution, not
only at high resolution: `vardef hround primary x = x enddef`, likewise
`vround`, `round` and `good.*`. `define_whole_*` is `define_pixels`, and
`lowres_fix` does nothing. `Vround` is left as a `max` with `min_Vround`,
which picks a value but rounds nothing. So the MetaPost replay, and the
engine that follows it, already has the ideal shape for all of them. In
the METAFONT reference at 2000 px/em they move points by at most 0.5 unit
(whole pixels), or about 1 unit for `good.x`/`good.y` with a pen offset.
That is under the tight tolerance, and it goes to 0 as resolution grows.
They cause none of the reference gaps: the patch runs in §4 close every
gap without touching them.

The only roundings that are not identities in the replay are `floor` and
`ceiling` (primitives, §1), `odd` (MetaPost rounds its argument;
`change_width`, §1) and the literal constants of §2.

## 4. Reference gaps

**Ruling 26.** Phase 1 accepts the 23 exceptions below as documented
deviations from the ideal shape. A Phase 2 item removes or scales the
pixel constants and floors through the overlay (§1–§2), and then drops the
exceptions.

These are the glyphs where the logged MetaPost paint (the tight reference)
is more than LOOSE_UNITS (6.0) from METAFONT's GF at 2000 px/em. The
engine's loose distance equals the paint's (`ref_loose`) in every case.
The engine follows MetaPost, so **its outlines carry the same offsets**:
every pixel constant and floor below sits in the engine's shape at
MetaPost's resolution, 1/49.8 pt. These are real deviations from the ideal
shape, up to about 24 units (cmr5 B). They are not artefacts of the
check.

Distances were measured with the rasteriser at 64 chords per cubic (Ruling
20), from a fresh MetaPost run against `reference/<font>/<font>.gf`. The
crops are 80 × 80 units around the worst spot. They show the logged paint
as a red outline (rasterised at 8 px per unit) over the GF pixels (grey),
with the worst spot circled in blue. Those files were in the plan's
working folder and were deleted at merge. The same close-ups, with the
constants-removed shape drawn over them, are regenerated by
`python -m tools.check.pixel_variants cmr10 cmb10 cmr5 cmr17 --keep RUNS`
then `python -m tools.check.pixel_figures RUNS cmr10 cmb10 cmr5 cmr17`, into
`notes/evidence/pixel-constants/gaps.png`.

### Evidence: not a replay or logging difference

1. **Same grid, same result.** I ran METAFONT at MetaPost's own grid (1/49.8
   pt, with `shrink_fit` matched) and compared it with the logged paint
   (`tools.mfrun.raster_check.check_font(font, ppe=None,
   match_shrink_fit=True)`). Every gap glyph has 0 pixels away from
   METAFONT's edges; cmr10 a has 1. The brackets match exactly (0
   flipped). At 2000 px/em the same glyphs have hundreds to tens of
   thousands. When both programs run the glyph on the same grid, they make
   the same shape. A replay or logging bug would not depend on the grid.
2. **The constant explains the gap.** For each gap I reran MetaPost on a
   scratch copy of the sources. The suspected constant was replaced by its
   size in the reference: k px became k·(49.8·ds/2000) MetaPost pixels, and
   a `floor`/`ceiling` was removed. `sources/knuth/` was not touched. Each
   gap closed:

| font | glyph | ref_loose | site patched | ref_loose after |
|---|---|---|---|---|
| cmr10 | a (97) | 8.00 | romanl.mf:20 `+2` | 2.00 |
| cmr10 | æ (26) | 8.00 | romspl.mf:113 `+2` | 3.00 |
| cmr10 | c (99) | 7.62 | romanl.mf:94 `+2`, :97 `-.9` | 1.41 |
| cmr10 | B (66) | 10.00 | romanu.mf:47 `+.5` | 2.00 |
| cmb10 | B (66) | 10.00 | romanu.mf:47 `+.5` | 2.00 |
| cmr5 | ! ¡ ? ¿ (33, 14, 63, 15) | 7.62 each | punct.mf:20, 36; romanp.mf:91, 112 `±1` | 1.00 each |
| cmr5 | # (35) | 6.40 | punct.mf:58–61 `±.5` jogs; with cmbase.mf:303 `2ceiling` spread as well | 4.47; 1.41 |
| cmr5 | [ ] (91, 93) | 7.00 each | punct.mf:252, 271 `∓1`; :256 `ceiling`, :275 `floor` | 1.00, 0.00 |
| cmr5 | B (66) | 24.02 | romanu.mf:47 `+.5` | 1.00 |
| cmr5 | G (71) | 7.00 | romanu.mf:174 `+1` | 1.00 |
| cmr5 | S (83) | 8.00 | romanu.mf:510 `±1` | 1.00 |
| cmr5 | W (87) | 10.00 | romanu.mf:612 `floor` (the notch jogs at 617–624: no change) | 1.41 |
| cmr5 | c, e (99, 101) | 7.00, 6.32 | romanl.mf:97, 158 `-.9` | 2.00, 1.41 |
| cmr5 | f (102) | 7.00 | romanl.mf:187 `-1` | 4.47; with romanl.mf:183's `+.5` (the bulb) as well, 1.41 |
| cmr5 | g (103) | 8.00 | romanl.mf:226 `-1` | 1.41 |
| cmr5 | i (105) | 9.22 | romanl.mf:306 `+1` | 5.83; with `change_width` (cmbase.mf:502–503) a no-op as well, 2.00 |
| cmr5 | j (106) | 9.00 | romanl.mf:331 `floor` and :325 `+1` | 1.00 (the floor alone: 8.00, then the dot is worst) |
| cmr5 | 4 (52) | 7.07 | romand.mf:121 `+1` | 1.00 |

The two residuals are the same kind of site. f's is the bulb's rounding
aid `+.5` (romanl.mf:183), which in MetaPost moves the bulb half a pixel.
i's is `change_width`, which narrows i's `w` by one MetaPost pixel (§1):
everything placed from `w` moves half a pixel, about 4 units of outline at
cmr5, the dot and stem included, not only the advance.

### The patch runs, recorded

Each run copies `sources/knuth/` to a scratch directory, replaces text in
the copy (never in `sources/knuth/`), runs `tools.mfrun.run.run_mp` on the
copy (its `KNUTH` pointed there) and on the original, and measures
ref_loose, the logged paint against `reference/<font>/<font>.gf` at 1 px
per unit (`compare.boundary_distance` of `paint` and the GF bitmap, as
`check_glyph` does). `f` is one reference pixel in MetaPost pixels,
49.8 · design size / 2000: 0.249 at 10 pt, 0.1245 at 5 pt. A replacement
turns a literal of k pixels into k·f, and drops a `floor`/`ceiling`. Rerun
on 2026-12-25; every value matched the table above.

| run | font, glyphs (ref_loose before → after) | file:line | text | replaced by |
|---|---|---|---|---|
| bulb | cmr10 a 8.00 → 2.00, c 7.62 → 1.41 (æ unchanged, 8.00); cmr5 c 7.00 → 2.00, e 6.32 → 1.41 | romanl.mf:20 | `y1=min(bh+.5flare+2vair+2,` | `y1=min(bh+.5flare+2vair+2*f,` |
| | | romanl.mf:94 | `y1=min(bar_height+.5flare+2vair'+2,` | `…+2vair'+2*f,` |
| | | romanl.mf:97, 158 | `.5bar_height-.9)` | `.5bar_height-.9*f)` |
| ae | cmr10 æ 8.00 → 3.00 | romspl.mf:113 | `y1=min(bar_height+.5flare+2vair+2,` | `…+2vair+2*f,` |
| B | cmr10 B 10.00 → 2.00; cmb10 B 10.00 → 2.00; cmr5 B 24.02 → 1.00 | romanu.mf:47 | `middle_weight=.6vair+.5;` | `middle_weight=.6vair+.5*f;` |
| excl | cmr5 ¡ ¿ ! ? 7.62 → 1.00 each | punct.mf:20 | `bot y2=.25[top y4r,x_height]+1;` | `…+f;` |
| | | punct.mf:36 | `top y2=.25[bot y4l,h-x_height]-1;` | `…-f;` |
| | | romanp.mf:91 | `bot y6=1+.25[top y8r,x_height];` | `bot y6=f+.25[…];` |
| | | romanp.mf:112 | `top y6=.25[bot y8l,h-x_height]-1;` | `…-f;` |
| hash | cmr5 # 6.40 → 4.47 | punct.mf:58–61 | `+.5),y1)--(good.x(x15-.5)` and the same for x36, x27, x48 | `+.5*f),y1)--(good.x(x15-.5*f)` … |
| hash2 | cmr5 # 6.40 → 1.41 | as hash, and cmbase.mf:303 | `spread:=2ceiling(spread#*hppp/2)+eps;` | `spread:=spread#*hppp+eps;` |
| brackets | cmr5 [ 7.00 → 1.00, ] 7.00 → 0.00 | punct.mf:252 | `hround(2.5u-.5side_thickness)-1-eps` | `…-f-eps` |
| | | punct.mf:256 | `ceiling(w-.4u)+eps` | `(w-.4u)+eps` |
| | | punct.mf:271 | `hround(w-2.5u+.5side_thickness)+1+eps` | `…+f+eps` |
| | | punct.mf:275 | `floor .4u-eps` | `.4u-eps` |
| G | cmr5 G 7.00 → 1.00 | romanu.mf:174 | `y0=good.y(.1[bar_height,x_height]+1)` | `…+f)` |
| S | cmr5 S 8.00 → 1.00 | romanu.mf:510 | `bot y1=vround 2/3h+1; top y8=vround 1/3h-1;` | `…+f; …-f;` |
| Wfloor | cmr5 W 10.00 → 1.41 | romanu.mf:612 | `x4l-x1l=floor(x4l-x1l+.5(x5r+mid_corr-x4r));` | `x4l-x1l=(x4l-x1l+.5(x5r+mid_corr-x4r));` |
| Wnotch | cmr5 W 10.00 → 10.00 | romanu.mf:617, 618, 620, 621, 623, 624 | `(x45,upper_notch)+.5left{up}` and the five like it | `+.5*f*left{up}` … |
| fbar | cmr5 f 7.00 → 4.47 | romanl.mf:187 | `lft x3=hround .5u-1;` | `…-f;` |
| fbar183 | cmr5 f 7.00 → 1.41 | as fbar, and romanl.mf:183 | `lft x2l=hround(w-.75u+.5) fi;` | `…+.5*f) fi;` |
| gloop | cmr5 g 8.00 → 1.41 | romanl.mf:226 | `bot y13r=-d-oo-1;` | `…-f;` |
| idot | cmr5 i 9.22 → 5.83 | romanl.mf:306, 325 | `top y4r=h+1;` | `top y4r=h+f;` |
| idotcw | cmr5 i 9.22 → 2.00 | as idot, and cmbase.mf:503 | ` else: w:=w-1; r:=r-1; fi fi enddef;` | ` else: fi fi enddef;` |
| jfloor | cmr5 j 9.00 → 8.00 | romanl.mf:331 | `rt x7l=floor .75u fi` | `rt x7l=.75u fi` |
| jboth | cmr5 j 9.00 → 1.00 | as jfloor, and romanl.mf:306, 325 | `top y4r=h+1;` | `top y4r=h+f;` |
| four | cmr5 4 7.07 → 1.00 | romand.mf:121 | `5/18[slab,h-light_stem]+1` | `…+f` |
| rbulb | cmr5 r 5.10 → 3.16 | romanl.mf:519 | `rt x5r=hround(w-.5u+.5);` | `…+.5*f);` |

### The gaps, grouped by cause

Every gap has one cause: **pixel arithmetic in the program**. MetaPost
does it on the 1/49.8 pt grid and METAFONT on a 1/2000 em grid. The ideal
shape, the infinite-resolution limit, has neither, and the MetaPost shape
is the further from it. cmr5 has most of the gaps because its MetaPost
pixel is 8.03 units: a 1 px constant comes to 8.03 − 1 = 7.03 units
between the references, plus rounding. In the 10 pt fonts a 1 px constant
is a gap of only 3 units, so only the 2 px constant and the amplified B
exceed 6. In cmr17 a 1 px constant is a gap of 1.3 units.

**Verdict for all three groups: (a).** It is not a MetaPost replay or
logging difference, because the same grid gives the same shape. Under
Ruling 26 the exceptions are accepted for Phase 1 as documented
deviations: the engine follows its tight reference exactly, so it carries
these offsets too. The fix belongs to Phase 2: the scale/zero
recommendations in §1–§2. Strictly, the rounding is the program's at both
grids rather than METAFONT's alone. The reference is the closer of the two
to the ideal.

1. **A literal pixel offset on a position** (§2). The gap is about
   k·(MetaPost px − 1) units.
   - cmr10 a, æ, c: the bulb's `+2`, 2·(4.016 − 1) = 6.0 units, plus edge
     rounding. These are 8.00, 8.00 and 7.62 at the bulb's top edge, where
     it meets the arc.
   - cmr5 ! ¡ ? ¿: the stem end next to the dot, `±1`.
   - cmr5 G, S, 4, f, g, i: the serif, barb, bar, bar end, loop bottom and
     dot top, `±1` each.
   - cmr5 c, e: the terminal, `-.9`.
   - cmr5 #: the `±.5` jogs, together with the even-pixel `spread`
     (cmbase.mf:303).
   - Crops: cmr5-033 (!), cmr10-097 (a), cmr10-026 (æ), cmr10-099 (c),
     cmr5-099 (c), cmr5-101 (e), cmr5-071 (G), cmr5-083 (S), cmr5-052
     (4), cmr5-102 (f), cmr5-103 (g), cmr5-105 (i), cmr5-035 (#), and
     cmr5-014, 015, 063 (¡ ¿ ?).
2. **A literal half pixel of weight, amplified by a narrow wedge.** B's
   `middle_weight=.6vair+.5` (romanu.mf:47) thickens both lobes' middle
   strokes by 0.5 MP px. Between the lobes the gap closes to a wedge with
   a small angle, so a thickening δ moves the wedge's tip by about δ
   divided by the tangent of the wedge's half-angle. The gaps are cmr10
   and cmb10 10.00 (from 1.5 units of weight) and cmr5 24.02 (from 3.5
   units). The worst spot in each is the GF's tip, further in than the
   paint's. Crops: cmr10-066, cmb10-066, cmr5-066.
3. **`floor`/`ceiling` on MetaPost's grid** (§1). cmr5 j's bulb is
   `floor .75u`, −7.78 units in MP against −0.17 in MF; the worst spot is
   the paint's crotch between bulb and arc. cmr5 W's inner strokes are
   placed by the `floor` at romanu.mf:612; the worst spot is the paint's
   middle apex, 10 units above the GF's. cmr5 [ and ] combine a `∓1` stem
   offset with the bars' `ceiling`/`floor`. Crops: cmr5-106 (j), cmr5-087
   (W), cmr5-091 and cmr5-093 ([ ]).

Nothing is unexplained.

### cmr10 a and æ: the spot at (227.5, 573.5)

The current `compare.py` reason says this spot was looked at by hand. It
had not been until now. (227.5, 573.5) is the bottom edge of a's bulb.
y1 = bh + .5flare + 2vair + 2 is 6.0 units higher in MetaPost than in the
reference, so the GF's bulb bottom is 6 to 7.6 units below the paint's.
The crops are `cmr10-097-bulb-bottom.png` and `cmr10-026-bulb-bottom.png`.

At 64 chords the worst spot moved to the bulb's top edge, (232.5, 755.5),
and ref_loose rose from 7.62 to 8.00 for both a and æ. It is the same
offset, measured at the other side of the same bulb. æ's bulb comes from
its own line, romspl.mf:113, not from romanl.mf:20: the patch to romanl
left æ at 8.00, and the patch to romspl.mf:113 brought it to 3.00.

### cmr10 B: 9.00 → 10.00 at 64 chords

The engine did not change; the reference did. I measured with the current
engine (k = 3, m = 1) and set the rasteriser's `FLATTEN_STEPS`:

| chords | engine loose | ref_loose |
|---|---|---|
| 16 | 10.00 | 9.00 |
| 64 | 10.00 | 10.00 |

At 16 chords the logged paint's lobe edges near the wedge were flattened
inside the curve, which made the paint's wedge about one pixel closer to
the GF's. At 64 chords the paint follows the curve, as the engine's cubics
do, and engine = ref_loose again. This is the same mechanism as the
chord-sagitta effect in notes/phase1-resolution.md, "The shrink_fit test
at 64 chords". It is not a regression. The current exception (11.0) was
computed from the 16-chord ref_loose. It still covers 10.00, but the
proposed value below comes from the 64-chord measurement.

### Proposed `LOOSE_EXCEPTIONS` (for Task 11 part 2)

allowed = ref_loose at 64 chords + TIGHT_UNITS (2.0). The engine's loose
distance equals ref_loose in every row. cmr17 has no gaps: its worst
loose distance is 5.10 (W).

```python
LOOSE_EXCEPTIONS: dict[str, dict[int, tuple[float, str]]] = {
    "cmr10": {
        26: (10.0, "MetaPost paint vs GF 8.00 at (232.5, 755.5): bulb +2 px, romspl.mf:113 (notes/phase1-floor-ceiling.md §4)"),
        66: (12.0, "MetaPost paint vs GF 10.00 at (908.5, 714.5): middle_weight +.5 px in the lobe wedge, romanu.mf:47 (§4)"),
        97: (10.0, "MetaPost paint vs GF 8.00 at (232.5, 755.5): bulb +2 px, romanl.mf:20 (§4)"),
        99: (9.62, "MetaPost paint vs GF 7.62 at (722.5, 767.5): bulb +2 px, romanl.mf:94 (§4)"),
    },
    "cmb10": {
        66: (12.0, "MetaPost paint vs GF 10.00 at (953.5, 717.5): middle_weight +.5 px in the lobe wedge, romanu.mf:47 (§4)"),
    },
    "cmr5": {
        14: (9.62, "MetaPost paint vs GF 7.62 at (385.5, 604.5): stem end -1 px, punct.mf:36 (§4)"),
        15: (9.62, "MetaPost paint vs GF 7.62 at (593.5, 604.5): stem end -1 px, romanp.mf:112 (§4)"),
        33: (9.62, "MetaPost paint vs GF 7.62 at (385.5, 395.5): stem end +1 px, punct.mf:20 (§4)"),
        35: (8.4, "MetaPost paint vs GF 6.40 at (971.5, 793.5): +-.5 px jogs, punct.mf:58-61, and 2ceiling spread, cmbase.mf:303 (§4)"),
        52: (9.07, "MetaPost paint vs GF 7.07 at (220.5, 414.5): bar +1 px, romand.mf:121 (§4)"),
        63: (9.62, "MetaPost paint vs GF 7.62 at (593.5, 395.5): stem end +1 px, romanp.mf:91 (§4)"),
        66: (26.02, "MetaPost paint vs GF 24.02 at (1200.5, 714.5): middle_weight +.5 px in the lobe wedge, romanu.mf:47 (§4)"),
        71: (9.0, "MetaPost paint vs GF 7.00 at (1212.5, 554.5): serif height +1 px, romanu.mf:174 (§4)"),
        83: (10.0, "MetaPost paint vs GF 8.00 at (254.5, 454.5): barb -1 px, romanu.mf:510 (§4)"),
        87: (12.0, "MetaPost paint vs GF 10.00 at (1327.5, 1034.5): floor on MetaPost's grid, romanu.mf:612 (§4)"),
        91: (9.0, "MetaPost paint vs GF 7.00 at (346.5, 1492.5): stem -1 px and ceiling, punct.mf:252, 256 (§4)"),
        93: (9.0, "MetaPost paint vs GF 7.00 at (111.5, 1492.5): stem +1 px and floor, punct.mf:271, 275 (§4)"),
        99: (9.0, "MetaPost paint vs GF 7.00 at (1036.5, 268.5): terminal -.9 px, romanl.mf:97 (§4)"),
        101: (8.32, "MetaPost paint vs GF 6.32 at (1041.5, 273.5): terminal -.9 px, romanl.mf:158 (§4)"),
        102: (9.0, "MetaPost paint vs GF 7.00 at (140.5, 853.5): bar end -1 px, romanl.mf:187 (§4)"),
        103: (10.0, "MetaPost paint vs GF 8.00 at (587.5, -340.5): loop bottom -1 px, romanl.mf:226 (§4)"),
        105: (11.22, "MetaPost paint vs GF 9.22 at (312.5, 1327.5): dot top +1 px, romanl.mf:306 (§4)"),
        106: (11.0, "MetaPost paint vs GF 9.00 at (135.5, -325.5): floor .75u on MetaPost's grid, romanl.mf:331 (§4)"),
    },
}
```

That is 23 entries: cmr10 4 (æ, 26, is outside the Phase 1 scope but
already had an entry), cmb10 1 and cmr5 18.
