import math

import pytest

from tools.space.axes import ANCHORS, AXES, DEFAULT, SLNT_SL, Location, ligs_at, params_at
from tools.space.params import read_params


@pytest.mark.parametrize("font", list(ANCHORS))
def test_anchor_params_are_knuths(font):
    got, want = params_at(ANCHORS[font]), read_params(font)
    assert got.design_size == pytest.approx(want.design_size)
    assert list(got.values) == list(want.values)
    for k, v in want.values.items():
        if k == "ligs":
            assert got.values[k] == 2
        elif isinstance(v, float):
            assert got.values[k] == pytest.approx(v, rel=1e-12, abs=1e-15), (font, k)
        else:
            assert got.values[k] == v


def test_axes_and_anchors():
    assert SLNT_SL == pytest.approx(-9.462322208025617)
    assert AXES == {"wght": (300, 800), "wdth": (80, 135), "opsz": (5, 24), "slnt": (-12.0, 0)}  # Jon, 2026-12-29
    assert DEFAULT == Location(400, 100, 10, 0) == ANCHORS["cmr10"]
    assert len(ANCHORS) == 21


def test_params_continuous_at_knuth_sizes():
    # 17.28: cmr17's size, where the roman's last piece ends; 14.4: a bold
    # size between 12 and 17.28, where the bold keeps its 12 pt difference
    for s in (6, 7, 8, 9, 10, 12, 14.4, 17.28):
        for w in (400, 550, 700):
            lo, hi = params_at(Location(w, 100, s - 1e-9, 0)), params_at(Location(w, 100, s + 1e-9, 0))
            for k, v in lo.values.items():
                if isinstance(v, float):
                    assert hi.values[k] == pytest.approx(v, abs=1e-6), (s, w, k)


def test_sizes_interpolate_per_em():
    a, b = read_params("cmr12"), read_params("cmr17")
    mid = params_at(Location(400, 100, (12 + 17.28) / 2, 0))
    assert mid.values["stem#"] == pytest.approx((a.values["stem#"] + b.values["stem#"]) / 2)


def test_bold_past_12pt_keeps_12pt_difference():
    r12, b12 = params_at(Location(400, 100, 12, 0)), params_at(Location(700, 100, 12, 0))
    r17, b17 = params_at(Location(400, 100, 17.28, 0)), params_at(Location(700, 100, 17.28, 0))
    for k in ("stem#", "hair#", "u#"):
        assert b17.values[k] - r17.values[k] == pytest.approx(b12.values[k] - r12.values[k])


def test_slant_and_width():
    assert params_at(Location(400, 100, 10, -20)).values["slant"] == pytest.approx(math.tan(math.radians(20)))
    mid = params_at(Location(400, 107.5, 10, 0)).values["u#"]
    assert mid == pytest.approx(read_params("cmr10").values["u#"] * 1.15**0.5)


def test_extrapolates_along_end_pieces():
    for low, mid, high in [
        (Location(400, 100, 4, 0), Location(400, 100, 5, 0), Location(400, 100, 6, 0)),
        (Location(700, 100, 18, 0), Location(700, 100, 19, 0), Location(700, 100, 20, 0)),
        (Location(300, 100, 10, 0), Location(400, 100, 10, 0), Location(500, 100, 10, 0)),
    ]:
        a, b, c = (params_at(x).values["stem#"] for x in (low, mid, high))
        assert c - b == pytest.approx(b - a), mid


def test_fixed_values():
    r = read_params("cmr10").values
    for loc in (Location(400, 100, 5, 0), Location(850, 130, 4, 5), Location(550, 107, 6.5, -3)):
        p = params_at(loc)
        assert p.design_size == loc.opsz
        assert p.values["ligs"] == 2
        for k, v in r.items():
            if isinstance(v, (bool, str)):
                assert p.values[k] == v


# --- the hairline floor (a deviation: tools/space/deviations.py) ---

from tools.check.raster import UPM  # noqa: E402
from tools.space.axes import FLOOR_UNITS, FLOORED, HAIRLINE_FLOOR  # noqa: E402

NO_FLOOR = frozenset({HAIRLINE_FLOOR})


@pytest.mark.parametrize("font", list(ANCHORS))
def test_floor_changes_no_anchor(font):
    assert params_at(ANCHORS[font]) == params_at(ANCHORS[font], NO_FLOOR)


