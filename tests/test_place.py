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
    assert dict((loc.wght, why) for loc, why in pl.masters)[700].startswith("anchor")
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


def test_sobol_points_are_pinned_and_quiet():
    """`seed=` fixes the sample (a scipy change would move it: this fails)."""
    import warnings

    from tools.space.place import sobol_points

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        pts = sobol_points()
    assert len(pts) == 64
    assert pts[0] == Location(666.32, 95.53, 7.41, -4.89)  # wdth 80-135 (99.88 in 90-125)


def test_drift_summary_caps_the_glyphs():
    from tools.space.place import drift_summary

    drift = [f"g{i:02d}: k (1.0, 0): 2 -> 3" for i in range(25)] + ["g00: lines +(0, 0, 1)"]
    out = drift_summary(drift, glyphs=20)
    assert out[0] == "  - plan drift: 26 field(s) in 25 glyph(s) (k 25, lines 1)"
    assert len(out) == 1 + 21 + 1 and out[-1] == "    - and 5 more glyph(s)"
    assert drift_summary([]) == ["  - plan drift: none"]


def test_a_screen_that_cannot_build_stops(tmp_path):
    from tools.space.place import PlacementError

    def fragile(masters, out_dir, plans=None, **kw):
        if "trial" in str(out_dir) and len(masters) < 17 and plans is not None and plans.get("screened"):
            raise ValueError("glyph sets differ")
        return fake_build(masters, out_dir, plans, **kw)

    def marking(masters, workers=None):
        return {**fake_plan(masters), "screened": True}

    with pytest.raises(PlacementError, match="screening"):
        place(measure=fake_measure, build=fragile, budget_per_glyph=10_000, generate=fake_generate,
              plan=marking, workers=1, out_dir=tmp_path)


def test_over_budget_with_an_interior_master_last_is_said(tmp_path):
    from tools.space.place import data_note

    pl = run(tmp_path, 2500)
    assert pl.over_budget and all(not r.failures for r in pl.results)
    assert pl.masters[-1][1].startswith("worst point")
    assert "last master was added for an interior point" in data_note(pl, "")


def test_build_only_is_deterministic(tmp_path):
    import tools.space.place as P

    pl = run(tmp_path / "search", 10_000)
    P.write_masters(pl, tmp_path / "masters.json")
    a = P.build_committed(tmp_path / "a", tmp_path / "masters.json", fake_generate, fake_plan, fake_build)
    b = P.build_committed(tmp_path / "b", tmp_path / "masters.json", fake_generate, fake_plan, fake_build)
    assert a.ttf.read_bytes() == b.ttf.read_bytes() == pl.report.ttf.read_bytes()
    assert json.loads((tmp_path / "masters.json").read_text())["font"]["ttf_sha256"] == P.file_sha256(a.ttf)


def _committed(tmp_path, monkeypatch, budget):
    """A search's outputs in tmp_path, and the module pointed at them."""
    import tools.space.place as P

    for name, rel in (("MASTERS", "sources/masters.json"), ("DATA_NOTE", "notes/phase2-data.md"),
                      ("EVIDENCE", "notes/evidence/placement.md"), ("PLACEMENT", "build/placement.pkl")):
        monkeypatch.setattr(P, name, tmp_path / rel)
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    real = P.place

    def fake_place(**kw):
        kw.pop("workers", None)
        return real(measure=fake_measure, build=fake_build, generate=fake_generate, plan=fake_plan,
                    workers=1, **kw)

    monkeypatch.setattr(P, "place", fake_place)
    assert P.main(["--out", str(tmp_path / "build"), "--budget", str(budget)]) in (0, 1)
    return P


