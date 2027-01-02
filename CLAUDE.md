# Computer Postmodern: instructions for Claude

## Plots

Every new matplotlib plot in this project uses the drafting style, without
being asked. Don't restyle existing plots unless Jon asks.

The look: a vintage technical drawing, with ink on paper, a fine graph grid
and red dimension marks.

### Setup

All plotting code imports the shared setup. Don't import pyplot directly, and
don't recreate the style from scratch:

```python
from tools.plot.style import plt, d
```

- `tools/plot/drafting.mplstyle`: colors, grid, ticks, line styles.
- `tools/plot/drafting.py` (`d`): `dimension()`, `balloon()`, `title_block()`, `border()`.
- `tools/plot/style.py`: adds the font, applies the style sheet. Its paths
  work from any folder.
- Font: B612 Mono, at `tools/plot/fonts/B612Mono-Regular.ttf`. If it is
  missing, the setup falls back to DejaVu Sans Mono with a warning: tell Jon
  (the font is free on Google Fonts).

### Rules

- Three inks only, on paper `#F4F1EA`:
  - Black `#2B2A28`: main data, titles, legend text
  - Gray `#B9B08F`: grid, borders, ticks, axis labels, secondary data
  - Red `#D63A26`: annotations only, never a data series
- No other colors, tints or gradients. Tell series apart by black/gray and
  solid/dashed. Beyond 4 series, label lines directly or split the chart.
- Bars and areas: paper fill, black outline, `"////"` hatching. No solid fills.
- Titles: upright (never italic), left-aligned, uppercase, numbered:
  `"FIG. 1  STEP RESPONSE"`.
- Axis labels: uppercase, units in brackets: `"TIME [s]"`.
- Thin lines, inward ticks, no legend frame, no shadows or rounded boxes.
- On categorical axes, turn off that axis's grid with `which="both"`.
- Use `dimension()` for intervals and differences, and `balloon()` for points
  of interest. Only annotate what matters, with values computed from the data.
- Use `title_block()` and `border()` on standalone figures, not small inline
  charts. Leave room at the bottom for the title block.
- Heatmaps are the one exception to "no gradients": use a paper-to-black
  colormap.
- Render each plot, look at the image, and fix overlapping text or
  annotations before showing Jon.