def test_floor_holds_hair_and_cap_hair_above_tiny():
    loc = Location(300, 100, 6, 0)
    raw, floored = params_at(loc, NO_FLOOR).values, params_at(loc).values
    floor = raw["tiny#"] + FLOOR_UNITS / UPM
    assert FLOORED == ("hair#", "cap_hair#")
    for k in FLOORED:
        assert raw[k] < floor and floored[k] == pytest.approx(floor)
    for k, v in raw.items():  # vair#, thin_join# and the rest stay
        if k not in FLOORED:
            assert floored[k] == v, k


def test_floor_is_continuous_and_only_raises():
    for s in (5, 5.5, 6, 6.5, 7, 8, 10, 24):
        prev = None
        for w in range(300, 401, 5):
            v = params_at(Location(w, 100, s, 0)).values
            raw = params_at(Location(w, 100, s, 0), NO_FLOOR).values
            floor = v["tiny#"] + FLOOR_UNITS / UPM
            for k in FLOORED:
                assert v[k] == max(raw[k], floor)
            if prev is not None:
                for k in FLOORED:  # no jump: no more than the raw value or the floor moves
                    step = max(abs(raw[k] - prev[1][k]), abs(floor - prev[2]))
                    assert abs(v[k] - prev[0][k]) <= step + 1e-15
            prev = v, raw, floor


def test_unknown_parameter_deviation_is_refused():
    with pytest.raises(ValueError):
        params_at(DEFAULT, frozenset({"bulb-cut"}))


# --- the overshoot floor (a provisional deviation: tools/space/deviations.py) ---

from tools.space.axes import (  # noqa: E402
    OVERSHOOT_FLOOR,
    OVERSHOOT_FLOOR_UNITS,
    PARAM_DEVIATIONS,
)

NO_O_FLOOR = frozenset({OVERSHOOT_FLOOR})
HEAVY_BIG = Location(800, AXES["wdth"][1], 24, 0)  # the heavy, large corner: o# < 0 (Task 7)


@pytest.mark.parametrize("font", list(ANCHORS))
def test_overshoot_floor_changes_no_anchor(font):
    assert params_at(ANCHORS[font], NO_O_FLOOR).values["o#"] > 0
    assert params_at(ANCHORS[font]) == params_at(ANCHORS[font], NO_O_FLOOR)


def test_overshoot_floor_holds_o_at_one_unit_and_nothing_else():
    raw, floored = params_at(HEAVY_BIG, NO_O_FLOOR).values, params_at(HEAVY_BIG).values
    assert OVERSHOOT_FLOOR_UNITS == 1.0  # the controller's ruling, 2026-12-28
    assert raw["o#"] < 0 and floored["o#"] == pytest.approx(1.0 / UPM)
    for k, v in raw.items():  # the rest stay
        if k != "o#":
            assert floored[k] == v, k


def test_overshoot_floor_is_continuous():
    for d, s in ((AXES["wdth"][0], 24), (AXES["wdth"][1], 24), (100, 20)):  # the wdth ends
        prev = None
        for w in range(700, 801, 5):
            loc = Location(w, d, s, 0)
            v, raw = params_at(loc).values["o#"], params_at(loc, NO_O_FLOOR).values["o#"]
            assert v == max(raw, OVERSHOOT_FLOOR_UNITS / UPM)
            if prev is not None:  # no jump
                assert abs(v - prev[0]) <= abs(raw - prev[1]) + 1e-15
            prev = v, raw


def test_the_floors_are_parameter_deviations():
    assert PARAM_DEVIATIONS == {HAIRLINE_FLOOR, OVERSHOOT_FLOOR, APEX_FLOOR}
    none = params_at(HEAVY_BIG, PARAM_DEVIATIONS).values
    # the hairlines don't bind here
    assert none == params_at(HEAVY_BIG, frozenset({OVERSHOOT_FLOOR, APEX_FLOOR})).values
    assert none["o#"] < 0 and none["apex_o#"] < 0
    lean = Location(300, 100, 6, 0)
    assert params_at(lean, PARAM_DEVIATIONS) == params_at(lean, NO_FLOOR)