def test_from_committed_leaves_the_committed_notes_alone(tmp_path, monkeypatch):
    P = _committed(tmp_path, monkeypatch, 10_000)
    notes = {p: p.read_bytes() for p in (P.MASTERS, P.DATA_NOTE, P.EVIDENCE)}
    assert b"pruned" in notes[P.EVIDENCE]  # the search's log
    assert b" s |" not in notes[P.EVIDENCE] and b"min." not in notes[P.EVIDENCE]  # no timings
    code = P.main(["--from-committed", "--out", str(tmp_path / "build")])
    assert code == 0
    assert {p: p.read_bytes() for p in notes} == notes
    assert (tmp_path / "build" / "committed" / "placement.md").exists()
    assert (tmp_path / "build" / "timings.md").exists()


def test_committed_verdict(tmp_path, monkeypatch):
    import tools.space.place as P

    pl = run(tmp_path / "a", 1500)  # over budget: interior points fail by design
    data = P.masters_data(pl)
    code, lines = P.committed_verdict(pl, data)
    assert code == 0 and any("over budget by design" in line for line in lines)
    within = {**data, "size": {**data["size"], "over_budget": False}}
    # --strict (CI): any failing point fails, over budget or not
    code, lines = P.committed_verdict(pl, data, strict=True)
    assert code == 1 and "interior point(s) fail" in "\n".join(lines)
    pl.over_budget = False
    assert P.committed_verdict(pl, within)[0] == 1
    other = {**data, "font": {"ttf_sha256": "0" * 64}}
    code, lines = P.committed_verdict(pl, other)
    assert code == 1 and any("differs" in line for line in lines)
    pl.results[0].failures.append("x: advance")
    code, lines = P.committed_verdict(pl, data)
    assert code == 1 and "anchor" in lines[0]


@pytest.mark.tex
@pytest.mark.skipif(__import__("shutil").which("mpost") is None, reason="needs MetaPost")
def test_build_only_is_byte_identical(tmp_path):
    """Two builds from one masters.json (real masters, plans and build) give
    the same TTF and WOFF2 bytes: Task 14's check."""
    import tools.space.place as P

    path = tmp_path / "masters.json"
    path.write_text(json.dumps({"masters": [
        {"location": {"wght": 400, "wdth": 100, "opsz": 10, "slnt": 0}, "reason": "default (cmr10)"},
        {"location": {"wght": 700, "wdth": 100, "opsz": 10, "slnt": 0}, "reason": "anchor cmb10"},
    ]}))
    a = P.build_committed(tmp_path / "a", path)
    b = P.build_committed(tmp_path / "b", path)
    assert a.ttf.read_bytes() == b.ttf.read_bytes()
    assert a.woff2.read_bytes() == b.woff2.read_bytes()


def test_grid_spans_the_model_from_the_default():
    from tools.space.place import grid, fixed_start
    from tools.space.axes import ANCHORS, DEFAULT

    g = grid()
    assert len(g) == 3 * 3 * 3 * 2 and DEFAULT in g
    start = fixed_start()
    locs = [loc for loc, _ in start]
    assert locs[0] == DEFAULT and len(locs) == len(set(locs))
    assert set(ANCHORS.values()) <= set(locs)
    assert len(locs) == 54 + sum(1 for a in set(ANCHORS.values()) if a not in g)


def test_grid_gives_every_axis_direction_full_weight():
    # the reason for grid(): on DEFAULT and the corners alone, a point at
    # wdth max and slnt min gets those deltas only at 0.375 (wght 550)
    from fontTools.varLib.models import VariationModel
    from tools.space.axes import AXES, DEFAULT
    from tools.space.place import TAGS, corners, grid

    def norm(loc):
        out = {}
        for t in TAGS:
            v, d, (lo, hi) = getattr(loc, t), getattr(DEFAULT, t), AXES[t]
            out[t] = 0.0 if v == d else ((v - d) / (hi - d) if v > d else (v - d) / (d - lo))
        return {k: v for k, v in out.items() if v}

    from tools.space.axes import Location
    pt = norm(Location(550, AXES["wdth"][1], 5, -12))  # wdth max, slnt min, mid wght
    for masters, ok in (([DEFAULT, *corners()], False), (grid(), True)):
        m = VariationModel([norm(x) for x in masters], axisOrder=list(TAGS))
        sc = dict(zip(map(lambda l: tuple(sorted(l.items())), m.locations), m.getScalars(pt)))
        assert (sc.get((("slnt", -1.0), ("wdth", 1.0)), 0.0) == 1.0) is ok


