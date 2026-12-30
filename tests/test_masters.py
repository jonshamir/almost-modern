"""Masters (tools/space/masters.py): both branches per master, one plan per glyph."""

import shutil

import pytest

from tools.build.glyphs import glyph_identity
from tools.geom.engine import paint_shape
from tools.geom.plan import PlanError
from tools.space.axes import ANCHORS, DEFAULT
from tools.space.branches import BRANCHES, DEFAULT_SIDE
from tools.space import masters as masters_mod
from tools.space.masters import (
    Master,
    compat_signature,
    font_plan,
    glyph_chars,
    master_glyphs,
    master_outlines,
    masters_at,
)

PHASE1 = ["cmr10", "cmb10", "cmr5", "cmr17"]
needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def tex(f):
    return pytest.mark.tex(needs_tex(f))


@pytest.fixture(scope="module")
def phase1_masters():
    return masters_at([ANCHORS[f] for f in PHASE1])


@pytest.fixture(scope="module")
def phase1_plans(phase1_masters):
    return font_plan(phase1_masters)


def test_font_plan_needs_the_default_first():
    with pytest.raises(ValueError, match="DEFAULT"):
        font_plan([Master(ANCHORS["cmb10"], {}, {})])
    with pytest.raises(ValueError):
        font_plan([])


def test_glyph_chars_take_only_a_and_seven_from_the_other_side():
    # stand-ins: the side is all glyph_chars reads, through the dicts
    a, seven, b = ord("a"), ord("7"), ord("b")

    class C:
        def __init__(self, code, side):
            self.code, self.side = code, side
            self.name = {a: "The letter a", seven: "The numeral 7", b: "The letter b"}[code]

    def master(loc):
        return Master(
            loc,
            {c: C(c, 0) for c in (a, seven, b)},
            {c: C(c, 1) for c in (a, seven, b)},
        )

    by_name = glyph_chars([master(DEFAULT), master(ANCHORS["cmb10"])])
    assert sorted(by_name) == ["a", "a.alt", "b", "seven", "seven.alt"]
    assert [c.side for c in by_name["a"]] == [0, 0]
    assert [c.side for c in by_name["a.alt"]] == [1, 1]
    assert [c.side for c in by_name["seven.alt"]] == [1, 1]
    assert [c.side for c in by_name["b"]] == [0, 0]


def test_glyph_chars_refuse_masters_with_other_glyphs():
    class C:
        def __init__(self, code):
            self.code, self.name = code, f"The letter {chr(code)}"

    m0 = Master(DEFAULT, {98: C(98)}, {98: C(98)})
    m1 = Master(ANCHORS["cmr5"], {98: C(98), 99: C(99)}, {98: C(98), 99: C(99)})
    with pytest.raises(PlanError, match=r"\[.c.\]"):
        glyph_chars([m0, m1])


@tex
def test_masters_carry_both_sides(phase1_masters):
    from tools.space.generate import chars_at

    hooks = {hook: DEFAULT_SIDE[g] for g, (hook, _) in BRANCHES.items()}
    cmr10, cmb10 = phase1_masters[0], phase1_masters[1]
    assert cmr10.loc == DEFAULT and cmb10.loc == ANCHORS["cmb10"]
    assert cmr10.chars.keys() == chars_at(DEFAULT, forced=hooks).keys()
    for m in phase1_masters:
        for g, (_, code) in BRANCHES.items():
            assert paint_shape(m.chars[code]) != paint_shape(m.alt_chars[code]), (m.loc, g)
    # the a's two constructions: cmr10's and cmb10's own, each on both
    a = ord("a")
    assert paint_shape(cmr10.chars[a]) == paint_shape(cmb10.chars[a])
    assert paint_shape(cmr10.alt_chars[a]) == paint_shape(cmb10.alt_chars[a])


@tex
def test_font_plan_compatible_over_phase1_anchors(phase1_masters, phase1_plans):
    names = {glyph_identity(ch.name)[0] for ch in phase1_masters[0].chars.values()}
    assert set(phase1_plans) == names | {"a.alt", "seven.alt"}
    signatures: dict[str, set] = {}
    for m in phase1_masters:
        outlines, alternates = master_outlines(m, phase1_plans)
        assert set(alternates) == {"a", "seven"}
        assert len(outlines) == len(m.chars)
        for o in outlines:
            signatures.setdefault(glyph_identity(o.name)[0], set()).add(compat_signature(o))
        for name, o in alternates.items():
            signatures.setdefault(f"{name}.alt", set()).add(compat_signature(o))
    assert set(signatures) == set(phase1_plans)
    differ = sorted(n for n, s in signatures.items() if len(s) != 1)
    assert differ == []


def test_glyph_chars_match_by_name_not_slot():
    class C:
        def __init__(self, code, name):
            self.code, self.name = code, name

    def master(loc, chars):
        d = {c.code: c for c in chars}
        return Master(loc, d, d)

    m0 = master(DEFAULT, [C(0o13, "The ligature ff"), C(98, "The letter b")])
    m1 = master(ANCHORS["cmr5"], [C(98, "The letter b"), C(0o14, "The ligature ff")])
    by_name = glyph_chars([m0, m1])
    assert list(by_name) == ["f_f", "b"]  # the default's code order
    assert [c.code for c in by_name["f_f"]] == [0o13, 0o14]


