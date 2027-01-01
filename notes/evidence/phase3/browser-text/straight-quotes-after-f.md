`python -m tools.check.browser_text --closeup --woff2 'build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].woff2'`

# f and ff before typed straight quotes

Font: `ComputerPostmodern[wght,wdth,opsz,slnt].ttf`, sha256 `3f5107fe0d3a4a43eb57a4b20a645fcd4eef0fa36ed68a61a133a9137376f23d` (the picture uses the WOFF2
beside it). uharfbuzz 0.57.0. Picture: `straight-quotes-after-f.png`, the
browser's setting at 96 px per em (1 px = 20.8 units) with TeX's curly
setting beside each word. No kerning was changed for this note.

Font units (2000 per em), from the font's kerns and outlines as HarfBuzz sets
and draws them. `gap` is the least horizontal room, at any height both glyphs
ink, from the rightmost ink of f or ff to the leftmost ink of the quote
(negative: they overlap by that much side by side). `nearest` is the shortest
distance between the two inks in any direction (0: they touch or cross).
The curly columns are the same word with TeX's quotes.

| font | word | pair | kern | gap | nearest | curly pair | kern | gap | nearest |
|---|---|---|---|---|---|---|---|---|---|
| cmr10 | `Chief's` | f quotesingle | +0 | +88.8 | 88.2 | f quoteright | +156 | +226.4 | 226.2 |
| cmr10 | `"off"` | f_f quotedbl | +0 | +155.7 | 154.8 | f_f quotedblright | +0 | -23.6 | 0.0 |
| cmr10 | `staff's` | f_f quotesingle | +0 | +99.8 | 99.2 | f_f quoteright | +156 | +237.4 | 237.2 |
| cmr10 | `"if"` | f quotedbl | +0 | +144.7 | 143.8 | f quotedblright | +0 | -34.6 | 0.0 |
| cmbx12 | `Chief's` | f quotesingle | +0 | +43.3 | 42.9 | f quoteright | +205 | +217.0 | 216.9 |
| cmbx12 | `"off"` | f_f quotedbl | +0 | +123.4 | 122.0 | f_f quotedblright | +0 | -64.3 | 0.0 |
| cmbx12 | `staff's` | f_f quotesingle | +0 | +61.0 | 60.4 | f_f quoteright | +205 | +234.7 | 234.6 |
| cmbx12 | `"if"` | f quotedbl | +0 | +105.7 | 104.5 | f quotedblright | +0 | -81.9 | 0.0 |
| cmsl10 | `Chief's` | f quotesingle | +0 | +88.5 | 88.4 | f quoteright | +156 | +225.6 | 225.3 |
| cmsl10 | `"off"` | f_f quotedbl | +0 | +156.0 | 155.8 | f_f quotedblright | +0 | -23.8 | 0.0 |
| cmsl10 | `staff's` | f_f quotesingle | +0 | +100.0 | 99.9 | f_f quoteright | +156 | +237.2 | 236.8 |
| cmsl10 | `"if"` | f quotedbl | +0 | +144.5 | 144.3 | f quotedblright | +0 | -35.4 | 0.0 |
| cmbxsl10 | `Chief's` | f quotesingle | +0 | +29.1 | 29.1 | f quoteright | +218 | +209.8 | 208.9 |
| cmbxsl10 | `"off"` | f_f quotedbl | +0 | +115.2 | 115.2 | f_f quotedblright | +0 | -73.3 | 0.0 |
| cmbxsl10 | `staff's` | f_f quotesingle | +0 | +51.2 | 51.2 | f_f quoteright | +218 | +231.7 | 230.8 |
| cmbxsl10 | `"if"` | f quotedbl | +0 | +93.1 | 93.1 | f quotedblright | +0 | -95.1 | 0.0 |
