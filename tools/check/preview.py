"""Contact sheet of a GF font as a PNG, for looking at reference bitmaps.

    python -m tools.check.preview reference/cmr10/cmr10.gf out.png [--scale 4]
"""

from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

import numpy as np

from tools.check.gf import GFFont, read_gf


def write_png(path: Path, gray: np.ndarray) -> None:
    """Write an 8-bit grayscale image (rows top to bottom)."""
    h, w = gray.shape
    raw = b"".join(b"\x00" + gray[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    Path(path).write_bytes(png)


def contact_sheet(font: GFFont, codes: list[int], cols: int = 16, scale: int = 4) -> np.ndarray:
    """Grid of glyphs on a shared baseline per row, downsampled by `scale`."""
    chars = [font.chars[c] for c in codes if c in font.chars]
    top = max(c.max_n + 1 for c in chars)
    bot = min(c.min_n for c in chars)
    cell_w = max(max(c.max_m + 1, c.dx >> 16) - min(c.min_m, 0) for c in chars)
    left = -min(min(c.min_m, 0) for c in chars)
    pad = (top - bot) // 10
    cell_h, cell_w = top - bot + 2 * pad, cell_w + left + 2 * pad
    rows = -(-len(chars) // cols)
    sheet = np.zeros((rows * cell_h, cols * cell_w), dtype=bool)
    for i, c in enumerate(chars):
        r, k = divmod(i, cols)
        y0 = r * cell_h + pad + (top - (c.max_n + 1))
        x0 = k * cell_w + pad + left + c.min_m
        h, w = c.bitmap.shape
        sheet[y0 : y0 + h, x0 : x0 + w] |= c.bitmap
    # area-average downsample, ink black on white
    hs, ws = sheet.shape[0] // scale * scale, sheet.shape[1] // scale * scale
    small = sheet[:hs, :ws].reshape(hs // scale, scale, ws // scale, scale).mean(axis=(1, 3))
    return (255 * (1 - small)).round()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("gf", type=Path)
    ap.add_argument("png", type=Path)
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--chars", default="", help="characters to show (default: all)")
    args = ap.parse_args()
    font = read_gf(args.gf)
    codes = [ord(c) for c in args.chars] if args.chars else sorted(font.chars)
    write_png(args.png, contact_sheet(font, codes, scale=args.scale))


if __name__ == "__main__":
    main()
