# Impedance step

A quarter wave of 25 ohm line (8.4 mm wide) between 50 ohm lines, on 1.6 mm FR-4 (εr 4.4, tan δ 0.02).

Theory without loss, at 2.45 GHz: the section turns 50 ohm into 25²/50 = 12.5 ohm, thus S11 = −4.4 dB and S21 = −1.9 dB. At twice that
frequency it is half a wave and the line is matched again.

| Solver | Time | S11 at 2.45 GHz | S21 at 2.45 GHz |
| --- | --- | --- | --- |
| mom25d | 16 s | -4.7 dB | -2.3 dB |
| circuitRF | 20 s | -4.8 dB | -2.4 dB |
| EMerge | 6 min | -5.2 dB | -2.2 dB |
| openEMS | 85 s | -5.0 dB | -2.2 dB |
| Fieldforge (metal box) | 27 s | -4.4 dB | -2.5 dB |
| *Qucs-S circuit model* | | -4.9 dB | -2.2 dB |

Loss explains most of the difference from theory in S21.

Made by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/impedance-step --fleet` on 2026-12-27. openEMS again on 2026-12-30, with its [mesh repaired](../../docs/solver-notes.md#corrected-in-rfsolve): median \|dS\| to mom25d 0.022.
