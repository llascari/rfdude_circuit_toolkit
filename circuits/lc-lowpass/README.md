# LC low-pass filter

8.2 nH, 3.6 pF, 8.2 nH: three elements, 0.1 dB Chebyshev, corner at 1 GHz. 0402 parts on 0.508 mm RO4350B.

| | mom25d | Circuit made from the layout, in Qucs-S | The same, with 0.25 nH in series with each part |
| --- | --- | --- | --- |
| S21 at 1.39 GHz | -7.9 dB | -5.5 dB | -6.8 dB |
| S21 at 2.05 GHz | -22.7 dB | -17.4 dB | -20.0 dB |
| median \|dS\| to mom25d, 0.1 to 4 GHz | | 0.087 | 0.048 |

**What it shows:** the capacitor, its package and its via resonate at about 2.7 GHz in mom25d. Above that it is an inductor, and the filter gets worse again. Of the open solvers, mom25d, EMerge and openEMS can solve a board with parts here.
A second field solver by another method, EMerge, confirms mom25d: -7.9 and -22.6 dB at these frequencies, median \|dS\| 0.046. Both give the parts the same 0.25 nH, so this checks the board and not the parts.
A third one, openEMS, is right since its [inductors are repaired](../../docs/solver-notes.md#traps): -8.0 and -22.9 dB, median \|dS\| 0.03, its -3 dB point at 1.154 GHz (mom25d 1.151). An earlier run of the same day, with a shorter time step, had it at 1.114 GHz; why was not looked into.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/lc-lowpass --solvers mom25d`) on 2026-12-29, with EMerge and openEMS on 2026-12-30.