class _C:
    def __init__(self, code, name):
        self.code, self.name = code, name


def test_master_glyphs_refuse_a_duplicate_name():
    chars = {0o13: _C(0o13, "The ligature ff"), 0o14: _C(0o14, "The ligature ff")}
    with pytest.raises(PlanError, match="both 'f_f'"):
        master_glyphs(Master(ANCHORS["cmr5"], chars, chars))


def test_master_glyphs_refuse_alt_chars_without_the_a():
    a = {97: _C(97, "The letter a")}
    with pytest.raises(PlanError, match=r"cmr5|opsz=5.*lack 'a'"):
        master_glyphs(Master(ANCHORS["cmr5"], a, {}))


def test_masters_at_names_every_failure(monkeypatch):
    from tools.space.pool import Result

    def fail_all(jobs, *args, **kwargs):
        return [Result(error=f"GenerationError: run {i}") for i, _ in enumerate(jobs)]

    monkeypatch.setattr(masters_mod, "run_parallel", fail_all)
    with pytest.raises(Exception) as e:
        masters_at([DEFAULT, ANCHORS["cmb10"]])
    msg = str(e.value)
    for i in range(4):
        assert f"run {i}" in msg
    assert "alt side" in msg and "default side" in msg


# --- digests and the outline cache (Task 12) --------------------------------


def test_canonical_ignores_set_and_dict_order():
    import numpy as np

    from tools.geom.plan import GlyphPlan
    from tools.space.masters import canonical, plan_digest

    a = GlyphPlan(k={(1.0, 0): 2, (2.0, 1): 3}, lines={(0, 0, 1), (1, 0, 2), (0, 1, 0)})
    b = GlyphPlan(k={(2.0, 1): 3, (1.0, 0): 2}, lines={(0, 1, 0), (1, 0, 2), (0, 0, 1)})
    assert canonical(a) == canonical(b) and plan_digest(a) == plan_digest(b)
    c = GlyphPlan(k={(1.0, 0): 2, (2.0, 1): 4}, lines=a.lines)
    assert plan_digest(c) != plan_digest(a)
    assert canonical(np.array([1.0, 2.0])) != canonical(np.array([1.0, 2.5]))
    assert canonical(float("nan")) == canonical(float("nan"))


@tex
def test_master_outlines_cache(phase1_masters, phase1_plans, tmp_path, monkeypatch):
    """Cached outlines are the built ones; a second build reads them all."""
    m = phase1_masters[1]
    plain, plain_alts = master_outlines(m, phase1_plans)
    first, first_alts = master_outlines(m, phase1_plans, cache=tmp_path)
    assert len(list(tmp_path.glob("*.pkl"))) == len(plain) + len(plain_alts)

    def no_jobs(jobs, *a, **k):
        assert not jobs, f"{len(jobs)} outlines built again"
        return []

    monkeypatch.setattr(masters_mod, "run_parallel", no_jobs)
    second, second_alts = master_outlines(m, phase1_plans, cache=tmp_path)
    for got, alts in ((first, first_alts), (second, second_alts)):
        assert [compat_signature(o) for o in got] == [compat_signature(o) for o in plain]
        assert [[p.tolist() for p in o.polygons()] for o in got] == [[p.tolist() for p in o.polygons()] for o in plain]
        assert set(alts) == set(plain_alts)


def test_engine_code_follows_the_imports():
    """Every tools.* module the engine and planner import, at any depth, is
    in the digest that keys plans and outlines; adding an import keys it."""
    from tools.space.masters import ENGINE_CODE, ROOT, module_file, tools_imports
    from tools.space.measure import MEASURE_CODE

    for code in (ENGINE_CODE, MEASURE_CODE):
        keyed = set(code)
        for path in code:
            if path.name == "measure.py":  # keyed itself; its imports are not the checks'
                continue
            for name in tools_imports(path):
                f = module_file(name)
                assert f is None or f in keyed, f"{path.name} imports {name}, not keyed"
    names = {p.relative_to(ROOT).as_posix() for p in ENGINE_CODE}
    assert {"tools/check/raster.py", "tools/check/point_budget.py", "tools/space/masters.py",
            "tools/geom/plan.py", "tools/geom/engine.py", "tools/mfrun/spy.py"} <= names



def test_engine_code_leaves_out_the_font_compiler():
    """Masters carry their kerns and ligatures (tools.build.kerning, liga),
    but the outline and plan digest does not follow the compiler: editing
    it does not rebuild every outline."""
    from tools.space.masters import ENGINE_CODE, ROOT

    names = {p.relative_to(ROOT).as_posix() for p in ENGINE_CODE}
    assert {"tools/build/kerning.py", "tools/build/liga.py"} <= names
    assert not {"tools/build/variable.py", "tools/build/quantize.py", "tools/build/ufo.py"} & names

def test_tools_imports_sees_lazy_and_from_imports(tmp_path):
    from tools.space.masters import tools_imports

    f = tmp_path / "m.py"
    f.write_text("import os\nfrom tools.geom import plan\n\ndef g():\n    from tools.check.raster import UPM\n")
    assert tools_imports(f) == {"tools.geom", "tools.geom.plan", "tools.check.raster"}