def test_workers_reach_the_plans_and_the_build(tmp_path, monkeypatch):
    """--workers: on a 4-core runner the default (all cores but two) is 2."""
    import tools.space.place as P

    seen = {}

    def plan(ms, workers=None):
        seen["plan"] = workers
        return {}

    def build(ms, out_dir, plans=None, outline_cache=None, workers=None, quantize_cache=None):
        seen["build"] = workers
        seen["caches"] = (outline_cache, quantize_cache)

    monkeypatch.setattr(P, "build_variable", build)
    path = tmp_path / "masters.json"
    path.write_text(json.dumps({"masters": [
        {"location": {"wght": 400, "wdth": 100, "opsz": 10, "slnt": 0}, "reason": "default (cmr10)"},
    ]}))
    P.build_committed(tmp_path / "a", path, lambda locs: locs, plan, build, workers=4)
    assert seen == {"plan": 4, "build": 4, "caches": (P.OUTLINE_CACHE, P.QUANTIZE_CACHE)}
    assert P.QUANTIZE_CACHE == P.CACHE / "quantize"
    search = P._Search([], None, build, None, plan, 3, tmp_path, False, lambda s: None)
    assert search.build_kwargs["workers"] == 3


def test_workers_reach_master_generation(tmp_path, monkeypatch):
    import tools.space.masters as M
    import tools.space.place as P

    # masters_at's own pool
    pool = {}
    monkeypatch.setattr(M, "run_parallel", lambda jobs, workers=None, **kw: pool.update(workers=workers) or [])
    M.masters_at([], workers=4)
    assert pool == {"workers": 4}

    # and what place hands it, from --build-only and from the search
    seen = []
    monkeypatch.setattr(P, "masters_at", lambda locs, workers=None: seen.append(workers) or list(locs))
    path = tmp_path / "masters.json"
    path.write_text(json.dumps({"masters": [
        {"location": {"wght": 400, "wdth": 100, "opsz": 10, "slnt": 0}, "reason": "default (cmr10)"},
    ]}))
    P.build_committed(
        tmp_path / "a", path, P.masters_at, lambda ms, workers=None: {}, lambda ms, out, plans: None, workers=4
    )
    search = P._Search([], None, fake_build, P.masters_at, fake_plan, 3, tmp_path, False, lambda s: None)
    search.masters([DEFAULT])
    assert seen == [4, 3]


@pytest.mark.parametrize("units, code", [(99.77, 0), (100.5, 1)])
def test_strict_passes_only_the_accepted_interior_point(tmp_path, units, code):
    """--strict over budget: an accepted interior point is no failure up to its
    ceiling, and is one past it (the g Jon accepted at 800/80/5/-6, capped at 100)."""
    import tools.space.place as P
    from tools.space.measure import _interp_failure, accept_interior

    pl = run(tmp_path, 1500)
    assert pl.over_budget
    for r in pl.results:
        r.failures.clear()
    loc = Location(800, 80, 5, -6)
    failures, note = accept_interior(loc, "g", units, [_interp_failure("g", units)])
    pl.results.append(PointResult(loc, None, units, "g", failures, {}, [note] if note else []))
    assert P.committed_verdict(pl, P.masters_data(pl), strict=True)[0] == code


@pytest.mark.parametrize("argv", [["--strict"], ["--strict", "--build-only"]])
def test_strict_needs_from_committed(argv, monkeypatch, capsys):
    import tools.space.place as P

    def never(*a, **kw):
        raise AssertionError("ran")

    monkeypatch.setattr(P, "place", never)
    monkeypatch.setattr(P, "build_committed", never)
    with pytest.raises(SystemExit) as e:
        P.main(argv)
    assert e.value.code == 2 and "--from-committed" in capsys.readouterr().err


