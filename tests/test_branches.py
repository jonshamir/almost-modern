import json

import pytest

from tools.space import branches
from tools.space.axes import ANCHORS, AXES, DEFAULT, SLNT_SL, Location
from tools.space.branches import (
    BRANCHES,
    DEFAULT_SIDE,
    MAX_BOXES,
    RULES,
    Box,
    BranchError,
    fit_boxes,
    forced_for,
    grid,
    knuth_side,
    rule_side,
    switch_rule,
)


def _needs_tex(glyph):
    return [pytest.mark.tex] if glyph == "seven" else []


@pytest.mark.parametrize("font", list(ANCHORS))
@pytest.mark.parametrize(
    "glyph", [pytest.param(g, marks=_needs_tex(g)) for g in ("a", "seven")]
)
def test_rule_puts_each_anchor_on_knuths_side(font, glyph):
    assert rule_side(glyph, ANCHORS[font]) == knuth_side(glyph, ANCHORS[font])


def test_a_flip_points():  # spec: about 486 at 5 pt, 559 at 10 pt, 644 at 10 pt wdth 115
    for opsz, wdth, w in ((5, 100, 486), (10, 100, 559), (10, 115, 644)):
        assert knuth_side("a", Location(w - 15, wdth, opsz, 0)) != knuth_side(
            "a", Location(w + 15, wdth, opsz, 0)
        )


def test_branches_and_default_side():
    assert BRANCHES == {"a": ("cpm_a_foot", ord("a")), "seven": ("cpm_arm_flip", ord("7"))}
    assert DEFAULT_SIDE["a"] == knuth_side("a", DEFAULT) == 0


@pytest.mark.tex
def test_default_side_of_seven_is_knuths():
    assert DEFAULT_SIDE["seven"] == knuth_side("seven", DEFAULT)


@pytest.mark.tex
def test_slant_changes_neither_side():
    for font in ("cmbx5", "cmbx8", "cmr10"):
        upright = ANCHORS[font]
        slanted = Location(upright.wght, upright.wdth, upright.opsz, SLNT_SL)
        for glyph in BRANCHES:
            assert knuth_side(glyph, slanted) == knuth_side(glyph, upright), (font, glyph)


def test_seven_side_raises_when_neither_or_both_match(monkeypatch):
    sigs = {None: "x", 0: "y", 1: "z"}
    monkeypatch.setattr(branches, "_seven_signatures", lambda loc: (sigs[None], sigs[0], sigs[1]))
    with pytest.raises(BranchError, match="neither"):
        knuth_side("seven", DEFAULT)
    sigs.update({0: "x", 1: "x"})
    with pytest.raises(BranchError, match="both"):
        knuth_side("seven", DEFAULT)
    sigs.update({1: "z"})
    assert knuth_side("seven", DEFAULT) == 0


def test_box_contains_inclusive():
    box = Box(Location(500, 100, 5, SLNT_SL), Location(700, 115, 7.5, 0))
    assert box.contains(Location(500, 115, 7.5, 0))
    assert not box.contains(Location(499, 115, 7, 0))
    assert not box.contains(Location(600, 115, 8, 0))


def test_rules_file_is_read_and_reproduces_the_anchors():
    data = json.loads(RULES.read_text())
    for glyph, (hook, _) in BRANCHES.items():
        assert data[glyph]["hook"] == hook
        assert data[glyph]["default"] == DEFAULT_SIDE[glyph]
        boxes = switch_rule(glyph)
        assert len(boxes) == len(data[glyph]["boxes"]) >= 1
        for box in boxes:  # inside the axes
            for axis, (lo, hi) in AXES.items():
                assert lo <= getattr(box.lo, axis) <= getattr(box.hi, axis) <= hi


def test_forced_for_names_both_hooks():
    assert forced_for(DEFAULT) == {"cpm_a_foot": DEFAULT_SIDE["a"], "cpm_arm_flip": DEFAULT_SIDE["seven"]}
    assert forced_for(ANCHORS["cmb10"])["cpm_a_foot"] == 1


