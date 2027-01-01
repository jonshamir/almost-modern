"""The register of departures from Knuth's shapes (tools/space/deviations.py)."""

import numpy as np
import pytest

from tools.check.make_reference import ROOT
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.mfrun.spy import Char, Item
from tools.space import deviations as dv
from tools.space.axes import ANCHORS, apex_zero_wght
from tools.space.generate import DEVIATIONS


def test_register_entries():
    ids = [d.id for d in dv.REGISTER]
    assert ids == ["pixel-constants-zero", "hairline-floor", "overshoot-floor", "apex-floor",
                   "bulb-cut", "bulb-nick"]  # fmt: skip
    assert set(dv.MEASURED) == DEVIATIONS  # every omittable deviation is measured
    for d in dv.REGISTER:
        assert d.title and d.change and d.reason and d.decided and d.code
        for path in d.evidence:
            assert (ROOT / path).exists(), path
    floor = next(d for d in dv.REGISTER if d.id == "hairline-floor")
    assert "hair#" in floor.change and "cap_hair#" in floor.change
    o_floor = next(d for d in dv.REGISTER if d.id == "overshoot-floor")
    assert "o#" in o_floor.change and "Jon" in o_floor.decided
    assert "provisional" not in (o_floor.title + o_floor.decided).lower()
    assert "pending" not in o_floor.decided
    apex = next(d for d in dv.REGISTER if d.id == "apex-floor")
    assert "max(value, 0 units)" in apex.change and "Jon, 2026-12-28" in apex.decided
    assert "-4.7 units" in apex.reason and "-16.2 units" in apex.reason
    assert (f"from about wght {apex_zero_wght(24):.0f} at opsz 24 and "
            f"{apex_zero_wght(20):.0f} at opsz 20; never at opsz 17.28 or below") in apex.reason
    assert f"{dv.DECISIONS}/review-apex-weights.png" in apex.evidence
    assert "notes/evidence/phase2/deviations/apex-floor-probe.md" in apex.evidence
    assert "cmbase.mf:71, 83" in o_floor.reason
    assert "max(value, 1 unit)" in o_floor.change
    assert "-4.7 units" in o_floor.reason  # as the watch list rounds it
    assert "notes/evidence/phase2/deviations/overshoot-floor-probe.md" in o_floor.evidence
    assert set(dv.FLOORED_BY.values()) <= dv.PARAM_DEVIATIONS
    assert "not" in dv.NOT_DEVIATIONS


def test_locations():
    locs = dv.locations()
    assert len(locs) == 21 + 8 + 1 + 1
    assert [n for n, _ in locs[:21]] == list(ANCHORS)
    assert len({loc for _, loc in locs}) == len(locs)
    # the 8 are the box's slnt 0 corners
    corners = {(loc.wght, loc.wdth, loc.opsz) for _, loc in locs[21:29]}
    assert corners == {(w, d, o) for w in dv.AXES["wght"] for d in dv.AXES["wdth"] for o in dv.AXES["opsz"]}


def test_omit_for_applies_one_alone():
    assert dv.omit_for(dv.ALL) == frozenset()
    assert dv.omit_for("bulb-nick") == DEVIATIONS - {"bulb-nick"}


def _item(knots, op="fill"):
    return Item("fill", 1, True, [((x, y), (x, y), (x, y)) for x, y in knots], op=op)


def _char(items):
    return Char(1, 0.5, 0.7, 0, 0, 100.0, pt=10.0, design_size=10.0, items=items)


def test_changed_window_ignores_order_and_finds_the_new_item():
    a = _char([_item([(0, 0), (10, 0), (10, 10)]), _item([(20, 20), (30, 20), (30, 30)])])
    b = _char([_item([(40, 40), (50, 40), (50, 50)]), *a.items])
    assert dv.changed_window(a, _char(list(reversed(a.items)))) is None
    k = 2000 / 100  # units per pixel: 10 pt at 10 px/pt is 100 px per em
    assert dv.changed_window(a, b) == (40 * k, 40 * k, 50 * k, 50 * k)


