"""The cu2qu tolerance per glyph (tools/space/tolerance.py)."""

import json

import pytest

from tests.shapes import squares_font
from tools.build.convert import GlyphResult
from tools.build.variable import (
    CUBIC_ERROR_UNITS,
    NO_PAINT,
    TOLERANCE_CHOICES,
    committed_tolerances,
    compile_designspace,
)
from tools.check.compare import GlyphCheck
from tools.space import tolerance as tl
from tools.space.axes import ANCHORS, DEFAULT, Location
from tools.space.branches import DEFAULT_SIDE, rule_side
from tools.space.measure import PointResult
from tools.space.place import test_points
from tools.space.tolerance import (
    CANDIDATES,
    FLOOR,
    Choice,
    choose,
    committed_caps,
    judge,
    search_markdown,
    tighten,
    write_tolerances,
)


def test_choose_takes_the_loosest_passing():
    assert choose("g", lambda e: [] if e <= 0.5 else ["g: tight 2.10 units > 2"]).tolerance == 0.5
    assert choose("g", lambda e: ["g: x"]).tolerance == 0.25
    c = choose("g", lambda e: [], cap=0.5)
    assert c.tolerance == 0.5 and 1.0 not in c.tried


def test_choose_keeps_the_floor_unjudged_and_the_cap_with_its_reason():
    asked = []
    c = choose("g", lambda e: asked.append(e) or ["g: x"], cap=0.5, reason="wght=550: g: x")
    assert asked == [0.5] and c.tolerance == FLOOR and FLOOR not in c.tried
    assert c.cap == (0.5, "wght=550: g: x")
    assert choose("g", lambda e: []).cap is None
    with pytest.raises(ValueError, match="0.3"):
        choose("g", lambda e: [], cap=0.3)


def test_candidates_and_floor_are_the_builds():
    assert (*CANDIDATES, FLOOR) == TOLERANCE_CHOICES
    assert FLOOR == CUBIC_ERROR_UNITS == 0.25


def test_judge_flags_left_defects():
    r = GlyphResult(masters=[[], []], left=[0, 3], merged_knots=0, seconds=0.0)
    assert judge(r, [], {}, {}) == ["defects left: 3 px at master 1"]


def _square(k):
    return [[(0, 0, "line", False), (0, 10 * k, "line", False), (10 * k, 10 * k, "line", False),
             (10 * k, 0, "line", False)]]  # fmt: skip


def test_judge_checks_each_anchor_master_on_its_own_outline(monkeypatch):
    seen = []

    def fake_check(ch, out, ref):
        seen.append((ch, ref, out.polygons()[0][:, 0].max()))
        bad = ch == "char at 1"
        return GlyphCheck("g", 2.5 if bad else 0.5, 1.0, 1.0, True, True, [], [], not bad)

    monkeypatch.setattr(tl, "anchor_check", fake_check)
    r = GlyphResult(masters=[_square(1), _square(2)], left=[0, 0], merged_knots=0, seconds=0.0)
    checks = {0: ("char at 0", None), 1: ("char at 1", None)}
    on = [[True] * 4]
    assert judge(r, on, checks, {0: "ref 0", 1: "ref 1"}) == ["g: tight 2.50 units > 2"]
    assert seen == [("char at 0", "ref 0", 10.0), ("char at 1", "ref 1", 20.0)]


def test_tighten_caps_the_drawn_glyph():
    inside_alt = next(p for p, _ in test_points() if rule_side("a", p) != DEFAULT_SIDE["a"])  # place.test_points
    results = [PointResult(Location(550, 80, 5, 0), None, 99.0, "g", ["g: 99.00 units from direct generation > 80"]),
               PointResult(inside_alt, None, 90.0, "a", ["a: 90.00 units from direct generation > 80"]),
               PointResult(Location(600, 90, 6, 0), None, 85.0, "n", ["n: 85.00 units from direct generation > 80"])]
    caps, stuck = tighten({"g": 1.0, "a.alt": 0.5, "n": 0.25}, results)
    assert caps["g"][0] == 0.5 and caps["a.alt"][0] == 0.25 and stuck == ["n"]
    assert "550" in caps["g"][1]


def test_tighten_ignores_passing_points_and_glyphs_outside_the_table():
    ok = PointResult(DEFAULT, "cmr10", 1.0, "o", [])
    off = PointResult(ANCHORS["cmb10"], "cmb10", 2.5, "o", ["o: tight 2.50 units > 2"])
    caps, stuck = tighten({"o": 1.0}, [ok, off, off])
    assert caps == {"o": (0.5, "wght=700 wdth=100 opsz=10 slnt=0 (cmb10): o: tight 2.50 units > 2")}
    assert stuck == []
    caps, stuck = tighten({}, [off])  # not in the table: at the floor already
    assert caps == {} and stuck == ["o"]


