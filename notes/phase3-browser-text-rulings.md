# Phase 3a (browser text): rulings and deferred minors

Copied from the SDD ledger at merge, 2027-01-01, so they outlive the ledger.
Plan: `docs/superpowers/plans/2026-12-30-browser-text.md`.

## Jon's rulings

- 2027-01-01: keep the straight quotes like Knuth: no kern after f or ff
  before U+0027 or U+0022 (final review I1). At cmb10 the quote overlaps
  the f's arm (Chief's −26.2 units, staff's −3.3); Knuth's curly ” overlaps
  f/ff at 18–19 anchors in TeX too
  (`notes/evidence/phase3/browser-text/straight-quotes-after-f.md`).
- Earlier: real straight quotes; no ligatures at cmr5; cmbx5 keeps its
  ligatures like Knuth; HarfBuzz's one-unit normalization differences
  accepted (option a).

## Controller rulings

- Ruling: plan paths almost-modern -> computer-postmodern and Task 1 step 1 made a worktree instead of switching the main checkout — the folder was renamed and two plans run in parallel — none
- Ruling: spec Goal 1 parenthesis corrected (MetaPost TFM, not ref.tfm) in f8ff80e — pre-flight finding 8 — none
- Ruling: B1 tfm_ligatures keeps only ligatures whose first input is f or f_f; Task 4 test at cmr5 == {} — cmr5's !` ?` ligatures sit at f_f_i/f_f_l codes — strict run fails at cmr5 if wrong
- Ruling: B2 Task 12 is a cold build (1.5–3 h) then cold --strict; Task 7 deviations runs cold; controller coordinates every long run with the point-reduction branch (ask before) — engine/overlay edits change cache keys — surprise multi-hour runs
- Ruling: B3 second-merged branch keeps order quantize → drop → compile → exact_variations → exact_kerning → add_liga_off, regenerates notes/deviations.md, one cold build --strict then --record, same-glyphs.md names base 38b57cb; point reduction already rules its quantize key off masters.py (its P1) — merge correctness — broken merged pipeline
- Ruling: B4 reference/<font> dirs symlinked into the worktree by the controller (locally excluded, never commit); run with the main checkout's .venv and PYTHONPATH=.; pass --ttf/--woff2 explicitly; before.ttf copied from the main checkout's build/place/committed-font/; never symlink build/place; knuth_tfm tests in Tasks 4/9 skip when the TFM is absent — setup — red fast set
- Ruling: B5 Task 2 compares HarfBuzz against generate.reference_at(ANCHORS[font]) widths, not Knuth's TFM — cmr5 codes differ — false question to Jon
- Ruling: B6 Task 2 classifies each mismatch by cause (normalization vs half-unit tie) and the note to Jon presents both and what each option fixes — complete options — Jon decides on half the facts
- Ruling: B7 FeatureVariations box upper bounds one F2Dot14 step below: opsz −14747/16384, wght 6143/16384; test cases (400,100,5.5,0) and (550,100,5,0) form ligatures — spec "on from 5.5" — edge cases
- Ruling: B8 kerns from the MetaPost TFM (spec corrected) — none
- Ruling: B9 Task 6 updates test_rules_reach_gsub to {"rvrn","liga"}; Task 7 updates test_phase1.py:536 to 132 — existing tests — red tests
- Ruling: B10 committed_ttf moves to tools.check.shaper_rounding; tests/test_variable.py imports it back (in Task 2's files) — no duplication — low
- Ruling: B11 import check_pinned inside exact_kerning; variable.py in Task 5's files — circular import — low
- Ruling: B12 Task 8 asserts ["A V: kern -221 != -222 (TFM)"] exactly — loose test — low
- Ruling: B13 Task 7's plan test uses forced=sides(False) so its runs warm Task 12's cache — reuse — wasted runs
- Ruling: B14 hb tests importorskip; hb_setting imports uharfbuzz lazily; uharfbuzz stays in evidence extra; Task 9/10 depend on Task 2, Task 8 on Task 4; Task 10 adds --out DIR and escapes only &<>; Task 11 also asserts added == ["Q"]; Task 7 says cache_key dispatches "quotes" to quote_driver_text; Task 12 build.md notes masters.json size is stale — small gaps — low
- Task 3: implementer DONE_WITH_CONCERNS (bc6837e); concern = trailer model name; Ruling: keep 'Claude Opus 5.5' trailer — project rule from the session's attribution — none
- Ruling: run Task 7 (straight quotes) before Tasks 5–6 — Task 5 waits on Jon's (a)/(b) shaper-rounding answer and Task 7 shares no interface with 5–6 — if 7 turns out to need 5/6 output, it reports NEEDS_CONTEXT
- Ruling: kern/advance mismatches in HarfBuzz checks (Tasks 8/11/12) are classified by cause: normalization (covered by Jon's (a)) vs half-unit tie (NOT covered — any tie at a real anchor goes to Jon as its own case) — reviewer: HB rounds device deltas alone, ties differ from fontTools and (b) wouldn't fix them — cost if wrong: a tie silently filed as an accepted exception
- Ruling: accept moving exact_kerning (unchanged) from kerning.py to variable.py, _pair_subtables -> pair_subtables — keeps the font compiler out of ENGINE_CODE (25->27 files, not 31), so compiler edits (incl. point reduction's) don't cold-rebuild every outline; test pins it — cost if wrong: a slightly bigger variable.py merge with point reduction
- Ruling: while PR Task 5's whole-font run is in progress, BT implementers run only -m "not tex" (P14 coordination; PR run waits for BT tex tests already running)
- Ruling: fix at the source — one first-match lig/kern reader shared by kerning.py/liga.py/shaping.py; every TFM.kerning/ligatures value reader in tools/ switched; tests pin (k,a)=−111 at cmr10 in the reader, tex_setting("ka")=945, and the two-master font's GPOS — it is a bug against the spec's "Knuth's kerns exact", not a design choice; Jon told as FYI — cost if wrong: none (TeX's semantics are unambiguous)
- Ruling: Task 10 minor 1 (screenshot doesn't check the web font loaded; fallback face would pass) folds into Task 12 before the evidence render — evidence must show our font — cheap
- Ruling: P14 ordering — BT Task 12's cold build waits for PR Task 6 to finish its search, run 3 and record; then BT Task 12 gets the machine before PR Task 7 — overlapping two CPU-bound whole-font jobs saves no wall time and contaminates PR's timed records; BT finishes Jon's goal first — PR Task 7 starts ~2-3 h later
- Ruling: specimen.html keeps its relative font URL into build/ (brief); specimen.png is the evidence; build.md says the HTML renders only in a checkout with the build — no 1 MB WOFF2 in evidence — cheap
- Ruling: revises the P14 ordering ruling — the machine was idle at 19:11 (PR Task 6 still coding, no search started), so BT Task 12 phase B takes it now and PR Task 6's search waits for it (PR implementer told) — whoever is ready first runs; same total time, BT goal sooner — PR Task 6 finishes ~1.5–3 h later
- Ruling: fix wave covers I1 evidence (close-up + measured gaps, no kerning change), M1 (commit all-pairs HarfBuzz kern check), M3 (PLAN.md count 6 not 2), M4 (quote TTF path, regenerate), Task 12 minor 2 (seven size + main log) — I1 itself is Jon's decision (accept as Knuth-faithful vs give straight quotes Knuth's f–’ kerns, a spec change); M1 cheap now and guards the PR merge rebuild — cost if wrong: small extra commits.
- Ruling: resume the fixer to tabulate f/ff→quote room at all 21 anchors (straight and Knuth curly) and add the overlapping anchors to the image — this is evidence for Jon's decision, not a second code-fix wave; the earlier "+29 tightest" message to Jon was wrong and is being corrected — cost if wrong: one more small commit.

## Deferred minors

- Task 2: minor (deferred): reproduce command in shaper-rounding.md:1 needs shlex.quote (zsh globs the brackets) and the path exists only in the main checkout
- Task 2: minor (deferred): options text hardcodes "cmbx8 … no whole delta" (shaper_rounding.py:722-735) — emit only when the data support it, and say "cmbx8's own delta"
- Task 2: minor (deferred): _sha256 duplicates tools.space.place.file_sha256 (shaper_rounding.py:749-752)
- Task 2: minor (deferred): _shown's fallback slice hard to read (shaper_rounding.py:746)
- Task 2: minor (deferred): no test of advance_mismatches/_anchor_job/report; main() calls _measure directly
- Task 3: minor (deferred): no absolute kern assertion — add assert k[("A","V")] == -222 to the cmr10 test (tests/test_kerning.py:43-47)
- Task 4: minor (deferred): add_liga_off steps every box maximum; guard with high < axis max for future boxes (liga.py:265-267)
- Task 4: minor (deferred): FeatureParams = None set unconditionally; set only when absent (liga.py:304-305)
- Task 7: minor (deferred): quote_driver_text hardcodes "input cmbase" instead of BASES["knuth"][0]
- Task 7: minor (deferred): reference width asserted for 0o201 only, not 0o200
- Task 7: minor (deferred): cpmroman.mf:25 trailing comment "substitutes for ligatures" now also trails cpmquote (plan-mandated hook text)
- Task 7: minor (deferred): generate.py module docstring line > 79 chars
- Task 5: minor (deferred): exact_kerning's "others" device scan covers GPOS/GDEF only; add GSUB/BASE/MATH/JSTF when present
- Task 5: minor (deferred): without-test asserts != -20; == -19 would pin the mechanism
- Task 5: minor (deferred): font_kerning `if rec.Value1` -> `is not None`
- Task 5: minor (deferred): GDEF left at 1.3 with VarStore None when no kern varies (harmless)
- Task 6: minor (deferred): blank lines E303 in exact_kerning body and test_masters.py
- Task 6: minor (deferred): ENGINE_CODE pin could assert tools/build files are exactly {glyphs,kerning,liga}
- Task 6: minor (deferred): Master docstring should say only masters_at fills kerning/ligatures
- Task 6: minor (deferred): hb_setting uses the font's upem, not UPM (same at 2000)
- Task 8: minor (deferred): rounding.py --sweep T1 column now lists kern/liga lines (its _task10_ttf has no exact_kerning/add_liga_off); report description stale
- Task 8: minor (deferred): knuth_tfm's run dir <tempdir>/cpm-knuth-tfm-<pid> is predictable and never cleaned (shared Linux /tmp); mkdtemp once per PID
- Task 9: minor (deferred): only the worst word's bound reported; _anchor_job/pool wiring untested; imports private names from shaper_rounding; word-count mismatch message wording
- Task 9: minor (deferred): left-boundary program applies the skip>128 redirect TeX doesn't (no CM font has one; refused anyway)
- Task 9: minor (deferred): tests/test_mfrun.py:73-74 compares MP vs MF TFMs via fontTools last-match dicts; could use lig_kern
- Task 10: minor (deferred): _tex_line passes ASCII unguarded (assert OT1 membership, no --)
- Task 10: minor (deferred): no tests for no-Chrome False path, CLI exit 2, full-precision slnt; test_tex_png checks magic only
- Task 11: minor (deferred): fvar axis ranges not compared; evidence note doesn't say what is left out
- Task 11: minor (deferred): no tests pin the no-false-report cases (VarStore reindex, AdvWidthMap on/off, reordered glyphs)
- Task 11: minor (deferred): glyph instructions not compared (font has none)
- Task 12 minor (deferred): shaping.md/same-glyphs.md reproduce commands leave the bracketed TTF name unquoted (zsh globs); same-glyphs needs gitignored before.ttf.
- Task 12 minor (deferred): build.md's warning note gives 'seven' as "e.g." without its 194-198 px size and doesn't cite main's log.
- Task 12 minor (deferred): build.md figures hand-transcribed from gitignored logs; no committed output holds the strict result.
- Task 12 minor (deferred): browser_text.py `html` param shadows module (from html import unescape workaround); no test for the no-@font-face branch.
- Task 12 minor (deferred): tests/test_browser_text.py:8 needs_chrome defined between imports.
- Final: minor (deferred): M2 font_kerning can't see a pair in two lookups (reviewer confirmed none exist).
- Final: minor (deferred): M5 build.md figures hand-transcribed.
- Final: minor (deferred): M6 masters.json size stale (PR Task 9 refreshes).
- Final: minor (deferred): M7 predictable Knuth TFM temp dir.
- Final: minor (deferred): M8 add_liga_off unguarded assumptions.
- Final: minor (deferred): shaper-rounding.md not regenerated (it measures every glyph); its printed command is unquoted until the next regeneration.
