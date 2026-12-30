# Turns at the knots between two cubics

`python -m tools.check.knot_angles --src build/place/committed-font`: 73 masters, 255,354 knots where a
cubic runs into a cubic (1,895 of them with a handle of no length, left out).

| turn (radians) | knots |
|---|---:|
| 0 – 1e-06 | 168,282 |
| 1e-06 – 0.0001 | 64,452 |
| 0.0001 – 0.001 | 3,650 |
| 0.001 – 0.002 | 120 |
| 0.002 – 0.005 | 82 |
| 0.005 – 0.01 | 21 |
| 0.01 – 0.02 | 3 |
| 0.02 – 0.05 | 0 |
| 0.05 – 0.1 | 6 |
| 0.1 – 0.2 | 6 |
| 0.2 – 0.5 | 2,677 |
| 0.5 – π | 14,160 |

The refit's corner rule, KNOT_ANGLE_DEG = 2° (0.0349 rad):
236,610 knots at or under it, the largest 1.05° (a, ComputerPostmodern-wght800-wdth135-opsz5-slnt-12); 16,849 over it, the smallest 4.92° (f_f_l, ComputerPostmodern-wght800-wdth80-opsz10-slnt0).
