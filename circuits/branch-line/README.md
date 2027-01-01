# Branch-line coupler

Four ports: the power from port 1 goes to ports 2 and 3 in equal parts, 90 degrees apart, and none to port 4. Quarter waves of 35.4 and 50 ohm at 2.4 GHz, on 0.508 mm RO4350B.

| At 2.4 GHz | mom25d | Circuit made from the layout, in Qucs-S |
| --- | --- | --- |
| S11 | -22.8 dB | -21.6 dB |
| S21 and S31 | -3.3 and -3.2 dB | -3.4 and -3.1 dB |
| S41 | -23.1 dB | -22.0 dB |

Median \|dS\| between the two, 1.4 to 3.4 GHz: 0.039. The coupler is untuned: the tees make it a little too long.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/branch-line --solvers mom25d`) on 2026-12-29. On 2026-12-30 also with openEMS (median \|dS\| to mom25d 0.012), circuitRF (0.006), Hertzon (0.016) and Fieldforge (0.037, in its metal box). EMerge needed more memory than the lab computer has.
