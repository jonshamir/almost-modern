"""Can the sans share the roman's designspace? (notes/phase2-shared-designspace.md)

Runs cmss10 with the roman's switches turned back on, one at a time, and
counts the glyphs whose outline structure still differs from cmr10's.
The drivers are notes/evidence/shared-designspace/cmsx*.mf:

    cmsxa10  cmss10 with serifs:=true
    cmsxb10  also square_dots:=false, hefty:=false
    cmsxc10  also dish#:=1/36pt# (cmr10's dish)

    python -m tools.check.shared_space     # table + specimen
"""

from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.check.gf import read_gf
from tools.check.make_reference import KNUTH, ROOT, run_mf
from tools.check.preview import write_png
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import parse_spy

EVIDENCE = ROOT / "notes" / "evidence" / "shared-designspace"
FONTS = ["cmr10", "cmsxa10", "cmsxb10", "cmsxc10", "cmss10"]
TEXT = "Hamburgefonstiv acefrty 1234 ?!"


def _sources(tmp: Path) -> Path:
    src = tmp / "knuth"
    shutil.copytree(KNUTH, src)
    for f in EVIDENCE.glob("cmsx*.mf"):
        shutil.copy(f, src)
    return src


def signatures(font: str, src: Path, tmp: Path) -> dict[int, tuple[str, tuple]]:
    res = run_mp(font, tmp / font, knuth=src)
    return {c.code: (c.name, build_outline(c).signature()) for c in parse_spy(res.spy.read_text())}


def specimen(src: Path, tmp: Path, path: Path, ppe: int = 300) -> None:
    rows = []
    for font in FONTS:
        gf = read_gf(str(run_mf(font, tmp / f"mf-{font}", ppe=ppe, search=[src]).gf))
        pen, parts = 0, []
        for ch in TEXT:
            if ch == " ":
                pen += ppe // 3
                continue
            g = gf.chars[ord(ch)]
            parts.append((pen, g))
            pen += g.dx >> 16
        top, bot = int(0.87 * ppe), -int(0.3 * ppe)
        img = np.zeros((top - bot, pen + 20), bool)
        for p, g in parts:
            h, w = g.bitmap.shape
            y0, x0 = top - (g.max_n + 1), 10 + p + g.min_m
            img[y0 : y0 + h, x0 : x0 + w] |= g.bitmap
        rows.append(img)
    width = max(r.shape[1] for r in rows)
    img = np.vstack([np.pad(r, ((0, 20), (0, width - r.shape[1]))) for r in rows])
    s = 2
    h, w = img.shape[0] // s * s, img.shape[1] // s * s
    small = img[:h, :w].reshape(h // s, s, w // s, s).mean(axis=(1, 3))
    write_png(path, (255 * (1 - small)).round())


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        src = _sources(tmp)
        with ProcessPoolExecutor() as pool:
            sig = dict(zip(FONTS, pool.map(signatures, FONTS, [src] * len(FONTS), [tmp] * len(FONTS))))
        specimen(src, tmp, EVIDENCE / "sans-with-serifs.png")
    base = sig["cmr10"]
    lines = ["| font | glyphs whose structure differs from cmr10 |", "|---|---:|"]
    for font in FONTS[1:]:
        diff = [c for c in base if c in sig[font] and sig[font][c][1] != base[c][1]]
        lines.append(f"| {font} | {len(diff)} of {len(base)} |")
    (EVIDENCE / "structure.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
