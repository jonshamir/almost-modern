`python -m tools.check.shaper_rounding --ttf build/place/committed-font/ComputerPostmodern[wght,wdth,opsz,slnt].ttf`

# HarfBuzz against fontTools: advances at the 21 anchors

Font: `ComputerPostmodern[wght,wdth,opsz,slnt].ttf`, sha256 `bd1d2ce1289c6da214cef043593df43ef700ca78519519a49e0a298e8b3687ad`. uharfbuzz 0.57.0.

A mismatch: HarfBuzz's advance (the glyph it shapes for the character, rvrn
applied) is not round(TFM width) of `generate.reference_at` at the anchor.
Coordinates in F2Dot14 units, axes wght, wdth, opsz, slnt: HarfBuzz's (OpenType's
16.16 normalization, `spec_normalized`), and fontTools' normalized value
x 16384 before it rounds to F2Dot14.

| anchor | HarfBuzz | fontTools x 16384 | coordinates differ | mismatches |
|---|---|---|---|---|
| cmr5 | 0, 0, -16384, 0 | 0.000, 0.000, -16384.000, 0.000 | - | 0 |
| cmr6 | 0, 0, -13107, 0 | 0.000, 0.000, -13107.200, 0.000 | - | 0 |
| cmr7 | 0, 0, -9830, 0 | 0.000, 0.000, -9830.400, 0.000 | - | 0 |
| cmr8 | 0, 0, -6553, 0 | 0.000, 0.000, -6553.600, 0.000 | opsz | 0 |
| cmr9 | 0, 0, -3277, 0 | 0.000, 0.000, -3276.800, 0.000 | - | 0 |
| cmr10 | 0, 0, 0, 0 | 0.000, 0.000, 0.000, 0.000 | - | 0 |
| cmr12 | 0, 0, 2341, 0 | 0.000, 0.000, 2340.571, 0.000 | - | 0 |
| cmr17 | 0, 0, 8520, 0 | 0.000, 0.000, 8519.679, 0.000 | - | 0 |
| cmb10 | 12288, 0, 0, 0 | 12288.000, 0.000, 0.000, 0.000 | - | 0 |
| cmbx5 | 12288, 7022, -16384, 0 | 12288.000, 7021.714, -16384.000, 0.000 | - | 0 |
| cmbx6 | 12288, 7022, -13107, 0 | 12288.000, 7021.714, -13107.200, 0.000 | - | 0 |
| cmbx7 | 12288, 7022, -9830, 0 | 12288.000, 7021.714, -9830.400, 0.000 | - | 0 |
| cmbx8 | 12288, 7022, -6553, 0 | 12288.000, 7021.714, -6553.600, 0.000 | opsz | 6 |
| cmbx9 | 12288, 7022, -3277, 0 | 12288.000, 7021.714, -3276.800, 0.000 | - | 0 |
| cmbx10 | 12288, 7022, 0, 0 | 12288.000, 7021.714, 0.000, 0.000 | - | 0 |
| cmbx12 | 12288, 7022, 2341, 0 | 12288.000, 7021.714, 2340.571, 0.000 | - | 0 |
| cmsl8 | 0, 0, -6553, -12919 | 0.000, 0.000, -6553.600, -12919.229 | opsz | 0 |
| cmsl9 | 0, 0, -3277, -12919 | 0.000, 0.000, -3276.800, -12919.229 | - | 0 |
| cmsl10 | 0, 0, 0, -12919 | 0.000, 0.000, 0.000, -12919.229 | - | 0 |
| cmsl12 | 0, 0, 2341, -12919 | 0.000, 0.000, 2340.571, -12919.229 | - | 0 |
| cmbxsl10 | 12288, 7022, 0, -12919 | 12288.000, 7021.714, 0.000, -12919.229 | - | 0 |

6 mismatches in all.

## The mismatches

Each from HVAR: the default advance and the delta sum at HarfBuzz's
coordinates and at fontTools' (rounded to F2Dot14). HarfBuzz's arithmetic is
default + roundf(sum), fontTools' otRound(default + sum); both reproduce the
advances measured (checked below). The cause is the one change that turns
fontTools' advance into HarfBuzz's: its coordinates (normalization) or its
rounding (tie).

| anchor | glyph | shaped | HarfBuzz | fontTools | TFM | default | sum, HarfBuzz coords | sum, fontTools coords | cause |
|---|---|---|---|---|---|---|---|---|---|
| cmbx8 | Sigma | Sigma | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |
| cmbx8 | Phi | Phi | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |
| cmbx8 | Omega | Omega | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |
| cmbx8 | ae | ae | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |
| cmbx8 | C | C | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |
| cmbx8 | w | w | 1768 | 1769 | 1769 | 1444 | 324.4927 | 324.5107 | normalization |

By cause: normalization 6.

## The arithmetic, checked on every glyph

Over all 2688 glyph advances at the 21 anchors, how many each reading
reproduces:

- HarfBuzz = default + roundf(delta sum at its coordinates): 2688
- HarfBuzz = default + each scalar x delta rounded on its own: 2171
- fontTools = otRound(default + delta sum at its coordinates): 2688
- fontTools = round(TFM width): 2688

Delta sums exactly on a negative half (a tie: roundf and otRound a unit
apart), and within 0.05 units of a half (where a unit of coordinate can
move the rounding), at either coordinates:

| anchor | ties | sums near a half | the nearest |
|---|---|---|---|
| cmr5 | - | 0 | - |
| cmr6 | - | 32 | J 219.5020 |
| cmr7 | - | 17 | c 126.5034 |
| cmr8 | - | 15 | hyphen 41.4997 |
| cmr9 | - | 0 | - |
| cmr10 | - | 0 | - |
| cmr12 | - | 0 | - |
| cmr17 | - | 13 | emdash -165.5198 |
| cmb10 | - | 0 | - |
| cmbx5 | - | 6 | J 521.5087 |
| cmbx6 | - | 11 | M 746.5011 |
| cmbx7 | - | 33 | r 286.4781 |
| cmbx8 | - | 39 | Xi 299.5003 |
| cmbx9 | - | 6 | f_f_i 305.4970 |
| cmbx10 | - | 3 | exclam 143.5040 |
| cmbx12 | - | 10 | J 134.4961 |
| cmsl8 | - | 16 | hyphen 41.4997 |
| cmsl9 | - | 0 | - |
| cmsl10 | - | 0 | - |
| cmsl12 | - | 0 | - |
| cmbxsl10 | - | 3 | exclam 143.5040 |

## The options

- (a) Keep fontTools' arithmetic: a browser is a unit off on the 6 advances above, and on any kern built the same way that falls the same way.
- (b) Compute every delta at OpenType's normalized coordinates (`spec_normalized`
  in `quantize.master_scalars`). It fixes the mismatches caused by normalization
  (6 here), not ties (0 mismatches here; 0 delta sums on a negative half
  at the anchors). It changes HVAR and gvar of existing glyphs, which the
  anti-goal forbids. Where a sum straddles the half (cmbx8 above: no whole delta
  rounds to the width at both coordinates), fontTools' instancer would then be
  the one a unit off, so measure.instance and place --strict would have to
  instance at OpenType's coordinates too.
- A tie has no whole delta that both roundings take to the width: where the
  earlier deltas leave a master's base on a half, the sum lands on w - 1/2. Fixing
  one means moving the base off the half (another master or region).
