import math

import pytest

from tools.mfrun.spy import classify_pen, parse_spy

SAMPLE = """\
CHAR 65 0.5 0.6 0 0.01 100 50 10
NAME The letter A
ITEM fill + 1 2 penstroke 0
K 0 0 0 0 10 0
K 10 10 10 0 0 10
PEN 1
K 0 0 0 0 0 0
ITEM fill - 0 1 erase 1
K 1 1 1 1 2 2
K 3 3 2 2 3 3
PEN 1
K 0 0 0 0 0 0
CULL
END
CHAR 66 0.25 0 0 0 50 50 10
END
"""


def test_parse_chars_items_knots_and_culls():
    chars = parse_spy(SAMPLE)
    assert [c.code for c in chars] == [65, 66]
    a = chars[0]
    assert (a.wd, a.ht, a.dp, a.ic, a.w) == (0.5, 0.6, 0, 0.01, 100)
    assert (a.pt, a.design_size) == (50, 10)
    assert a.px_per_em == 500
    assert a.name == "The letter A"
    assert chars[1].name == ""
    assert a.culls == 1
    assert len(a.items) == 2
    first, second = a.items
    assert (first.kind, first.sign, first.cyclic) == ("fill", +1, True)
    assert first.knots[1] == ((10, 10), (10, 0), (0, 10))
    assert (second.sign, second.cyclic, len(second.knots)) == (-1, False, 2)
    assert [(i.op, i.ordinal) for i in a.items] == [("penstroke", 0), ("erase", 1)]
    assert chars[1].items == []


def test_bbox_includes_control_points():
    item = parse_spy(SAMPLE)[0].items[0]
    assert item.bbox() == (0, 0, 10, 10)


def circle_knots(m):
    """makepath of pencircle transformed by 2x2 matrix m: 8 knots at 45 deg."""
    out = []
    for k in range(8):
        t = k * math.pi / 4
        x, y = 0.5 * math.cos(t), 0.5 * math.sin(t)
        p = (m[0][0] * x + m[0][1] * y, m[1][0] * x + m[1][1] * y)
        out.append((p, p, p))  # controls irrelevant for classification
    return out


def test_classify_null_pen():
    assert classify_pen([((0, 0), (0, 0), (0, 0))]) == ("null", 0, 0, 0)


def test_classify_circle_and_rotated_ellipse():
    kind, a, b, angle = classify_pen(circle_knots([[4, 0], [0, 4]]))
    assert kind == "ellipse" and a == pytest.approx(4) and b == pytest.approx(4)
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    m = [[6 * c, -2 * s], [6 * s, 2 * c]]  # xscaled 6 yscaled 2 rotated 30
    kind, a, b, angle = classify_pen(circle_knots(m))
    assert (a, b) == (pytest.approx(6), pytest.approx(2))
    assert angle == pytest.approx(30)
