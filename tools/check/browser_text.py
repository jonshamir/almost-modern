"""The variable font set by a browser at Knuth's locations, next to TeX's own
setting of the same text (Goal 5, visual).

    python -m tools.check.browser_text [--woff2 PATH] [--out DIR]

writes specimen.html, the TeX PNGs tex-<font>.png and specimen.png (headless
Chrome's picture of the page) into DIR (default
notes/evidence/phase3/browser-text). The font is the committed font's WOFF2
unless --woff2 names another. Exits 2 without a font, 1 without Chrome, if
TeX fails, or if the page's web font does not load in Chrome (a screenshot in
a fallback face is no evidence).

Each block is one of SPECIMEN_FONTS: `TEXT` in the variable font at that
Knuth font's location, with TeX's setting of it in Knuth's font beside it
(under it where the window is too narrow for both). One em is EM_PX CSS px on
both sides.
"""

from __future__ import annotations

import argparse
import html
from html import unescape
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from tools.build.variable import INSTANCE_NAMES, TAGS, VF_NAME, location_text
from tools.check.shaper_rounding import committed_ttf
from tools.check.shaping import OT1, TEXT
from tools.space.axes import ANCHORS
from tools.space.measure import fvar_location
from tools.space.pool import run_parallel

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "browser-text"
SPECIMEN_FONTS = ("cmr5", "cmr10", "cmr17", "cmbx5", "cmbx12", "cmsl10")
# straight quotes: the browser only, TeX's text fonts have none
QUOTES_TEXT = 'Chief\'s office: don\'t say "off" or "if."'
EM_PX = 32  # the em in CSS px; TeX's `at 16pt` at TEX_DPI is the same
TEX_DPI = 144.54  # 2 px per TeX point
LINE_PX = 40  # the lines' pitch on both sides (20pt)
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Computer Postmodern beside TeX</title>
<style>
@font-face {{ font-family: "cpm-specimen"; src: url("{url}") format("woff2"); }}
body {{ margin: 24px; background: white; color: black; font-family: Helvetica, Arial, sans-serif; }}
h2 {{ font-size: 16px; margin: 28px 0 8px; border-top: 1px solid #ccc; padding-top: 8px; }}
p {{ font-size: 14px; max-width: 70em; }}
.pair {{ display: flex; flex-wrap: wrap; align-items: flex-start; column-gap: 48px; row-gap: 12px; }}
.pair span {{ display: block; font-size: 11px; color: #888; }}
.set {{
  font-family: "cpm-specimen"; font-size: {em}px; line-height: {line}px; white-space: nowrap;
  font-optical-sizing: none; font-kerning: normal; font-synthesis: none;
}}
img {{ display: block; }}
</style>
</head>
<body>
<p>In each block: the variable font set by the browser, and TeX's own setting of the same
text in Knuth's font (beside it, or under it in a narrow window). One em is {em} px in both.
Word spaces differ by design: the font's is 1/4 em (500 units), TeX's about 1/3 em (wider
after a sentence). The last line of the browser's setting, with straight quotes, has no TeX
counterpart: TeX's text fonts have none.</p>
{blocks}
</body>
</html>
"""

BLOCK = """<h2>{font}: {style} ({location})</h2>
<div class="pair">
<div><span>browser</span>
<div class="set" style="font-variation-settings: {settings}">
{lines}
</div></div>
<div><span>TeX</span><img src="tex-{font}.png" alt="TeX's setting in {font}"></div>
</div>"""


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def specimen_html(woff2_url: str, fonts: tuple[str, ...] = SPECIMEN_FONTS) -> str:
    """The specimen page, with the font at `woff2_url` and TeX's PNGs beside
    the page."""
    blocks = []
    for font in fonts:
        loc = fvar_location(ANCHORS[font])
        blocks.append(
            BLOCK.format(
                font=font,
                style=INSTANCE_NAMES[font],
                location=location_text(ANCHORS[font]),
                settings=", ".join(f"'{t}' {getattr(loc, t) + 0:.12g}" for t in TAGS),
                lines="\n".join(f"<div>{_escape(t)}</div>" for t in (*TEXT, QUOTES_TEXT)),
            )
        )
    return PAGE.format(url=woff2_url, em=EM_PX, line=LINE_PX, blocks="\n".join(blocks))


def _tex_line(line: str) -> str:
    """`line` with each non-ASCII character as \\char<OT1 code>. A space ends
    the number and is gobbled, so nothing stops a kern; before a word space
    (TeX reads two spaces as one) an empty group ends it."""
    out = ""
    for c, after in zip(line, line[1:] + "\n"):
        out += c if c.isascii() else f"\\char{OT1[c]}" + ("{}" if after == " " else " ")
    return out


def tex_source(font: str) -> str:
    """Plain TeX setting TEXT in `font`, one paragraph per line."""
    body = "\n".join(f"{_tex_line(t)}\\par" for t in TEXT)
    # \raggedright after \x: its word space is .3333em of the current font
    return (
        f"\\nopagenumbers \\parindent=0pt \\hsize=100cm\n"
        f"\\font\\x={font} at {EM_PX // 2}pt\n"
        f"\\x \\raggedright \\baselineskip={LINE_PX // 2}pt\n"
        f"{body}\n\\bye\n"
    )


def _run(cmd: list[str], cwd: Path) -> None:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise RuntimeError(f"{cmd[0]} exited {done.returncode}:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")


def tex_png(font: str, out: Path) -> Path:
    """TeX's setting of TEXT in `font` as a PNG at `out`."""
    out = Path(out).resolve()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        (work / "specimen.tex").write_text(tex_source(font))
        _run(["tex", "-interaction=nonstopmode", "-halt-on-error", "specimen.tex"], work)
        _run(
            ["dvipng", "-D", str(TEX_DPI), "-T", "tight", "-bg", "White", "-o", str(out), "specimen.dvi"],
            work,
        )
    return out


def _chrome() -> str | None:
    if CHROME.exists():
        return str(CHROME)
    return shutil.which("google-chrome") or shutil.which("chromium")


class FontNotLoaded(RuntimeError):
    """A web font of the page did not load in Chrome."""


def screenshot(html: Path, png: Path, width: int = 1600) -> bool:
    """Headless Chrome's picture of the whole page `html`, `width` px wide,
    into `png`. False, saying so, without Chrome. Raises FontNotLoaded, with
    no picture, if any of the page's @font-face fonts did not load."""
    chrome = _chrome()
    if chrome is None:
        print("no Chrome or Chromium: no screenshot", file=sys.stderr)
        return False
    html, png = Path(html).resolve(), Path(png).resolve()

    def run(page: Path, height: int, *extra: str) -> str:
        cmd = [
            chrome,
            "--headless=new",
            "--hide-scrollbars",
            "--allow-file-access-from-files",
            "--virtual-time-budget=10000",
            f"--window-size={width},{height}",
            *extra,
            page.as_uri(),
        ]
        return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120).stdout

    # --screenshot takes the window, so first ask the page how tall it is: a
    # copy of it beside it (same relative URLs) that writes its height down,
    # and each web font's status ("loaded", or "error" for a bad file)
    probe = html.with_name(f".probe-{html.name}")
    probe.write_text(
        html.read_text(encoding="utf-8")
        + "<script>onload = () => document.fonts.ready.then(() => {"
        "document.body.dataset.fonts = [...document.fonts].map(f => f.family + ' ' + f.status).join(';');"
        "document.body.dataset.height = document.documentElement.getBoundingClientRect().height})</script>\n",
        encoding="utf-8",
    )
    try:
        dom = run(probe, 1000, "--dump-dom")
    finally:
        probe.unlink()
    png.unlink(missing_ok=True)
    fonts = re.search(r'data-fonts="([^"]*)"', dom)
    found = re.search(r'data-height="([\d.]+)"', dom)
    if fonts is None or found is None:
        raise RuntimeError(f"Chrome did not give the height and fonts of {html}")
    faces = [f for f in unescape(fonts.group(1)).split(";") if f]
    bad = [f for f in faces if not f.endswith(" loaded")]
    if bad or not faces:
        raise FontNotLoaded(f"the web font did not load in Chrome ({', '.join(bad) or 'no @font-face'}): {html}")
    run(html, int(float(found.group(1))) + 1, f"--screenshot={png}")
    if not png.exists():
        raise RuntimeError(f"Chrome wrote no {png}")
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--woff2", type=Path, help="the variable font (default: the committed font's, under build/place)")
    ap.add_argument("--out", type=Path, default=EVIDENCE, help="where to write (default: %(default)s)")
    args = ap.parse_args(argv)
    woff2 = args.woff2
    if woff2 is None:
        ttf = committed_ttf()
        woff2 = ttf.with_name(f"{VF_NAME}.woff2") if ttf else None
    if woff2 is None or not woff2.is_file():
        what = f"no font at {woff2}" if woff2 else "no committed font"
        print(f"{what}: python -m tools.space.place --build-only, or pass --woff2", file=sys.stderr)
        return 2

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    page = out / "specimen.html"
    page.write_text(specimen_html(quote(os.path.relpath(woff2.resolve(), out))), encoding="utf-8")
    jobs = [(tex_png, (f, out / f"tex-{f}.png"), {}) for f in SPECIMEN_FONTS]
    errors = [f"{f}: {r.error}" for f, r in zip(SPECIMEN_FONTS, run_parallel(jobs)) if not r.ok]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    try:
        if not screenshot(page, out / "specimen.png"):
            return 1
    except FontNotLoaded as e:
        print(e, file=sys.stderr)
        return 1
    print(f"wrote {page} and {out / 'specimen.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
