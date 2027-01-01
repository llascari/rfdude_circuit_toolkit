# Supply plane over ground

Two solid planes of 60 x 40 mm, 0.508 mm apart, with two feeds: what a supply plane and its ground do on a board. No RF circuit, but a good test of a solver, because a formula knows the answer:
an open pair of planes resonates at c / (2 √εr) · √((m/a)² + (n/b)²).

| Mode | Formula | mom25d, peaks of S21 |
| --- | --- | --- |
| 1, 0 | 1.31 GHz | 1.304 GHz |
| 0, 1 | 1.96 GHz | 1.942 GHz |
| 1, 1 | 2.35 GHz | 2.348 GHz |
| 2, 0 | 2.61 GHz | 2.608 GHz |

At these frequencies the planes carry noise from one place to the other almost without loss. The formula leaves out the fields at the edges, which make the planes a little larger.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/plane-pair --solvers mom25d`) on 2026-12-29. On 2026-12-30 also with openEMS (median \|dS\| to mom25d 0.02), circuitRF (0.006) and Hertzon (0.008); at the sharp peaks they differ more, up to 0.35. EMerge needed more memory than the lab computer has.