def test_grid():
    locs = grid()
    assert len(locs) == 21 * 11 * 17
    assert {loc.slnt for loc in locs} == {0}
    assert {loc.wght for loc in locs} == set(range(300, 801, 25))
    # 90-125 as before the widening (Jon, 2026-12-29), then 5 apart to the new ends
    assert {loc.wdth for loc in locs} == {80, 85, 90, 97.5, 100, 107.5, 115, 122.5, 125, 130, 135}
    assert (min(loc.wdth for loc in locs), max(loc.wdth for loc in locs)) == AXES["wdth"]
    opsz = sorted({loc.opsz for loc in locs})
    assert opsz[:3] == [5, 5.5, 6] and opsz[-3:] == [17.28, 20.64, 24]
    for loc in ANCHORS.values():
        if loc.slnt == 0:
            assert loc in locs
    assert len(grid(SLNT_SL)) == len(locs)


def _rule(boxes, loc):
    return int(any(box.contains(loc) for box in boxes))


def _wrong(boxes, sides):
    return sum(s is not None and _rule(boxes, loc) != s for loc, s in sides.items())


def test_fit_one_box_is_the_best_single_box():
    # far side: wght >= 600 and opsz <= 6, on a small grid
    locs = [Location(w, d, s, 0) for w in (400, 500, 600, 700) for d in (100, 115) for s in (5, 6, 7)]
    sides = {loc: int(loc.wght >= 600 and loc.opsz <= 6) for loc in locs}
    sides[Location(700, 100, 7, 0)] = 1  # one stray far cell
    anchors = {loc: sides[loc] for loc in (Location(700, 115, 5, 0), Location(700, 115, 7, 0), Location(400, 100, 5, 0))}
    (box,) = fit_boxes(sides, anchors, default=0, max_boxes=1)
    # an edge past the last grid value goes to the axis' end
    assert box.lo.wght == 550 and box.hi.wght == AXES["wght"][1]
    assert box.lo.opsz == AXES["opsz"][0] and box.hi.opsz == 6.5
    assert (box.lo.wdth, box.hi.wdth) == AXES["wdth"]
    assert (box.lo.slnt, box.hi.slnt) == AXES["slnt"]


def test_fit_follows_a_staircase_and_takes_no_box_it_does_not_need():
    locs = [Location(w, 100, s, 0) for w in (400, 500, 600, 700) for s in (5, 6, 7, 8)]
    # far where wght is high enough for the size: three steps
    least = {5: 500, 6: 600, 7: 700, 8: 800}
    sides = {loc: int(loc.wght >= least[loc.opsz]) for loc in locs}
    anchors = {Location(700, 100, 5, 0): 1, Location(400, 100, 8, 0): 0}
    boxes = fit_boxes(sides, anchors, default=0)
    assert len(boxes) == 3 and _wrong(boxes, sides) == 0
    assert _wrong(fit_boxes(sides, anchors, default=0, max_boxes=1), sides) > 0
    two = {loc: int(loc.wght >= least[loc.opsz] and loc.opsz < 7) for loc in locs}
    assert len(fit_boxes(two, {Location(700, 100, 5, 0): 1}, default=0)) == 2


def test_fit_skips_unknown_cells():
    locs = [Location(w, 100, s, 0) for w in (400, 700) for s in (5, 6)]
    sides = {loc: int(loc.wght == 700) for loc in locs}
    sides[Location(400, 100, 6, 0)] = None  # failed to generate
    (box,) = fit_boxes(sides, {Location(700, 100, 5, 0): 1, Location(400, 100, 5, 0): 0}, default=0)
    assert box.lo.wght == 550


def test_fit_keeps_the_anchors_over_the_grid():
    locs = [Location(w, 100, s, 0) for w in (400, 500, 600, 700) for s in (5, 6, 7)]
    sides = {loc: int(loc.wght >= 600) for loc in locs}
    anchors = {Location(400, 100, 5, 0): 1, Location(700, 100, 7, 0): 0}  # against the grid
    boxes = fit_boxes(sides, anchors, default=0)
    for loc, side in anchors.items():
        assert _rule(boxes, loc) == side


def test_fit_raises_when_the_anchors_need_more_boxes():
    locs = [Location(w, 100, s, 0) for w in (400, 500, 600, 700) for s in (5, 6, 7, 8)]
    # a checkerboard: every far anchor needs a box of its own
    sides = {loc: int((loc.wght / 100 + loc.opsz) % 2) for loc in locs}
    with pytest.raises(BranchError):
        fit_boxes(sides, dict(sides), default=0)


def test_rules_have_at_most_max_boxes():
    for glyph in BRANCHES:
        assert 1 <= len(switch_rule(glyph)) <= MAX_BOXES
