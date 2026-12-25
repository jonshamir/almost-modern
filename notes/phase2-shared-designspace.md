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
