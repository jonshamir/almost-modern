# Almost Modern

A variable-font port of Donald Knuth's Computer Modern, generated from the
original METAFONT programs.

> **Status: planning.** Nothing here is released yet. See [PLAN.md](PLAN.md).

## What it is

Computer Modern is defined by programs and 62 parameters rather than by drawn
outlines. Almost Modern runs those programs at many parameter settings and
packs the results into OpenType variable fonts, so the design's built-in range
(sizes, weights, widths, slant) becomes continuous axes.

The default instance aims to reproduce `cmr10` faithfully. Every Knuth font in
scope is available as a named instance at an exact axis location.

## Planned axes

| Axis | Tag | Based on |
|---|---|---|
| Weight | `wght` | cmr → cmb |
| Width | `wdth` | cmb → cmbx |
| Optical size | `opsz` | cmr5 … cmr17 |
| Slant | `slnt` | cmsl |
| Grade | `GRAD` | METAFONT's `blacker` compensation |
| Contrast | `YOPQ` | hairline parameters |

Planned companions: **Almost Modern Italic** (from cmti), **Almost Modern
Sans** (from cmss) and **Almost Modern Mono** (from cmtt).

## The name

Knuth began the design in 1977, modeled on Monotype Modern 8A, the metal type
of the early printings of *The Art of Computer Programming*. The first
generation of the fonts carried the prefix `am`, for "Almost [Computer]
Modern": they were meant to be final, and turned out not to be. They were
replaced by the `cm` fonts in the mid-1980s, after METAFONT itself was
rewritten.

This project borrows that label for the same reason. It is close to Computer
Modern, and it is deliberately not a drop-in replacement for `cmr10`.

## How it is built

1. Knuth's programs run under MetaPost with an instrumented base that records
   every path, pen and paint operation.
2. Pen strokes are expanded into outlines with a fixed point structure, so
   every parameter setting yields compatible masters.
3. Masters are placed automatically wherever interpolation would otherwise
   drift from direct generation.
4. fontTools compiles the masters into variable TrueType and WOFF2.
5. Each build is checked against METAFONT's own output and TFM metrics.

## Working on it

Needs TeX Live (for `mf`, `mpost`, `tftopl`) and Python 3.11+.

    python3 -m venv .venv
    .venv/bin/pip install "fonttools>=4.50" "numpy>=1.26" "pytest>=8"
    .venv/bin/pytest                                  # tests
    .venv/bin/python -m tools.check.make_reference    # METAFONT ground truth
    .venv/bin/python -m tools.mfrun.spike_report notes/phase0-spike-data.md

Findings so far are in `notes/`.

## Credits

- **Donald E. Knuth** designed Computer Modern and wrote METAFONT. The original
  sources are in the public domain and are included here unmodified in
  `sources/knuth/`.
- **DigitalKhatt CM Text** by Amine Anane is prior art for a variable Computer
  Modern built from the METAFONT programs.

Almost Modern is an independent project. It is not affiliated with or endorsed
by Donald Knuth, Stanford University or the American Mathematical Society.

## License

- Fonts: SIL Open Font License 1.1, no Reserved Font Name. Copyright 2026 The
  Almost Modern Project Authors; see `AUTHORS.txt`.
- Build code: MIT.
- Knuth's sources: public domain; modified copies must be renamed, so all
  changes live in separately named files under `sources/overlay/`.