def test_a_floor_left_out_of_the_shipped_set_is_not_applied(monkeypatch):
    # reverting a floor is taking its id out of PARAM_DEVIATIONS: then it is off
    from tools.space import axes

    monkeypatch.setattr(axes, "PARAM_DEVIATIONS", frozenset({HAIRLINE_FLOOR}))
    assert params_at(HEAVY_BIG).values["o#"] < 0
    assert params_at(HEAVY_BIG) == params_at(HEAVY_BIG, NO_FLOOR)
    lean = Location(300, 100, 6, 0)
    assert params_at(lean) != params_at(lean, NO_FLOOR)  # the hairline floor still holds
    monkeypatch.setattr(axes, "PARAM_DEVIATIONS", frozenset({OVERSHOOT_FLOOR}))
    assert params_at(lean).values["hair#"] == params_at(lean, NO_O_FLOOR).values["hair#"]
    assert params_at(lean) == params_at(lean, NO_O_FLOOR)


# --- the apex floor (a deviation: tools/space/deviations.py) ---

from tools.space.axes import APEX_FLOOR, APEX_FLOOR_UNITS, apex_zero_wght  # noqa: E402

NO_APEX_FLOOR = frozenset({APEX_FLOOR})


@pytest.mark.parametrize("font", list(ANCHORS))
def test_apex_floor_changes_no_anchor(font):
    # Knuth's apex_o# is >= 0 in all 21 fonts, so the floor is a no-op there
    assert read_params(font).values["apex_o#"] >= 0
    assert params_at(ANCHORS[font], NO_APEX_FLOOR).values["apex_o#"] >= 0
    assert params_at(ANCHORS[font]) == params_at(ANCHORS[font], NO_APEX_FLOOR)


@pytest.mark.parametrize("wght", [700, 800])
def test_apex_floor_holds_apex_o_at_zero_and_nothing_else(wght):
    loc = Location(wght, 100, 24, 0)
    raw, floored = params_at(loc, NO_APEX_FLOOR).values, params_at(loc).values
    assert APEX_FLOOR_UNITS == 0.0  # Jon, 2026-12-28
    assert raw["apex_o#"] < 0 and floored["apex_o#"] == 0.0
    for k, v in raw.items():
        if k != "apex_o#":
            assert floored[k] == v, k


def test_apex_floor_changes_nothing_at_opsz_10_and_is_continuous():
    for w in range(300, 801, 50):
        loc = Location(w, 100, 10, 0)
        assert params_at(loc) == params_at(loc, NO_APEX_FLOOR), w
    for w in range(650, 801, 5):
        loc = Location(w, 100, 24, 0)
        raw = params_at(loc, NO_APEX_FLOOR).values["apex_o#"]
        assert params_at(loc).values["apex_o#"] == max(raw, APEX_FLOOR_UNITS / UPM)


def test_apex_zero_wght_is_where_knuths_apex_o_turns_negative():
    def raw(wght, s):
        return params_at(Location(wght, 100, s, 0), NO_APEX_FLOOR).values["apex_o#"]

    for s in (17.28, 18, 19, 20, 21, 22, 23, 24):
        w = apex_zero_wght(s)
        if w is None:
            assert raw(AXES["wght"][1], s) >= 0, s
        else:
            assert raw(w - 0.5, s) > 0 > raw(w + 0.5, s), s
    # nowhere at or below Knuth's largest size
    assert all(apex_zero_wght(s / 4) is None for s in range(20, 70))
    assert apex_zero_wght(17.28) is None


def test_the_docstring_states_the_apex_boundary():
    from tools.space import axes

    text = " ".join(axes.__doc__.split())
    assert (f"from about wght {apex_zero_wght(24):.0f} at opsz 24 and "
            f"{apex_zero_wght(20):.0f} at opsz 20; never at opsz 17.28 or below") in text


# --- the ligs=1 region (Knuth's cmr5 forms no f-ligatures) ---


@pytest.mark.parametrize("font", list(ANCHORS))
def test_ligs_at_is_knuths(font):
    assert ligs_at(ANCHORS[font]) == read_params(font).values["ligs"]


def test_ligs1_region():
    assert ligs_at(Location(400, 100, 5.4, 0)) == 1 and ligs_at(Location(540, 135, 5, -12)) == 1
    assert ligs_at(Location(400, 100, 5.6, 0)) == 2 and ligs_at(Location(560, 80, 5, 0)) == 2
    # strict: ligatures form at exactly the bounds
    assert ligs_at(Location(400, 100, 5.5, 0)) == 2 and ligs_at(Location(550, 100, 5, 0)) == 2
