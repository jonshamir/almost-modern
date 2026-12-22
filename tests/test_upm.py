import pytest

from tools.check.upm import rounding_stats, line_drift


def test_exact_values_have_zero_error():
    s = rounding_stats([0.5, 0.25, 0.125], upm=1000)
    assert s.max_err_units == pytest.approx(0)
    assert s.exact_fraction == 1.0


def test_max_and_mean_error_in_units_and_em():
    # 0.3337 em at 1000 UPM = 333.7 -> 334, error 0.3 units
    # 0.1 em -> exact
    s = rounding_stats([0.3337, 0.1], upm=1000)
    assert s.max_err_units == pytest.approx(0.3)
    assert s.mean_err_units == pytest.approx(0.15)
    assert s.max_err_em == pytest.approx(0.0003)
    assert s.exact_fraction == 0.5


def test_upm_that_divides_the_grid_is_exact():
    # multiples of 1/18 em are exact at 1800 UPM but not at 1000
    values = [k / 18 for k in range(1, 19)]
    assert rounding_stats(values, upm=1800).exact_fraction == 1.0
    assert rounding_stats(values, upm=1000).exact_fraction < 1.0


def test_line_drift_accumulates_signed_errors():
    widths = {ord("a"): 0.3337, ord("b"): 0.1}
    # "aaa": 3 * 0.3 units of rounding up -> drift 0.9 units
    assert line_drift("aaab", widths, upm=1000) == pytest.approx(0.9)
    # unknown characters are skipped
    assert line_drift("a?", widths, upm=1000) == pytest.approx(0.3)


def test_exact_allows_tfm_fix_word_precision():
    # TFM stores widths in units of 2**-20 em; a value on the 1/18 em grid
    # arrives rounded to that precision and still counts as exact at 3600
    tfm_value = round(2 / 18 * 2**20) / 2**20  # off by 0.0015 units at 3600
    assert rounding_stats([tfm_value], upm=3600).exact_fraction == 1.0