def test_masters_json_says_how_it_was_made_and_with_what(tmp_path):
    import tools.space.place as P

    pl = run(tmp_path / "build", 10_000)
    data = P.masters_data(pl, " --fixed")
    assert data["generated_by"] == "python -m tools.space.place --fixed"
    tc = data["font"]["toolchain"]
    assert set(tc) >= {"python", "mf", "mpost", "numpy", "scipy", "fontTools"}
    assert P.masters_data(pl)["generated_by"] == "python -m tools.space.place"
    # the --strict path reads past the new fields
    assert P.committed_verdict(pl, data)[0] == 0


def _record_setup(tmp_path, monkeypatch, recorded_ttf):
    """masters.json with a recorded hash, and the build stood in for."""
    import tools.space.place as P

    pl = run(tmp_path / "search", 10_000)
    path = tmp_path / "masters.json"
    P.write_masters(pl, path)
    data = json.loads(path.read_text())
    data["font"] = {"ttf_sha256": recorded_ttf, "woff2_sha256": "1" * 64, "toolchain": {"numpy": "0.0"}}
    path.write_text(json.dumps(data, indent=2) + "\n")
    monkeypatch.setattr(P, "MASTERS", path)

    def fake_committed(out_dir, path=None, workers=None):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        ttf, woff2 = out / "f.ttf", out / "f.woff2"
        ttf.write_bytes(b"ttf")
        woff2.write_bytes(b"woff2")
        return BuildReport(ttf, woff2, GLYPHS, 0, 0, 5, 1)

    monkeypatch.setattr(P, "build_committed", fake_committed)
    return P, path


def test_build_only_reports_a_mismatch_and_exits_0(tmp_path, monkeypatch, capsys):
    """CI tees --build-only under pipefail and uploads the hashes after it:
    a mismatch is printed, and check_builds / --strict are what fail."""
    P, path = _record_setup(tmp_path, monkeypatch, "0" * 64)
    before = path.read_bytes()
    assert P.main(["--build-only", "--out", str(tmp_path / "b")]) == 0
    out = capsys.readouterr().out
    assert f"ttf sha256 {P.file_sha256(tmp_path / 'b' / 'committed-font' / 'f.ttf')}" in out
    assert "MISMATCH: the ttf differs from masters.json" in out and "--record" in out
    assert "toolchain" in out and "numpy" in out  # what changed since the recording
    assert path.read_bytes() == before


def test_build_only_says_when_the_bytes_match(tmp_path, monkeypatch, capsys):
    import hashlib

    P, path = _record_setup(tmp_path, monkeypatch, hashlib.sha256(b"ttf").hexdigest())
    data = json.loads(path.read_text())
    data["font"]["woff2_sha256"] = hashlib.sha256(b"woff2").hexdigest()
    data["font"]["toolchain"] = P.toolchain()
    path.write_text(json.dumps(data, indent=2) + "\n")
    assert P.main(["--build-only", "--out", str(tmp_path / "b")]) == 0
    out = capsys.readouterr().out
    assert "MISMATCH" not in out and "ok: the TTF and WOFF2 are the ones recorded" in out


def test_build_only_record_rewrites_only_the_hashes_and_toolchain(tmp_path, monkeypatch, capsys):
    import hashlib

    P, path = _record_setup(tmp_path, monkeypatch, "0" * 64)
    before = json.loads(path.read_text())
    assert P.main(["--build-only", "--record", "--out", str(tmp_path / "b")]) == 0
    after = json.loads(path.read_text())
    assert after["font"] == {
        "ttf_sha256": hashlib.sha256(b"ttf").hexdigest(),
        "woff2_sha256": hashlib.sha256(b"woff2").hexdigest(),
        "toolchain": P.toolchain(),
    }
    assert {k: v for k, v in after.items() if k != "font"} == {k: v for k, v in before.items() if k != "font"}
    assert list(after) == list(before)  # same order
    assert "recorded" in capsys.readouterr().out
    # a second record changes nothing
    first = path.read_bytes()
    P.main(["--build-only", "--record", "--out", str(tmp_path / "b")])
    assert path.read_bytes() == first


