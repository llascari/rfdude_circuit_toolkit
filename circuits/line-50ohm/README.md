# 50 ohm line

30 mm of 3.06 mm line on 1.6 mm FR-4 (εr 4.4, tan δ 0.02). Nothing should happen here, and that makes it the first check of a solver or
of a new stackup: \|S11\| stays below about −20 dB, and S21 is the loss of the board.

| Solver | Time | Largest \|S11\|, 0.5 to 6 GHz | S21 at 2.45 GHz |
| --- | --- | --- | --- |
| mom25d | 8 s | -29 dB | -0.24 dB |
| circuitRF | 11 s | -33 dB | -0.26 dB |
| EMerge | 11 min | -28 dB | -0.35 dB |
| openEMS | 52 s | -26 dB | -0.25 dB |
| Fieldforge (metal box) | 18 s | -23 dB | -0.24 dB |
| *Qucs-S circuit model* | | -41 dB | -0.24 dB |

Something to try: change the width in the schematic to 2 mm and see how far \|S11\| rises.

Made by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/line-50ohm --fleet` on 2026-12-27. openEMS again on 2026-12-30, with its [mesh repaired](../../docs/solver-notes.md#corrected-in-rfsolve): median \|dS\| to mom25d 0.020.
