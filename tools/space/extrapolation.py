"""Specimens of the roman past its axis ranges, for choosing the ranges by eye.

    python -m tools.space.extrapolation

Every line is generated directly at its location and filled by non-zero
winding, glyphs set by their advances (no kerning). Writes PNGs to
notes/evidence/phase2/extrapolation/ and prints the locations that failed and
the negatives the engine could not apply.
"""

from __future__ import annotations

import math
import os
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from itertools import product

import numpy as np
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

from tools.check.make_reference import ROOT
from tools.check.raster import UPM, winding
from tools.geom.engine import build_outline
from tools.space.axes import ANCHORS, AXES, SLNT_SL, Location, params_at
from tools.space.generate import chars_at

OUT = ROOT / "notes" / "evidence" / "phase2" / "extrapolation"
TEXT = "Hamburgefonstiv 1234"
SS = 3  # supersampling per pixel side
MARGIN = 30
GREY, RED, ORANGE, BLUE = (105, 105, 105), (200, 35, 25), (176, 92, 0), (30, 85, 175)
FONT = font_manager.findfont("DejaVu Sans")

failures: dict[Location, str] = {}
unresolved: dict[Location, list[str]] = {}


@cache
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def describe(loc: Location) -> str:
    return (f"wght {loc.wght:g}   wdth {loc.wdth:g}   opsz {loc.opsz:g}   "
            f"slnt {round(loc.slnt, 2):g}")  # fmt: skip


def status(loc: Location) -> tuple[str, str, tuple]:
    """(anchor name, outside-the-axes note, label colour)."""
    near = [
        name for name, a in ANCHORS.items()
        if all(math.isclose(getattr(a, k), getattr(loc, k), abs_tol=0.01) for k in AXES)
    ]  # fmt: skip
    out = [
        k for k, (lo, hi) in AXES.items()
        if not lo - 0.01 <= getattr(loc, k) <= hi + 0.01
    ]
    anchor = f"= {near[0]}" if near else ""
    note = f"extrapolated ({', '.join(out)})" if out else ""
    return anchor, note, ORANGE if out else BLUE if near else GREY


Setting = tuple[list[np.ndarray], float, list[str]]
settings: dict[Location, Setting | str] = {}  # or why the location failed


def build(loc: Location) -> tuple[Location, Setting | str]:
    """One location's line, or the reason it fails."""
    try:
        return loc, set_line(loc)
    except Exception as e:  # any failure is a result to show
        return loc, reason(e, loc)


def setting(loc: Location) -> tuple[list[np.ndarray], float]:
    """The line's contours and advance, in font units."""
    if loc not in settings:
        settings[loc] = build(loc)[1]
    result = settings[loc]
    if isinstance(result, str):
        failures[loc] = result
        raise GenerationError(result)
    polys, x, bad = result
    if bad:
        unresolved[loc] = bad
    return polys, x


def set_line(loc: Location) -> Setting:
    chars = chars_at(loc)
    # the interword space, 6u (cmr10: 1/3 em)
    space = 6 * params_at(loc).values["u#"] / loc.opsz * UPM
    polys, x, bad = [], 0.0, []
    for c in TEXT:
        if c == " ":
            x += space
            continue
        out = build_outline(chars[ord(c)])
        polys += [p + [x, 0] for p in out.polygons(24)]
        bad += [f"{c}: {reason}" for _, _, reason in out.unresolved]
        x += out.advance
    return polys, x, bad


def reason(e: Exception, loc: Location) -> str:
    text = str(e).removeprefix(f"{loc}: ").strip()
    first = text.splitlines()[0] if text else ""
    return f"{type(e).__name__}: {first}"


def label(loc: Location, width: int) -> Image.Image:
    anchor, note, colour = status(loc)
    img = Image.new("RGB", (width, 30), "white")
    d = ImageDraw.Draw(img)
    text = "    ".join(t for t in (describe(loc), anchor, note) if t)
    d.text((MARGIN, 4), text, font=font(19), fill=colour)
    d.line((MARGIN, 0, width - MARGIN, 0), fill=(222, 222, 222))
    return img


