"""Master placement (tools/space/place.py): the loop on a synthetic model.

The fakes stand in for direct generation, planning, the build and the
measurement, so the loop's logic runs without TeX: a point's error is its
distance in wght from the nearest master, divided by 5 (so a master covers
100 wght each way within the 20 units), an anchor must be exact, and the
font weighs 1000 bytes per master per glyph.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.build.variable import BuildReport
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space.measure import PointResult
from tools.space.place import (
    Placement,
    PlacementError,
    corners,
    edge_midpoints,
    place,
    plan_drift,
    read_masters,
    write_masters,
)
from tools.space.place import test_points as make_points

GLYPHS = 3


@dataclass
class FakeMaster:
    loc: Location


@dataclass
class FakePlan:
    k: dict = field(default_factory=dict)
    lines: set = field(default_factory=set)


def fake_generate(locs):
    return [FakeMaster(loc) for loc in locs]


def fake_plan(masters, workers=None):
    """One glyph whose k records how many masters there are above wght 500:
    the plan drifts when one is added or removed."""
    heavy = sum(m.loc.wght > 500 for m in masters)
    return {"x": FakePlan(k={(1.0, 0): heavy}), "y": FakePlan()}


def fake_build(masters, out_dir, plans=None, **kwargs):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ttf = out_dir / "fake.ttf"
    ttf.write_text(json.dumps([m.loc.wght for m in masters]))
    size = 1000 * len(masters) * GLYPHS
    return BuildReport(ttf, out_dir / "fake.woff2", GLYPHS, 0, 0, size, len(masters))


def fake_measure(ttf, loc, anchor=None, workers=None):
    wghts = json.loads(Path(ttf).read_text())
    d = min(abs(loc.wght - w) for w in wghts) / 5
    if anchor is not None:
        failures = [f"x: {d:g} units at an anchor"] if d > 0 else []
    else:
        failures = [f"x: {d:g} units > 20"] if d > 20 else []
    return PointResult(loc, anchor, d, "x", failures)


def run(tmp_path, budget, **kw):
    return place(
        measure=fake_measure,
        build=fake_build,
        budget_per_glyph=budget,
        generate=fake_generate,
        plan=fake_plan,
        workers=1,
        out_dir=tmp_path,
        **kw,
    )


def test_test_points_are_deterministic():
    assert make_points() == make_points()
    assert len(make_points()) == 21 + 16 + 32 + 64


def test_test_points_layout():
    pts = make_points()
    assert [a for _, a in pts[:21]] == list(ANCHORS)
    assert [loc for loc, _ in pts[:21]] == list(ANCHORS.values())
    assert all(a is None for _, a in pts[21:])
    assert [loc for loc, _ in pts[21:37]] == corners()
    assert [loc for loc, _ in pts[37:69]] == edge_midpoints()
    assert len(set(corners())) == 16 and len(set(edge_midpoints())) == 32
    for loc, _ in pts:
        for tag, (lo, hi) in AXES.items():
            assert lo <= getattr(loc, tag) <= hi
    # each edge midpoint is in the middle of one axis and at an end of the others
    for loc in edge_midpoints():
        mids = [t for t, (lo, hi) in AXES.items() if getattr(loc, t) == (lo + hi) / 2]
        assert len(mids) == 1
    assert make_points(seed=7) != make_points()
    assert len(make_points(n=8)) == 21 + 16 + 32 + 8


def test_place_adds_worst_until_all_pass_then_prunes(tmp_path):
    pl = run(tmp_path, 10_000)
    assert all(not r.failures for r in pl.results)
    # 400 (the default), 700 (the bold anchors, exact) and one master at the
    # worst interior point, wght 550 (an edge midpoint): every wght in
    # 300-800 is then within 100 of a master; the 16 corners were pruned.
    expected_minimal_count = 3
    assert len(pl.masters) == expected_minimal_count
    assert pl.masters[0][0] == DEFAULT
    wghts = sorted(loc.wght for loc, _ in pl.masters)
    assert wghts == [400, 550, 700]
    reasons = dict((loc.wght, why) for loc, why in pl.masters)
    assert reasons[400].startswith("default")
    assert reasons[700].startswith("anchor")
    assert reasons[550].startswith("worst point")
    assert not pl.over_budget
    assert pl.report.masters == 3
    assert len(pl.results) == len(make_points())


def test_place_stops_over_budget_with_anchors_winning(tmp_path):
    pl = run(tmp_path, 1500)
    assert pl.over_budget and all(not r.failures for r in pl.results if r.anchor)
    # pruned to the two it cannot lose; the interior points near 550 still fail
    assert sorted(loc.wght for loc, _ in pl.masters) == [400, 700]
    assert any(r.failures for r in pl.results if not r.anchor)


def test_place_logs_plan_drift(tmp_path):
    pl = run(tmp_path, 10_000)
    text = "\n".join(pl.log)
    assert "x: k" in text  # a master above 500 was added or removed
    assert "y:" not in text  # y's plan never changes


def test_plan_drift_names_each_changed_field():
    old = {"x": FakePlan(k={(1.0, 0): 2, (2.0, 0): 1}), "y": FakePlan(lines={(0, 0, 1)})}
    new = {"x": FakePlan(k={(1.0, 0): 3, (2.0, 0): 1}), "y": FakePlan(lines={(0, 0, 1)})}
    lines = plan_drift(old, new)
    assert len(lines) == 1
    assert lines[0].startswith("x: k") and "2 -> 3" in lines[0]
    assert plan_drift(old, old) == []
    gone = plan_drift(old, {"x": old["x"]})
    assert gone == ["y: not planned"]


def test_a_point_failing_at_a_master_stops(tmp_path):
    """A failure that more masters can't fix stops the search."""

    def stuck(ttf, loc, anchor=None, workers=None):
        r = fake_measure(ttf, loc, anchor)
        if anchor == "cmr10":
            r.failures.append("Sigma: tight 14.92 units > 2")
        return r

    with pytest.raises(PlacementError, match="cmr10"):
        place(measure=stuck, build=fake_build, budget_per_glyph=10_000,
              generate=fake_generate, plan=fake_plan, workers=1, out_dir=tmp_path)


