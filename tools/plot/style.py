"""The one plotting setup: every script that draws a new figure imports from here.

    from tools.plot.style import plt, d

`plt` is matplotlib.pyplot with `drafting.mplstyle` applied, and `d` is the
drafting module (dimension, balloon, title_block, border). The paths are this
file's own, so it works from any folder. The rules of the style are in
CLAUDE.md.

The font is B612 Mono (free, on Google Fonts). Put B612Mono-Regular.ttf in
tools/plot/fonts/. Without it the text falls back to DejaVu Sans Mono, with a
warning.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

from tools.plot import drafting as d

HERE = Path(__file__).resolve().parent
STYLE = HERE / "drafting.mplstyle"
FONT = HERE / "fonts" / "B612Mono-Regular.ttf"
FALLBACK = "DejaVu Sans Mono"

if not STYLE.exists():
    raise FileNotFoundError(f"the drafting style sheet is missing: {STYLE}")

HAS_FONT = FONT.exists()
if HAS_FONT:
    fm.fontManager.addfont(str(FONT))
plt.style.use(str(STYLE))
if not HAS_FONT:
    warnings.warn(f"B612 Mono is missing ({FONT}); using {FALLBACK}", stacklevel=2)
    plt.rcParams["font.family"] = FALLBACK

__all__ = ["plt", "d", "fm", "HAS_FONT"]
