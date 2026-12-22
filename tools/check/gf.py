"""Reader for METAFONT's GF (generic font) bitmap files.

Format reference: gftype.web (Knuth). Each character is a bitmap whose pixel
in column m, row n is the unit square with lower-left corner (m, n), in
pixels relative to the character's reference point.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

PRE, POST, POST_POST = 247, 248, 249
BOC, BOC1, EOC = 67, 68, 69
PAINT1, PAINT2, PAINT3 = 64, 65, 66
SKIP0, SKIP1, SKIP2, SKIP3 = 70, 71, 72, 73
NEW_ROW_0, NEW_ROW_164 = 74, 238
XXX1, XXX2, XXX3, XXX4 = 239, 240, 241, 242
YYY, NO_OP = 243, 244
CHAR_LOC, CHAR_LOC0 = 245, 246
GF_ID = 131


@dataclass
class GFChar:
    code: int
    min_m: int
    max_m: int
    min_n: int
    max_n: int
    bitmap: np.ndarray  # bool, shape (rows, cols); row 0 is n = max_n
    tfm_width: int = 0  # fix_word, units of design size / 2**20
    dx: int = 0  # escapement in pixels * 2**16

    def ink_box(self) -> tuple[int, int, int, int] | None:
        """(min_m, max_m, min_n, max_n) of the black pixels, or None if blank.

        The box in the GF file is only an upper bound: METAFONT may report
        a column or row more than it paints.
        """
        rows = np.flatnonzero(self.bitmap.any(axis=1))
        cols = np.flatnonzero(self.bitmap.any(axis=0))
        if rows.size == 0:
            return None
        return (
            self.min_m + int(cols[0]),
            self.min_m + int(cols[-1]),
            self.max_n - int(rows[-1]),
            self.max_n - int(rows[0]),
        )


@dataclass
class GFFont:
    comment: bytes
    design_size: int  # fix_word points * 2**20
    hppp: int  # horizontal pixels per point * 2**16
    vppp: int
    chars: dict[int, GFChar] = field(default_factory=dict)


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def u(self, n: int) -> int:
        v = int.from_bytes(self.data[self.pos : self.pos + n], "big")
        self.pos += n
        return v

    def skip(self, n: int) -> None:
        self.pos += n

    def s4(self) -> int:
        (v,) = struct.unpack_from(">i", self.data, self.pos)
        self.pos += 4
        return v


def _read_char(r: _Reader, op: int) -> GFChar:
    if op == BOC:
        code = r.s4()
        r.s4()  # back pointer
        min_m, max_m, min_n, max_n = r.s4(), r.s4(), r.s4(), r.s4()
    else:
        code = r.u(1)
        del_m, max_m, del_n, max_n = r.u(1), r.u(1), r.u(1), r.u(1)
        min_m, min_n = max_m - del_m, max_n - del_n
    width = max(max_m - min_m + 1, 0)
    height = max(max_n - min_n + 1, 0)
    bitmap = np.zeros((height, width), dtype=bool)
    m, n, black = min_m, max_n, False

    def paint(d: int) -> None:
        nonlocal m, black
        if black and d:
            bitmap[max_n - n, m - min_m : m - min_m + d] = True
        m += d
        black = not black

    while True:
        op = r.u(1)
        if op < 64:
            paint(op)
        elif op <= PAINT3:
            paint(r.u(op - PAINT1 + 1))
        elif op == EOC:
            break
        elif SKIP0 <= op <= SKIP3:
            d = r.u(op - SKIP1 + 1) if op > SKIP0 else 0
            n -= d + 1
            m, black = min_m, False
        elif NEW_ROW_0 <= op <= NEW_ROW_164:
            n -= 1
            m, black = min_m + (op - NEW_ROW_0), True
        elif XXX1 <= op <= XXX4:
            r.skip(r.u(op - XXX1 + 1))
        elif op == YYY:
            r.pos += 4
        elif op == NO_OP:
            pass
        else:
            raise ValueError(f"bad GF opcode {op} inside character {code}")
    return GFChar(code, min_m, max_m, min_n, max_n, bitmap)


def read_gf(data: bytes | str | Path) -> GFFont:
    if not isinstance(data, (bytes, bytearray)):
        data = Path(data).read_bytes()
    if len(data) < 3 or data[0] != PRE or data[1] != GF_ID:
        raise ValueError("not a GF file")
    r = _Reader(data)
    r.pos = 2
    comment = r.data[3 : 3 + r.u(1)]
    r.skip(len(comment))

    chars: list[GFChar] = []
    while True:
        op = r.u(1)
        if op in (BOC, BOC1):
            chars.append(_read_char(r, op))
        elif XXX1 <= op <= XXX4:
            r.skip(r.u(op - XXX1 + 1))
        elif op == YYY:
            r.pos += 4
        elif op == NO_OP:
            pass
        elif op == POST:
            break
        else:
            raise ValueError(f"bad GF opcode {op} between characters")

    r.s4()  # pointer to last boc
    design_size, _checksum, hppp, vppp = r.s4(), r.s4(), r.s4(), r.s4()
    r.pos += 16  # overall min_m, max_m, min_n, max_n
    widths: dict[int, tuple[int, int]] = {}
    while True:
        op = r.u(1)
        if op == CHAR_LOC:
            c, dx, _dy, w, _p = r.u(1), r.s4(), r.s4(), r.s4(), r.s4()
        elif op == CHAR_LOC0:
            c, dm, w, _p = r.u(1), r.u(1), r.s4(), r.s4()
            dx = dm << 16
        elif op == NO_OP:
            continue
        elif op == POST_POST:
            break
        else:
            raise ValueError(f"bad GF opcode {op} in postamble")
        widths[c] = (w, dx)

    font = GFFont(comment, design_size, hppp, vppp)
    for ch in chars:
        ch.tfm_width, ch.dx = widths.get(ch.code % 256, (0, 0))
        font.chars[ch.code] = ch
    return font