def _square(x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    segs = [np.array([p, p, q, q], float) for p, q in zip(pts, pts[1:] + pts[:1])]
    el = Element("seg", 0, np.array(segs))
    return Outline(0, "", 0.0, [Piece(0, "fill", [Contour([el])])])


def test_compare_counts_ink_in_units():
    a, b = _square(0, 0, 100, 100), _square(0, 0, 100, 120)
    added, removed, dist, *_ = dv.compare(a, b, (0, 0, 100, 120))
    assert added == pytest.approx(2000, rel=0.01)
    assert removed == 0
    assert dist == pytest.approx(20, abs=0.5)


def test_markdown_lists_effects(tmp_path):
    e = dv.Effect("bulb-nick", "cmb10", ord("y"), "The letter y", 33.0, 0.0, 3.5, (3,), (3, 3))
    m = dv.Measurement([e], {}, {"knuth": {121: {(3,)}}, dv.ALL: {121: {(3, 3)}}}, {121: "The letter y"})
    text = dv.markdown(m, {})
    assert "## `bulb-nick`" in text and "| cmb10 | 1 | 33.0 | 0.0 | 3.5 | `y` |" in text
    assert "anchors changed: cmb10" in text
    for d in dv.REGISTER:
        assert f"`{d.id}`" in text


def test_overshoot_figure_shows_fi_d_u_at_the_heavy_large_corner():
    where, glyphs = dv.FOCUS["overshoot-floor"]
    assert where in dict(dv.locations())
    assert dict(dv.locations())[where] == dv.Location(800, 135, 24, 0)  # wdth max
    assert glyphs == (0o14, ord("d"), ord("u"))  # fi, d, u


def test_watch_list():
    w = {x.param: x for x in dv.watch_list()}
    assert set(w) == {"o#", "apex_corr#", "width_adj#", "stem_corr#"}  # apex_o#: Jon floored it
    assert w["o#"].floored_by == "overshoot-floor"
    assert all(x.floored_by is None for k, x in w.items() if k != "o#")
    for x in w.values():
        assert x.effect and x.flips and np.sign(x.extreme[1]) not in x.anchor_signs
    assert w["o#"].extreme[0] == dv.Location(800, 80, 24, 0)  # o# is the same at every wdth: the first corner
    assert len(dv.WATCH_CORNERS) == 16


def test_markdown_has_the_watch_list():
    m = dv.Measurement([], {}, {}, {})
    text = dv.markdown(m, {})
    assert "## Watch list (not deviations)" in text
    assert "| `apex_o#` |" not in text and "| `apex_corr#` |" in text


def test_a_reverted_apex_floor_is_watched_again(monkeypatch):
    monkeypatch.setattr(dv, "PARAM_DEVIATIONS", dv.PARAM_DEVIATIONS - {"apex-floor"})
    assert "apex_o#" in {x.param for x in dv.watch_list()}


def test_apex_probe_note():
    res = {(None, 0o1): {"compatible": True, "tight": [0.5]},
           (0.0, 0o1): {"error": "The letter Delta: item 2 cuts differently: [...]"}}  # fmt: skip
    text = dv.apex_probe_markdown(res, (0o1,))
    assert "| Delta | compatible, tight ≤ 0.50 u | PlanError: The letter Delta: item 2 cuts differently |" in text
    # the masters straddle the clamp
    assert 0 < dv.apex_clamped_masters() < len(dv.PROBE_MASTERS)


def test_new_erase_window_finds_only_the_added_erase():
    upper = _item([(0, 90), (10, 90), (10, 100)], op="erase")
    lower = _item([(20, 0), (30, 0), (30, 1)], op="erase")
    a = _char([_item([(0, 0), (40, 0), (40, 100)]), upper])
    b = _char([*a.items, lower])
    k = 2000 / 100
    assert dv.new_erase_window(a, a) is None
    assert dv.new_erase_window(a, b) == (20 * k, 0, 30 * k, 1 * k)
    moved = _char([_item([(0, 0), (40, 0), (40, 100)]),
                   _item([(0, 92), (10, 92), (10, 102)], op="erase"), lower])  # fmt: skip
    assert dv.new_erase_window(a, moved) == (20 * k, 0, 30 * k, 1 * k)


def test_probe_note():
    res = {(0.0, 0o14): {"error": "The ligature fi: item 9 cuts differently: [...]"},
           (1.0, 0o14): {"compatible": True, "tight": [0.5, 0.25]}}  # fmt: skip
    text = dv.probe_markdown(res, (0.0, 1.0), (0o14,))
    assert "| 0 | PlanError: The ligature fi: item 9 cuts differently |" in text
    assert "| 1 | compatible, tight ≤ 0.50 u |" in text
    # the note names the box its corners come from (the committed ones were
    # measured on wdth 90 to 125, before the widening, and say so)
    box = "the 16 corners of the box wght 300 to 800, wdth 80 to 135, opsz 5 to 24, slnt −12 to 0"
    assert box in text and box in dv.apex_probe_markdown(
        {(None, 0o1): {"compatible": True, "tight": [0.5]}, (0.0, 0o1): {"compatible": True, "tight": [0.5]}}, (0o1,))
    for name in ("overshoot-floor-probe.md", "apex-floor-probe.md"):
        assert "wdth 90 to 125" in (dv.FIGURES / name).read_text()
    assert len(dv.PROBE_MASTERS) == 20 and dv.PROBE_MASTERS[0] == (400, 100, 10, 0)


def test_space_is_an_addition_in_the_note():
    """The space is no change to a shape of Knuth's, so it is listed under
    Additions, in the generator's page and in the committed one."""
    (space,) = [a for a in dv.ADDITIONS if a.id == "space"]
    assert "500" in space.change and "Jon, 2026-12-28" in space.decided
    assert "667" in space.reason and "space" not in [d.id for d in dv.REGISTER]
    lines = "\n".join(dv.additions_section())
    assert "## Additions" in lines and "`space`" in lines
    assert lines in dv.NOTE.read_text()


def test_build_deviations_in_the_note():
    (refit,) = [d for d in dv.BUILD_DEVIATIONS if d.id == "refit-cubics"]
    assert "0.25" in refit.change and "Jon, 2026-12-30" in refit.decided
    assert refit.steps == ("baseline", "refit") and "tools/build/refit.py" in "; ".join(refit.code)
    lines = "\n".join(dv.build_section())
    assert "## Build-stage departures" in lines and "**Measured effect.**" in lines
    assert "not measured yet" not in lines
    assert lines in dv.NOTE.read_text()
    (cu2qu,) = [d for d in dv.BUILD_DEVIATIONS if d.id == "cu2qu-per-glyph"]
    assert "1, 0.5 or 0.25" in cu2qu.change and cu2qu.steps == ("refit", "tolerance")
    assert "sources/designspace/cu2qu.json" in cu2qu.code and "tools/space/tolerance.py" in cu2qu.code
    assert "`refit`: the largest" in lines or "`refit`: no glyph" in lines  # lower case after the colon


def test_build_section_says_not_measured_yet(tmp_path):
    (tmp_path / "baseline.json").write_text("{}")
    lines = "\n".join(dv.build_section(steps_dir=tmp_path))
    assert "From `baseline` to `refit`: not measured yet (no `refit` record)." in lines
    assert "From `refit` to `tolerance`: not measured yet (no `refit`, `tolerance` record)." in lines


def test_straight_quotes_are_an_addition():
    (q,) = [a for a in dv.ADDITIONS if a.id == "straight-quotes"]
    assert "romsub.mf:18" in q.change and "sym.mf:406" in q.change and "spread+2" in q.change
    assert "straight-quotes" not in [d.id for d in dv.REGISTER]