def line(loc: Location, em: float, width: int) -> Image.Image:
    """The label and the specimen at `em` pixels per em."""
    try:
        polys, advance = setting(loc)
    except GenerationError:  # recorded by setting()
        img = Image.new("RGB", (width, max(int(0.8 * em), 40)), "white")
        ImageDraw.Draw(img).text(
            (MARGIN, 8), f"fails: {failures[loc][:150]}", font=font(19), fill=RED
        )
        return stack([label(loc, width), img])
    res = em / UPM * SS
    ys = np.concatenate([p[:, 1] for p in polys])
    xs = np.concatenate([p[:, 0] for p in polys])
    y0 = math.floor(min(ys.min() * res, -0.27 * em * SS) / SS) - 4
    y1 = math.ceil(max(ys.max() * res, 0.77 * em * SS) / SS) + 4
    x0 = min(math.floor(xs.min() * res / SS) - 2, 0) - MARGIN
    w, h = width, y1 - y0
    box = (x0 * SS, y0 * SS, (x0 + w) * SS, y1 * SS)
    ink = winding(polys, res, box) != 0
    cover = ink.reshape(h, SS, w, SS).mean(axis=(1, 3))
    img = Image.fromarray((255 * (1 - cover)).round().astype(np.uint8)).convert("RGB")
    if max(advance, xs.max()) * res / SS - x0 > w:
        ImageDraw.Draw(img).text((w - 100, 2), "clipped", font=font(19), fill=RED)
    return stack([label(loc, width), img])


def stack(parts: list[Image.Image]) -> Image.Image:
    img = Image.new("RGB", (max(p.width for p in parts), sum(p.height for p in parts)), "white")
    y = 0
    for p in parts:
        img.paste(p, (0, y))
        y += p.height
    return img


def header(text: str, width: int) -> Image.Image:
    img = Image.new("RGB", (width, 56), (240, 240, 240))
    ImageDraw.Draw(img).text((MARGIN, 14), text, font=font(24), fill="black")
    return img


def fit(locs: list[Location], most: float, width: int) -> float:
    """The largest em up to `most` at which every line fits `width`."""
    spans = []
    for loc in locs:
        try:
            polys, advance = setting(loc)
        except GenerationError:  # line() draws it
            continue
        xs = np.concatenate([p[:, 0] for p in polys])
        spans.append((max(advance, xs.max()) - min(xs.min(), 0)) / UPM)
    return min(most, (width - 2 * MARGIN - 10) / max(spans, default=1))


def figure(name: str, blocks: list[tuple[str, list[Location]]], width: int = 1600):
    em = fit([loc for _, locs in blocks for loc in locs], 170, width)
    parts = []
    for title, locs in blocks:
        parts.append(header(title, width))
        parts += [line(loc, em, width) for loc in locs]
    save(name, parts)


def save(name: str, parts: list[Image.Image]):
    stack(parts).save(OUT / name, optimize=True)
    print("wrote", OUT / name)


def optical_size(rows: dict[int, list[Location]], width: int = 1600):
    em = fit(rows[400] + rows[700], 170, width)
    parts = []
    for w, locs in rows.items():
        parts.append(header(f"wght {w}: every size drawn at the same em (design)", width))
        parts += [line(loc, em, width) for loc in locs]
    # px per pt: the largest size at most as big as above
    k = min(fit([loc], math.inf, width) / loc.opsz for locs in rows.values() for loc in locs)
    for w, locs in rows.items():
        parts.append(header(f"wght {w}: em proportional to opsz, {k:.2f} px per pt (size)", width))
        parts += [line(loc, k * loc.opsz, width) for loc in locs]
    save("optical-size.png", parts)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    weights = (250, 300, 350, 400, 500, 600, 700, 800, 900, 1000)
    widths = (80, 90, 100, 115, 125, 135)
    sizes = (4, 5, 8, 10, 12, 17.28, 24, 36)
    slants = (0, SLNT_SL, -12, -math.degrees(math.atan(1 / 4)), -18)
    weight = [("Weight at opsz 10, wdth 100", [Location(w, 100, 10, 0) for w in weights])]
    width = [
        (f"Width at opsz 10, wght {w}", [Location(w, d, 10, 0) for d in widths])
        for w in (400, 700)
    ]
    optical = {w: [Location(w, 100, s, 0) for s in sizes] for w in (400, 700)}
    slant = [("Slant at wght 400, opsz 10", [Location(400, 100, 10, s) for s in slants])]
    corners = [
        (f"Corners: opsz {s}, slnt 0",
         [Location(w, d, s, 0) for w, d in product((300, 900), (90, 125))])
        for s in (5, 24)
    ]  # fmt: skip
    every = dict.fromkeys(
        loc for blocks in (weight, width, slant, corners) for _, locs in blocks for loc in locs
    )
    every.update(dict.fromkeys(optical[400] + optical[700]))
    # a location takes about half a minute in the engine
    with ProcessPoolExecutor(max(os.cpu_count() - 4, 1)) as pool:
        for loc, result in pool.map(build, every):
            settings[loc] = result
            print("built", describe(loc), flush=True)

    figure("weight.png", weight)
    figure("width.png", width)
    optical_size(optical)
    figure("slant.png", slant)
    figure("corners.png", corners)
    print(f"\n{len(failures)} failed locations")
    for loc, why in failures.items():
        print(" ", describe(loc), "-", why)
    print(f"{len(unresolved)} locations with unapplied negatives")
    for loc, bad in unresolved.items():
        print(" ", describe(loc), "-", "; ".join(bad))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
