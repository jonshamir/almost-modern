`python -m tools.check.shaping --ttf 'build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].ttf'`

# HarfBuzz's setting of English text against TeX's

Font: `ComputerPostmodern[wght,wdth,opsz,slnt].ttf`, sha256 `3f5107fe0d3a4a43eb57a4b20a645fcd4eef0fa36ed68a61a133a9137376f23d`. uharfbuzz 0.57.0.

Each line below, shaped by HarfBuzz with its default features at each anchor,
against TeX's lig/kern program on Knuth's TFM of that anchor: glyph by glyph,
the name and the advance (round(width) + round(kern to the next glyph)).
The worst word is the largest |sum of our advances - sum of TeX's unrounded|
over words, against its bound, 0.5 x the widths and kerns it adds up.

- The office staff fled; fifty affluent firms shuffled off the cliff.
- AWAY TO VALLEY: Tokyo, Wavy Yachts, Paris. Toy boats? Fly!
- “Chief’s” offer (off) [if] was half-baked—pages 12–19.

A mismatch is labeled `known (normalization, Task 2)` when it is only an advance that
`tools.check.shaper_rounding` lists at that anchor with the cause
normalization (Jon's decision (a)); `tie` when shaper_rounding puts it down
to a half-unit tie (not covered by (a)); else `other`. The check exits 1 on
any mismatch not labeled known.

| anchor | glyphs | mismatches | worst word | bound |
|---|---|---|---|---|
| cmr5 | 179 | 0 | 2.095 | 4.000 |
| cmr6 | 165 | 0 | 2.526 | 3.500 |
| cmr7 | 165 | 0 | 2.509 | 4.000 |
| cmr8 | 165 | 0 | 2.137 | 3.000 |
| cmr9 | 165 | 0 | 1.571 | 4.000 |
| cmr10 | 165 | 0 | 1.765 | 2.500 |
| cmr12 | 165 | 0 | 2.201 | 5.000 |
| cmr17 | 165 | 0 | 1.932 | 4.000 |
| cmb10 | 165 | 0 | 1.765 | 2.500 |
| cmbx5 | 165 | 0 | 1.804 | 3.000 |
| cmbx6 | 165 | 0 | 1.593 | 3.500 |
| cmbx7 | 165 | 0 | 2.705 | 3.500 |
| cmbx8 | 165 | 2 | 1.893 | 2.500 |
| cmbx9 | 165 | 0 | 1.996 | 3.000 |
| cmbx10 | 165 | 0 | 1.046 | 5.000 |
| cmbx12 | 165 | 0 | 3.506 | 8.500 |
| cmsl8 | 165 | 0 | 2.137 | 3.000 |
| cmsl9 | 165 | 0 | 1.571 | 4.000 |
| cmsl10 | 165 | 0 | 1.765 | 2.500 |
| cmsl12 | 165 | 0 | 2.201 | 5.000 |
| cmbxsl10 | 165 | 0 | 1.046 | 5.000 |

2 mismatches, 0 not known: exit 0.

## The mismatches

| mismatch | cause |
|---|---|
| cmbx8 line 3 word 1 '“Chief’s”' glyph 2 C: 1768 units, TeX's 1769 (1769.459) | known (normalization, Task 2) |
| cmbx8 line 3 word 5 'was' glyph 1 w: 1700 units, TeX's 1701 (1701.401) | known (normalization, Task 2) |

## Every kern pair

Every kern pair of Knuth's TFM that the font maps, at each anchor: HarfBuzz's
kern (the first glyph's advance in the pair, less its advance alone) against
round(TFM kern). The advances above do not enter it, so no pair is exempt.

3749 pairs checked at 21 anchors, 0 differ: exit 0.