def test_record_needs_build_only():
    import tools.space.place as P

    with pytest.raises(SystemExit):
        P.main(["--record"])
    with pytest.raises(SystemExit):
        P.main(["--from-committed", "--record"])


def test_notes_are_written_from_the_saved_committed_placement(tmp_path, monkeypatch):
    P = _committed(tmp_path, monkeypatch, 10_000)
    assert P.main(["--from-committed", "--out", str(tmp_path / "build")]) == 0
    assert P.main(["--notes"]) == 0
    first = P.DATA_NOTE.read_text().splitlines()[2]
    assert first.startswith("Generated by `python -m tools.space.place --notes` from the placement "
                            "`python -m tools.space.place --from-committed` built, measured and saved")
    ev = P.EVIDENCE.read_text()
    assert "--notes" in ev.splitlines()[2] and "## The run" in ev and "## The search" not in ev
    # a placement of other masters is refused, and nothing is written
    data = json.loads(P.MASTERS.read_text())
    data["masters"] = data["masters"][:1]
    P.MASTERS.write_text(json.dumps(data))
    before = P.DATA_NOTE.read_bytes()
    assert P.main(["--notes"]) == 1 and P.DATA_NOTE.read_bytes() == before


def test_over_budget_without_a_search_says_so(tmp_path):
    from tools.space.place import data_note, evidence

    pl = run(tmp_path / "a", 10_000)
    fixed = place(measure=fake_measure, build=fake_build, budget_per_glyph=10, generate=fake_generate,
                  plan=fake_plan, workers=1, out_dir=tmp_path / "b", start=pl.masters, search=False)
    assert fixed.over_budget and not any(r.failures for r in fixed.results)
    note = data_note(fixed, " --fixed")
    assert "No search ran" in note and "every test point passes" in note and "search stopped" not in note
    assert "## The run" in evidence(fixed, " --fixed")
    fixed.results[-1].accepted = ["x: 25.00 units, accepted to 26 (ACCEPTED_INTERIOR)"]
    assert "every test point passes, 1 of them past 80 units as Jon accepted" in data_note(fixed, " --fixed")
    searched = run(tmp_path / "c", 1500)
    assert "The search stopped over the budget" in data_note(searched, "")


def test_rounding_defects_are_printed_axis_ends_are_not(tmp_path, capsys):
    """The build's "no master at" warning is dropped around the build (the
    axis ends are measured), but quantize's "rounding left defects" is
    printed, in the search and in --build-only."""
    import warnings

    import tools.space.place as P

    def warning_build(masters, out_dir, plans=None, **kw):
        warnings.warn("no master at wght 300: there the font falls back toward the default", UserWarning)
        warnings.warn("rounding left defects: x at wght400 (3 px)", UserWarning)
        return fake_build(masters, out_dir, plans, **kw)

    place(measure=fake_measure, build=warning_build, budget_per_glyph=10_000, generate=fake_generate,
          plan=fake_plan, workers=1, out_dir=tmp_path / "a", start=[(DEFAULT, "default")], search=False)
    err = capsys.readouterr().err
    assert "rounding left defects: x at wght400 (3 px)" in err and "no master at" not in err
    path = tmp_path / "masters.json"
    path.write_text(json.dumps({"masters": [
        {"location": {"wght": 400, "wdth": 100, "opsz": 10, "slnt": 0}, "reason": "default (cmr10)"},
    ]}))
    P.build_committed(tmp_path / "b", path, fake_generate, fake_plan, warning_build)
    err = capsys.readouterr().err
    assert "rounding left defects" in err and "no master at" not in err