def test_masters_json_round_trip(tmp_path):
    pl = run(tmp_path / "build", 10_000)
    path = tmp_path / "masters.json"
    write_masters(pl, path)
    first = path.read_text()
    assert read_masters(path) == pl.masters
    write_masters(pl, path)
    assert path.read_text() == first  # the same bytes
    data = json.loads(first)
    assert data["masters"][0]["location"] == {"wght": 400, "wdth": 100, "opsz": 10, "slnt": 0}


def test_from_committed_measures_without_searching(tmp_path):
    pl = run(tmp_path / "build", 10_000)
    again = place(
        measure=fake_measure, build=fake_build, budget_per_glyph=10_000,
        generate=fake_generate, plan=fake_plan, workers=1, out_dir=tmp_path / "again",
        start=pl.masters, search=False,
    )
    assert isinstance(again, Placement)
    assert again.masters == pl.masters
    assert [r.worst for r in again.results] == [r.worst for r in pl.results]


def test_spread_keeps_both_ends():
    from tools.space.place import spread

    pts = make_points()
    eight = spread(pts, 8)
    assert len(eight) == 8 and eight[0] == pts[0] and eight[-1] == pts[-1]
    assert spread(pts, 500) == pts


def test_cached_font_plan_plans_each_glyph_once(tmp_path, monkeypatch):
    """Plans are kept by the glyph's Chars: a master set planned before is
    read back; a new master replans every glyph (each glyph's Chars changed)."""
    import tools.space.place as P
    from tools.space.masters import Master
    from tools.mfrun.spy import Char

    names = {ord("b"): "The letter b", ord("c"): "The letter c"}

    def master(loc, w):
        chars = {c: Char(c, w, 1.0, 0.0, 0.0, w * 10, name=n) for c, n in names.items()}
        return Master(loc, chars, dict(chars))

    planned = []

    def fake_plan_chars(by_name, workers=None):
        planned.append(sorted(by_name))
        return {n: FakePlan(k={(0.0, 0): len(chars)}) for n, chars in by_name.items()}

    monkeypatch.setattr(P, "plan_chars", fake_plan_chars)
    two = [master(DEFAULT, 1.0), master(ANCHORS["cmb10"], 2.0)]
    first = P.cached_font_plan(two, cache=tmp_path)
    again = P.cached_font_plan(two, cache=tmp_path)
    assert first == again and planned == [["b", "c"], []]
    three = [*two, master(ANCHORS["cmr5"], 3.0)]
    assert P.cached_font_plan(three, cache=tmp_path)["b"].k == {(0.0, 0): 3}
    assert planned[-1] == ["b", "c"]


def test_screened_and_exact_pruning_agree(tmp_path):
    """Pruning with the current plans and one replan (the default) and with
    a fresh plan per trial keep the same masters here; the screened pass
    makes far fewer plans."""
    calls = {"screen": 0, "exact": 0}

    def counting(key):
        def plan(masters, workers=None):
            calls[key] += 1
            return fake_plan(masters)
        return plan

    a = place(measure=fake_measure, build=fake_build, budget_per_glyph=10_000, generate=fake_generate,
              plan=counting("screen"), workers=1, out_dir=tmp_path / "a")
    b = place(measure=fake_measure, build=fake_build, budget_per_glyph=10_000, generate=fake_generate,
              plan=counting("exact"), workers=1, out_dir=tmp_path / "b", screen=False)
    assert a.masters == b.masters
    assert [r.worst for r in a.results] == [r.worst for r in b.results]
    assert calls["screen"] < calls["exact"]


def test_placement_pickles_under_its_module(tmp_path):
    from tools.space.place import load_placement, save_placement

    pl = run(tmp_path / "build", 10_000)
    path = tmp_path / "placement.pkl"
    save_placement(pl, path)
    assert b"tools.space.place" in path.read_bytes() and b"__main__" not in path.read_bytes()
    back = load_placement(path)
    assert back.masters == pl.masters and [r.worst for r in back.results] == [r.worst for r in pl.results]


def test_committed_placement_reads_the_saved_run(tmp_path, monkeypatch):
    import tools.space.place as P

    pl = run(tmp_path / "build", 10_000)
    monkeypatch.setattr(P, "MASTERS", tmp_path / "masters.json")
    monkeypatch.setattr(P, "PLACEMENT", tmp_path / "placement.pkl")
    P.write_masters(pl, P.MASTERS)
    P.save_placement(pl, P.PLACEMENT)
    monkeypatch.setattr(P, "place", lambda **kw: pytest.fail("measured again"))
    assert P.committed_placement().masters == pl.masters
