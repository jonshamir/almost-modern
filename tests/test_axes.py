import math

import pytest

from tools.space.axes import ANCHORS, AXES, DEFAULT, SLNT_SL, Location, params_at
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
    assert AXES == {"wght": (400, 700), "wdth": (100, 115), "opsz": (5, 17.28), "slnt": (SLNT_SL, 0)}
    assert DEFAULT == Location(400, 100, 10, 0) == ANCHORS["cmr10"]
    assert len(ANCHORS) == 21


def test_params_continuous_at_knuth_sizes():
    for s in (6, 7, 8, 9, 10, 12):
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
