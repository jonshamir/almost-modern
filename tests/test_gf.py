"""GF reader, tested on hand-assembled files (format per gftype.web)."""

import struct

import numpy as np
import pytest

from tools.check.gf import read_gf

PRE, POST, POST_POST = 247, 248, 249
BOC, BOC1, EOC = 67, 68, 69
SKIP0, SKIP1 = 70, 71
NEW_ROW_0 = 74
PAINT1 = 64
CHAR_LOC = 245
XXX1, YYY, NO_OP = 239, 243, 244


def s4(v):
    return struct.pack(">i", v)


def build(chars, design_size=10 << 20, hppp=1 << 16):
    """chars: list of (code, boc_bytes_after_opcode_and_body, tfm_width, dx)."""
    out = bytearray([PRE, 131, 4]) + b"test"
    locs = []
    for code, body, tfm_w, dx in chars:
        locs.append((code, len(out), tfm_w, dx))
        out += body
    post_at = len(out)
    out += bytes([POST]) + s4(-1) + s4(design_size) + s4(0) + s4(hppp) + s4(hppp)
    out += s4(0) + s4(10) + s4(0) + s4(10)
    for code, ptr, tfm_w, dx in locs:
        out += bytes([CHAR_LOC, code]) + s4(dx) + s4(0) + s4(tfm_w) + s4(ptr)
    out += bytes([POST_POST]) + s4(post_at) + bytes([131]) + bytes([223] * 4)
    return bytes(out)


def boc(code, min_m, max_m, min_n, max_n):
    return bytes([BOC]) + s4(code) + s4(-1) + s4(min_m) + s4(max_m) + s4(min_n) + s4(max_n)


def test_plain_boc_rows_and_toggling():
    # 4 wide (m 0..3), 3 tall (n 0..2). Rows, top (n=2) first:
    #   n=2: .XX.   paint 1 white, 2 black
    #   n=1: (blank) skip0 then
    #   n=0: XXXX   new_row_0, paint 4
    body = boc(65, 0, 3, 0, 2) + bytes([1, 2, SKIP0, NEW_ROW_0, 4, EOC])
    font = read_gf(build([(65, body, 1 << 19, 5 << 16)]))
    ch = font.chars[65]
    assert (ch.min_m, ch.max_m, ch.min_n, ch.max_n) == (0, 3, 0, 2)
    expected = np.array(
        [[0, 1, 1, 0], [0, 0, 0, 0], [1, 1, 1, 1]], dtype=bool
    )
    assert np.array_equal(ch.bitmap, expected)
    assert ch.tfm_width == 1 << 19
    assert ch.dx == 5 << 16
    assert font.design_size == 10 << 20
    assert font.hppp == 1 << 16
    assert font.comment == b"test"


def test_boc1_skip_and_new_row_offset():
    # boc1: c, del_m, max_m, del_n, max_n  -> m 2..5, n -1..2 (4x4)
    # n=2: new start: paint 0 white then 1 black at m=2 -> X...
    # skip1 1: skips n=1 (blank), next row n=0 white start
    # n=0: paint 3 white, 1 black -> ...X
    # new_row_1: n=-1, first black at m=3 -> .XX.
    body = bytes([BOC1, 66, 3, 5, 3, 2])
    body += bytes([0, 1, SKIP1, 1, 3, 1, NEW_ROW_0 + 1, 2, EOC])
    font = read_gf(build([(66, body, 0, 0)]))
    ch = font.chars[66]
    assert (ch.min_m, ch.max_m, ch.min_n, ch.max_n) == (2, 5, -1, 2)
    expected = np.array(
        [[1, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 1], [0, 1, 1, 0]], dtype=bool
    )
    assert np.array_equal(ch.bitmap, expected)


def test_specials_and_paint1_are_handled():
    body = bytes([XXX1, 3]) + b"abc" + bytes([YYY]) + s4(7) + bytes([NO_OP])
    body += boc(1, 0, 69, 0, 0) + bytes([0, PAINT1, 70, EOC])
    font = read_gf(build([(1, body, 0, 0)]))
    assert font.chars[1].bitmap.sum() == 70


def test_ink_box_ignores_blank_margins():
    # box m 0..3, n 0..2; only (m=1..2, n=2) is black
    body = boc(70, 0, 3, 0, 2) + bytes([1, 2, EOC])
    ch = read_gf(build([(70, body, 0, 0)])).chars[70]
    assert ch.ink_box() == (1, 2, 2, 2)
    blank = boc(71, 0, 3, 0, 2) + bytes([EOC])
    assert read_gf(build([(71, blank, 0, 0)])).chars[71].ink_box() is None


def test_rejects_non_gf():
    with pytest.raises(ValueError):
        read_gf(b"\x00\x01\x02")
