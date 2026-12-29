# Task 16 report: Spike, a serif axis (re-run at 14dd568)

Status: DONE_WITH_CONCERNS

## Note first: this task had already been run once

Task 16 was run early on 2026-12-26 with Jon's yes and committed as e1abd30
(progress.md line 60). That version is the "Spike: serif axis (2026-12-26)"
section of notes/phase2-shared-designspace.md. It predates the structure
plan (Task 7). So this run does not repeat it. It re-runs the spike against
Phase 2's product `make_plan`, to find which of the first spike's
workarounds the product now covers and what is still missing.

## What was done

- `notes/evidence/shared-designspace/spike/plan_spike.py` is new. It runs cmr10 (t = 0) and the sans end
  (t = 1: cmss10's numbers with cmr10's serifs, square_dots and hefty) for H, n, a and e
  through a scratch copy of the overlay. It runs 9 stages and gives each stage's masters (0, 1 and 0, .5, 1) to
  `tools.geom.plan.make_plan`. It builds the masters and test points with the plan, writes
  `spike/plan_spike.md`, and renders `serif-axis-plan.png`. It uses 4 workers.
- `notes/evidence/shared-designspace/spike/zero_dish.py` is new. It holds the throwaway engine rule for a
  zero-depth dish, monkeypatched inside the spike's own processes only. Nothing in `tools/`
  changes on disk.
- The overlay patches are the first spike's S1 (the serif side is passed explicitly, and
  `if dish>=0` and `if drop>=0` erase at zero). The bulb patch was redone for the new
  almbase.mf:128, which the y fix changed.
- `notes/phase2-shared-designspace.md` has a new section, "Spike re-run against the
  structure plan (2026-12-29)", with the findings and an updated recommendation.

## Findings

| stage | H | n | a | e |
|---|---|---|---|---|
| cmsxb10 (switches only) | refused | refused | refused | plans |
| + overlay patches | refused | refused | refused | plans |
| + a's hook forced | refused | refused | plans | plans |
| + floor on dish# only | plans | plans | plans | plans |
| + floors on jut#, cap_jut#, tiny# only | refused | refused | plans | plans |
| + engine reads zero-depth lens, no floors | refused | refused | plans | plans |
| + ... never as a hole, no floors | plans | plans | plans | plans |

- t = 0 of every stage is cmr10 exactly: the same signature, 0 units.
- Phase 2's never-delete (`stretches`) now does what the first spike's `pad` did. It also
  makes the jut#, cap_jut# and tiny# floors unnecessary.
- The one engine gap is a zero-depth dish. A lens with no area is not seen by `as_dish` and
  `overlap`. At jut# = 0 its tips also sit on the stem's corners, so the stem reads it as a
  hole. Two rules fix both, and then all four glyphs plan with no floors. The alternative is a
  sub-unit dish# floor at the sans end, the same route as the main line's overshoot floor.
- New since the first spike: the y fix's guard (almbase.mf:128) raises `bulb: no cut` at sans
  numbers in 21 characters (a c f j y 2 3 5 6 9 ? and others). A serif axis needs a fallback
  to a zero-length arc there, which is a one-line overlay change. It does not touch the roman box.
- The a still needs its hook forced. The arm hook is still the 7's alone.
- Blend error with masters at 0, .5 and 1 is 2–10 units against the 80-unit tolerance.
- The sans end is still a roman-construction sans, not cmss10. The first spike measured
  a 188 units and e 85 units from cmss10.

## Recommendation

Not in 1.0. The sans stays a separate file (Phase 6). The structural cost is
now small for these four glyphs: a zero-depth dish rule (about half a day, or
a dish floor), a one-line bulb fallback, and a general arm hook. The real
costs are size and the gap between the sans end and cmss10. Size is already
7.2–7.6 KB/glyph against a 2.5 KB budget, and the sans side adds masters and
gvar for every serif point. Matching cmss10 needs alternates or rewritten
terminals. Revisit after per-glyph masters (PLAN Phase 3) as a
"roman-construction sans" axis with a sparse sans side.

## Concerns

- This was a duplicate dispatch. The original spike is e1abd30. This run adds the
  product-plan comparison and does not replace it.
- Only H, n, a and e were tested. The 128-glyph count, the arm hook and the sans-gap numbers are
  still the first spike's, from before Task 7.
- The zero-depth dish rule is a monkeypatch that inflates the lens to 0.2 units. Laying the cut
  back onto the chord at exactly zero depth was not tried.
- Running `plan_spike.py` downloaded nothing, but `uvx ruff` was fetched once to lint the
  new files.