def test_write_and_read_round_trip(tmp_path):
    write_tolerances({"o": Choice(1.0, {1.0: []}, 1.0), "g": Choice(0.25, {1.0: ["x"], 0.5: ["y"]}, 2.0)}, tmp_path / "t.json")
    assert committed_tolerances(tmp_path / "t.json") == {"g": 0.25, "o": 1.0}
    assert (tmp_path / "t.json").read_text() == json.dumps(json.loads((tmp_path / "t.json").read_text()), indent=2, sort_keys=True) + "\n"


def test_caps_round_trip(tmp_path):
    path = tmp_path / "t.json"
    write_tolerances({"g": Choice(0.5, {0.5: []}, 1.0, (0.5, "wght=550: g: 99")), "o": Choice(1.0, {1.0: []}, 1.0)}, path)
    data = json.loads(path.read_text())
    assert data["caps"] == {"g": {"reason": "wght=550: g: 99", "tolerance": 0.5}}
    assert data["floor"] == 0.25 and data["candidates"] == [1.0, 0.5] and data["refit_units"] == 0.25
    assert committed_caps(path) == {"g": (0.5, "wght=550: g: 99")}
    assert committed_caps(tmp_path / "missing.json") == {}


def test_search_markdown_has_the_histogram_and_each_glyph():
    text = search_markdown({
        "o": Choice(1.0, {1.0: []}, 61.0),
        "g": Choice(0.25, {1.0: ["g: tight 2.40 units > 2", "g: topology"], 0.5: ["defects left: 3 px at master 1"]}, 300.0),
        "s": Choice(0.5, {0.5: []}, 10.0, (0.5, "wght=550: s: 81.00 units")),
    })  # fmt: skip
    assert text.startswith("# ") and "Generated by `python -m tools.space.tolerance" in text
    assert "| 1 | 1 |" in text and "| 0.5 | 1 |" in text and "| 0.25 | 1 |" in text
    assert "g: tight 2.40 units > 2" in text and "g: topology" not in text  # the first failure only
    assert "wght=550: s: 81.00 units" in text


def test_the_search_warms_the_builds_cache(tmp_path):
    """try_tolerance's results are the build's: compile_designspace at the
    same tolerances reads every glyph from the cache the search filled."""
    _, ds = squares_font(tmp_path, [DEFAULT, ANCHORS["cmb10"]], [(101, 99), (147, 133)], glyphs=3)
    src = tl.read_src(ds, masters=[DEFAULT, ANCHORS["cmb10"]])
    cache = tmp_path / "q"
    for name in src.names:
        result, failures = tl.try_tolerance(name, src.cubic[name], src.model, src.upm, None, 1.0, {}, cache)
        assert failures == [] and len(result.masters) == 2
    rep = compile_designspace(ds, tmp_path / "t.ttf", tmp_path / "t.woff2", workers=1, chars=NO_PAINT,
                              tolerances={n: 1.0 for n in src.names}, quantize_cache=cache)  # fmt: skip
    assert (rep.quantize.computed, rep.quantize.cached) == (0, 3)


def test_anchor_checks_follow_the_rule(monkeypatch):
    """`a` is checked at the anchors where the font draws it, `a.alt` at the
    others; masters off the anchors are never checked."""
    monkeypatch.setattr(tl, "_anchor_chars", lambda loc: ({"a": f"a at {loc}", "o": f"o at {loc}"}, {}))
    locs = [*ANCHORS.values(), Location(550, 80, 5, 0)]
    plain = tl.anchor_checks("a", locs)
    alt = tl.anchor_checks("a.alt", locs)
    assert sorted(plain) + sorted(alt) != [] and not set(plain) & set(alt)
    assert set(plain) | set(alt) == set(range(len(ANCHORS)))
    assert all(rule_side("a", locs[i]) == DEFAULT_SIDE["a"] for i in plain)
    assert alt and all(rule_side("a", locs[i]) != DEFAULT_SIDE["a"] for i in alt)
    assert alt[min(alt)] == (f"a at {locs[min(alt)]}", None)
    assert sorted(tl.anchor_checks("o", locs)) == list(range(len(ANCHORS)))


def test_read_src_takes_the_masters_exact_locations(tmp_path):
    """The designspace rounds cmsl's slant (-9.462322); the source's
    location is the master's own, as generate's cache and ANCHORS key it."""
    _, ds = squares_font(tmp_path, [DEFAULT, ANCHORS["cmsl10"]], [(101, 99), (147, 133)], glyphs=1)
    src = tl.read_src(ds, masters=[ANCHORS["cmb10"], ANCHORS["cmsl10"], DEFAULT])
    assert src.locs == [DEFAULT, ANCHORS["cmsl10"]] and src.names == ["g0"]
    with pytest.raises(ValueError, match="no master"):
        tl.read_src(ds, masters=[DEFAULT])
