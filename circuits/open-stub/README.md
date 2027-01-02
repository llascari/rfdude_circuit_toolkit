# Open stub

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

A quarter-wave stub, open at its end, on a 50 ohm line. At its frequency it is a short circuit across the line. Designed for 2.45 GHz, on
1.6 mm FR-4 (εr 4.4, tan δ 0.02).

| Solver | Time | Notch | S21 there |
| --- | --- | --- | --- |
| mom25d | 10 s | 2.51 GHz | -28 dB |
| circuitRF | 21 s | 2.56 GHz | -22 dB |
| EMerge | 6 min | 2.42 GHz | -25 dB |
| openEMS | 68 s | 2.48 GHz | -29 dB |
| Fieldforge (metal box) | 10 s | 2.40 GHz | -31 dB |
| *Qucs-S circuit model* | | 2.51 GHz | -31 dB |

The solvers put the notch within about 5 % of the design. EMerge and Fieldforge solve only 20 to 25 frequencies, so the bottom of a narrow
notch can fall between their points.

Something to try: change the length of the stub until mom25d puts the notch at 2.45 GHz. The frequency goes with one over the length.

Result, 2026-12-30: the copper stub of this board is about 16.14 mm long. mom25d at `normal` puts its notch at 2.494 GHz; the 2.51 GHz in the table is from an earlier run. For 2.450 GHz in mom25d (`normal`) the stub needs 16.45 mm of copper, 0.31 mm more. A quarter wave on this line is 15.0 mm (effective εr 3.33), so about 1.4 mm of the copper does not count electrically: the open end shortens it. The board in this folder keeps its length.

Made by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/open-stub --fleet` on 2026-12-27. openEMS again on 2026-12-30, with its [mesh repaired](../../docs/solver-notes.md#corrected-in-rfsolve): median \|dS\| to mom25d 0.020.
