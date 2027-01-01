`python -m tools.check.browser_text --closeup --woff2 'build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].woff2'`

# f and ff before typed straight quotes

Font: `ComputerPostmodern[wght,wdth,opsz,slnt].ttf`, sha256 `3f5107fe0d3a4a43eb57a4b20a645fcd4eef0fa36ed68a61a133a9137376f23d` (measured). The picture,
`straight-quotes-after-f.png`, uses the WOFF2 beside it, sha256 `e6494bb3c7a47fb140df8c92b71261e4b3278c2a1c632334e49655d49d98235a`.
uharfbuzz 0.57.0. It shows the browser's setting at 96 px per em
(1 px = 20.8 units) with TeX's curly setting beside each word, at
cmr10, cmb10, cmbx12, cmsl10, cmbxsl10. No kerning was changed for this note.

Font units (2000 per em), from the font's kerns and outlines as HarfBuzz sets
and draws them. `gap` is the least horizontal room, at any height both glyphs
ink, from the rightmost ink of f or ff to the leftmost ink of the quote
(negative: they overlap by that much side by side). `nearest` is the shortest
distance between the two inks in any direction. **CROSS**: the two inks touch
or cross. **OVERHANG**: a negative gap, the inks still clear of each other.

The curly columns are the same word with TeX's quotes: Knuth's setting, his
kerns included (the font's kerns are his at every anchor, `shaping.md`),
measured on the same outlines of this font, not on Knuth's bitmaps. cmr5 has
no ff ligature, so the pair there is the second f of "off" and "staff".

Straight quotes overlapping f or ff: `Chief's` at cmb10 -26.2; `staff's` at cmb10 -3.3.

Curly quotes (TeX's setting) overlapping f or ff: `“if”` at cmr7 -1.4, cmr8 -35.2, cmr9 -35.6, cmr10 -34.6, cmr12 -21.4, cmr17 -24.0, cmb10 -117.9, cmbx5 -41.8, cmbx6 -71.7, cmbx7 -92.7, cmbx8 -106.3, cmbx9 -100.2, cmbx10 -95.3, cmbx12 -81.9, cmsl8 -35.5, cmsl9 -36.0, cmsl10 -35.4, cmsl12 -21.6, cmbxsl10 -95.1; `“off”` at cmr8 -20.9, cmr9 -22.6, cmr10 -23.6, cmr12 -12.4, cmr17 -17.4, cmb10 -94.9, cmbx5 -8.5, cmbx6 -41.2, cmbx7 -65.9, cmbx8 -81.3, cmbx9 -75.6, cmbx10 -72.9, cmbx12 -64.3, cmsl8 -20.9, cmsl9 -23.8, cmsl10 -23.8, cmsl12 -12.0, cmbxsl10 -73.3.

Tightest straight-quote gap: -26.2, `Chief's` at cmb10.

| anchor | word | straight pair | kern | gap | nearest | overlap | curly pair | kern | gap | nearest | overlap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cmr5 | `Chief's` | f quotesingle | +0 | +241.5 | 239.7 |  | f quoteright | +0 | +221.3 | 221.2 |  |
| cmr5 | `"off"` | f quotedbl | +0 | +311.5 | 309.2 |  | f quotedblright | +0 | +79.3 | 79.2 |  |
| cmr5 | `staff's` | f quotesingle | +0 | +241.5 | 239.7 |  | f quoteright | +0 | +221.3 | 221.2 |  |
| cmr5 | `"if"` | f quotedbl | +0 | +311.5 | 309.2 |  | f quotedblright | +0 | +79.3 | 79.2 |  |
| cmr6 | `Chief's` | f quotesingle | +0 | +181.1 | 180.1 |  | f quoteright | +162 | +316.0 | 316.0 |  |
| cmr6 | `"off"` | f_f quotedbl | +0 | +258.5 | 257.0 |  | f_f quotedblright | +0 | +40.7 | 40.7 |  |
| cmr6 | `staff's` | f_f quotesingle | +0 | +194.5 | 193.4 |  | f_f quoteright | +162 | +329.4 | 329.4 |  |
| cmr6 | `"if"` | f quotedbl | +0 | +245.0 | 243.6 |  | f quotedblright | +0 | +27.3 | 27.3 |  |
| cmr7 | `Chief's` | f quotesingle | +0 | +141.7 | 140.8 |  | f quoteright | +160 | +277.1 | 277.0 |  |
| cmr7 | `"off"` | f_f quotedbl | +0 | +218.3 | 217.0 |  | f_f quotedblright | +0 | +13.4 | 13.4 |  |
| cmr7 | `staff's` | f_f quotesingle | +0 | +156.5 | 155.5 |  | f_f quoteright | +160 | +291.9 | 291.8 |  |
| cmr7 | `"if"` | f quotedbl | +0 | +203.5 | 202.3 |  | f quotedblright | +0 | -1.4 | 0.0 | **CROSS** |
| cmr8 | `Chief's` | f quotesingle | +0 | +99.7 | 99.1 |  | f quoteright | +158 | +236.1 | 235.9 |  |
| cmr8 | `"off"` | f_f quotedbl | +0 | +172.7 | 171.7 |  | f_f quotedblright | +0 | -20.9 | 0.0 | **CROSS** |
| cmr8 | `staff's` | f_f quotesingle | +0 | +114.0 | 113.3 |  | f_f quoteright | +158 | +250.3 | 250.2 |  |
| cmr8 | `"if"` | f quotedbl | +0 | +158.4 | 157.5 |  | f quotedblright | +0 | -35.2 | 0.0 | **CROSS** |
| cmr9 | `Chief's` | f quotesingle | +0 | +92.5 | 92.0 |  | f quoteright | +157 | +229.4 | 229.2 |  |
| cmr9 | `"off"` | f_f quotedbl | +0 | +162.5 | 161.5 |  | f_f quotedblright | +0 | -22.6 | 0.0 | **CROSS** |
| cmr9 | `staff's` | f_f quotesingle | +0 | +105.5 | 104.8 |  | f_f quoteright | +157 | +242.4 | 242.2 |  |
| cmr9 | `"if"` | f quotedbl | +0 | +149.5 | 148.6 |  | f quotedblright | +0 | -35.6 | 0.0 | **CROSS** |
| cmr10 | `Chief's` | f quotesingle | +0 | +88.8 | 88.2 |  | f quoteright | +156 | +226.4 | 226.2 |  |
| cmr10 | `"off"` | f_f quotedbl | +0 | +155.7 | 154.8 |  | f_f quotedblright | +0 | -23.6 | 0.0 | **CROSS** |
| cmr10 | `staff's` | f_f quotesingle | +0 | +99.8 | 99.2 |  | f_f quoteright | +156 | +237.4 | 237.2 |  |
| cmr10 | `"if"` | f quotedbl | +0 | +144.7 | 143.8 |  | f quotedblright | +0 | -34.6 | 0.0 | **CROSS** |
| cmr12 | `Chief's` | f quotesingle | +0 | +106.2 | 105.7 |  | f quoteright | +139 | +227.6 | 227.3 |  |
| cmr12 | `"off"` | f_f quotedbl | +0 | +169.3 | 168.4 |  | f_f quotedblright | +0 | -12.4 | 0.0 | **CROSS** |
| cmr12 | `staff's` | f_f quotesingle | +0 | +115.2 | 114.7 |  | f_f quoteright | +139 | +236.6 | 236.3 |  |
| cmr12 | `"if"` | f quotedbl | +0 | +160.3 | 159.5 |  | f quotedblright | +0 | -21.4 | 0.0 | **CROSS** |
| cmr17 | `Chief's` | f quotesingle | +0 | +105.6 | 105.2 |  | f quoteright | +119 | +211.8 | 211.1 |  |
| cmr17 | `"off"` | f_f quotedbl | +0 | +164.0 | 163.4 |  | f_f quotedblright | +0 | -17.4 | 0.0 | **CROSS** |
| cmr17 | `staff's` | f_f quotesingle | +0 | +112.2 | 111.7 |  | f_f quoteright | +119 | +218.4 | 217.7 |  |
| cmr17 | `"if"` | f quotedbl | +0 | +157.4 | 156.9 |  | f quotedblright | +0 | -24.0 | 0.0 | **CROSS** |
| cmb10 | `Chief's` | f quotesingle | +0 | -26.2 | 0.0 | **CROSS** | f quoteright | +222 | +159.1 | 159.1 |  |
| cmb10 | `"off"` | f_f quotedbl | +0 | +51.7 | 51.0 |  | f_f quotedblright | +0 | -94.9 | 0.0 | **CROSS** |
| cmb10 | `staff's` | f_f quotesingle | +0 | -3.3 | 0.0 | **CROSS** | f_f quoteright | +222 | +182.1 | 182.1 |  |
| cmb10 | `"if"` | f quotedbl | +0 | +28.8 | 28.4 |  | f quotedblright | +0 | -117.9 | 0.0 | **CROSS** |
| cmbx5 | `Chief's` | f quotesingle | +0 | +119.9 | 118.1 |  | f quoteright | +260 | +351.6 | 351.6 |  |
| cmbx5 | `"off"` | f_f quotedbl | +0 | +233.8 | 230.6 |  | f_f quotedblright | +0 | -8.5 | 0.0 | **CROSS** |
| cmbx5 | `staff's` | f_f quotesingle | +0 | +153.2 | 150.9 |  | f_f quoteright | +260 | +384.9 | 384.9 |  |
| cmbx5 | `"if"` | f quotedbl | +0 | +200.5 | 197.6 |  | f quotedblright | +0 | -41.8 | 0.0 | **CROSS** |
| cmbx6 | `Chief's` | f quotesingle | +0 | +75.6 | 74.5 |  | f quoteright | +250 | +296.6 | 296.5 |  |
| cmbx6 | `"off"` | f_f quotedbl | +0 | +181.1 | 178.6 |  | f_f quotedblright | +0 | -41.2 | 0.0 | **CROSS** |
| cmbx6 | `staff's` | f_f quotesingle | +0 | +106.0 | 104.4 |  | f_f quoteright | +250 | +327.1 | 327.0 |  |
| cmbx6 | `"if"` | f quotedbl | +0 | +150.7 | 148.5 |  | f quotedblright | +0 | -71.7 | 0.0 | **CROSS** |
| cmbx7 | `Chief's` | f quotesingle | +0 | +44.1 | 43.4 |  | f quoteright | +242 | +256.4 | 256.4 |  |
| cmbx7 | `"off"` | f_f quotedbl | +0 | +142.5 | 140.4 |  | f_f quotedblright | +0 | -65.9 | 0.0 | **CROSS** |
| cmbx7 | `staff's` | f_f quotesingle | +0 | +70.9 | 69.8 |  | f_f quoteright | +242 | +283.2 | 283.1 |  |
| cmbx7 | `"if"` | f quotedbl | +0 | +115.7 | 114.0 |  | f quotedblright | +0 | -92.7 | 0.0 | **CROSS** |
| cmbx8 | `Chief's` | f quotesingle | +0 | +22.2 | 21.8 |  | f quoteright | +237 | +229.2 | 229.2 |  |
| cmbx8 | `"off"` | f_f quotedbl | +0 | +115.3 | 113.7 |  | f_f quotedblright | +0 | -81.3 | 0.0 | **CROSS** |
| cmbx8 | `staff's` | f_f quotesingle | +0 | +47.2 | 46.5 |  | f_f quoteright | +237 | +254.2 | 254.2 |  |
| cmbx8 | `"if"` | f quotedbl | +0 | +90.3 | 89.0 |  | f quotedblright | +0 | -106.3 | 0.0 | **CROSS** |
| cmbx9 | `Chief's` | f quotesingle | +0 | +25.7 | 25.3 |  | f quoteright | +226 | +218.0 | 218.0 |  |
| cmbx9 | `"off"` | f_f quotedbl | +0 | +116.1 | 114.6 |  | f_f quotedblright | +0 | -75.6 | 0.0 | **CROSS** |
| cmbx9 | `staff's` | f_f quotesingle | +0 | +50.1 | 49.5 |  | f_f quoteright | +226 | +242.6 | 242.5 |  |
| cmbx9 | `"if"` | f quotedbl | +0 | +91.6 | 90.5 |  | f quotedblright | +0 | -100.2 | 0.0 | **CROSS** |
| cmbx10 | `Chief's` | f quotesingle | +0 | +28.5 | 28.2 |  | f quoteright | +218 | +209.8 | 209.8 |  |
| cmbx10 | `"off"` | f_f quotedbl | +0 | +114.3 | 112.8 |  | f_f quotedblright | +0 | -72.9 | 0.0 | **CROSS** |
| cmbx10 | `staff's` | f_f quotesingle | +0 | +50.9 | 50.3 |  | f_f quoteright | +218 | +232.2 | 232.2 |  |
| cmbx10 | `"if"` | f quotedbl | +0 | +91.9 | 90.7 |  | f quotedblright | +0 | -95.3 | 0.0 | **CROSS** |
| cmbx12 | `Chief's` | f quotesingle | +0 | +43.3 | 42.9 |  | f quoteright | +205 | +217.0 | 216.9 |  |
| cmbx12 | `"off"` | f_f quotedbl | +0 | +123.4 | 122.0 |  | f_f quotedblright | +0 | -64.3 | 0.0 | **CROSS** |
| cmbx12 | `staff's` | f_f quotesingle | +0 | +61.0 | 60.4 |  | f_f quoteright | +205 | +234.7 | 234.6 |  |
| cmbx12 | `"if"` | f quotedbl | +0 | +105.7 | 104.5 |  | f quotedblright | +0 | -81.9 | 0.0 | **CROSS** |
| cmsl8 | `Chief's` | f quotesingle | +0 | +100.1 | 99.9 |  | f quoteright | +158 | +236.1 | 235.6 |  |
| cmsl8 | `"off"` | f_f quotedbl | +0 | +173.3 | 173.0 |  | f_f quotedblright | +0 | -20.9 | 0.0 | **CROSS** |
| cmsl8 | `staff's` | f_f quotesingle | +0 | +114.6 | 114.4 |  | f_f quoteright | +158 | +250.6 | 250.1 |  |
| cmsl8 | `"if"` | f quotedbl | +0 | +158.8 | 158.5 |  | f quotedblright | +0 | -35.5 | 0.0 | **CROSS** |
| cmsl9 | `Chief's` | f quotesingle | +0 | +92.9 | 92.7 |  | f quoteright | +157 | +230.0 | 229.6 |  |
| cmsl9 | `"off"` | f_f quotedbl | +0 | +162.1 | 161.8 |  | f_f quotedblright | +0 | -23.8 | 0.0 | **CROSS** |
| cmsl9 | `staff's` | f_f quotesingle | +0 | +105.1 | 104.9 |  | f_f quoteright | +157 | +242.2 | 241.8 |  |
| cmsl9 | `"if"` | f quotedbl | +0 | +149.9 | 149.6 |  | f quotedblright | +0 | -36.0 | 0.0 | **CROSS** |
| cmsl10 | `Chief's` | f quotesingle | +0 | +88.5 | 88.4 |  | f quoteright | +156 | +225.6 | 225.3 |  |
| cmsl10 | `"off"` | f_f quotedbl | +0 | +156.0 | 155.8 |  | f_f quotedblright | +0 | -23.8 | 0.0 | **CROSS** |
| cmsl10 | `staff's` | f_f quotesingle | +0 | +100.0 | 99.9 |  | f_f quoteright | +156 | +237.2 | 236.8 |  |
| cmsl10 | `"if"` | f quotedbl | +0 | +144.5 | 144.3 |  | f quotedblright | +0 | -35.4 | 0.0 | **CROSS** |
| cmsl12 | `Chief's` | f quotesingle | +0 | +105.2 | 105.0 |  | f quoteright | +139 | +226.5 | 226.2 |  |
| cmsl12 | `"off"` | f_f quotedbl | +0 | +169.6 | 169.2 |  | f_f quotedblright | +0 | -12.0 | 0.0 | **CROSS** |
| cmsl12 | `staff's` | f_f quotesingle | +0 | +114.7 | 114.4 |  | f_f quoteright | +139 | +236.0 | 235.6 |  |
| cmsl12 | `"if"` | f quotedbl | +0 | +160.1 | 159.8 |  | f quotedblright | +0 | -21.6 | 0.0 | **CROSS** |
| cmbxsl10 | `Chief's` | f quotesingle | +0 | +29.1 | 29.1 |  | f quoteright | +218 | +209.8 | 208.9 |  |
| cmbxsl10 | `"off"` | f_f quotedbl | +0 | +115.2 | 115.2 |  | f_f quotedblright | +0 | -73.3 | 0.0 | **CROSS** |
| cmbxsl10 | `staff's` | f_f quotesingle | +0 | +51.2 | 51.2 |  | f_f quoteright | +218 | +231.7 | 230.8 |  |
| cmbxsl10 | `"if"` | f quotedbl | +0 | +93.1 | 93.1 |  | f quotedblright | +0 | -95.1 | 0.0 | **CROSS** |
