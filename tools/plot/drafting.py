"""Technical-drawing annotations for matplotlib. Use with drafting.mplstyle."""
from matplotlib.patches import Rectangle

RED, INK, GRAY, PAPER = "#D63A26", "#2B2A28", "#B9B08F", "#F4F1EA"


def dimension(ax, start, end, at, text, axis="x", color=RED):
    """Dimension line from start to end, drawn at y=at (axis='x') or x=at (axis='y')."""
    pt = (lambda v: (v, at)) if axis == "x" else (lambda v: (at, v))
    ax.annotate("", pt(end), pt(start), zorder=5,
                arrowprops=dict(arrowstyle="|-|,widthA=.45,widthB=.45", color=color,
                                lw=.8, shrinkA=0, shrinkB=0))
    ax.annotate("", pt(end), pt(start), zorder=5,
                arrowprops=dict(arrowstyle="<|-|>,head_width=.18,head_length=.45",
                                color=color, lw=.8, shrinkA=0, shrinkB=0))
    ax.text(*pt((start + end) / 2), text, color=color, ha="center", va="center",
            rotation=0 if axis == "x" else 90, zorder=6,
            bbox=dict(fc=PAPER, ec="none", pad=2))


def balloon(ax, xy, text, offset=(0, 32), filled=False, color=RED):
    """Circled label with a leader line to xy. Offset is in points."""
    ax.annotate(text, xy, offset, textcoords="offset points", ha="center", va="center",
                color=PAPER if filled else color, zorder=7,
                bbox=dict(boxstyle="circle,pad=.35", fc=color if filled else PAPER,
                          ec=color, lw=.8),
                arrowprops=dict(arrowstyle="-|>,head_width=.15,head_length=.35",
                                color=color, lw=.8, shrinkA=0, shrinkB=2))


def title_block(fig, title, fields, rect=(.56, .03, .41, .13)):
    """Ruled title block, lower right. fields: {'SCALE': '1:1', ...}"""
    x, y, w, h = rect
    kw = dict(transform=fig.transFigure, fc="none", ec=GRAY, lw=.7)
    fig.add_artist(Rectangle((x, y), w, h, **kw))
    fig.add_artist(Rectangle((x, y), w, h / 2, **kw))
    fig.text(x + .012, y + h * .75, title, va="center", size=8)
    cell = w / len(fields)
    for i, (k, v) in enumerate(fields.items()):
        cx = x + i * cell
        if i:
            fig.add_artist(Rectangle((cx, y), 0, h / 2, **kw))
        fig.text(cx + .01, y + h * .37, k, va="center", size=4.5, color=GRAY)
        fig.text(cx + .01, y + h * .15, v, va="center", size=6.5)


def border(fig, inset=.012):
    """Thin sheet border."""
    fig.add_artist(Rectangle((inset, inset), 1 - 2 * inset, 1 - 2 * inset,
                             transform=fig.transFigure, fc="none", ec=GRAY, lw=.7))
