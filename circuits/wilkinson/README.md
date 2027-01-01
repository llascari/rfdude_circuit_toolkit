# Wilkinson divider

Halves the power at port 1 to ports 2 and 3, and keeps these two apart. Two quarter waves of 70.7 ohm and one 100 ohm resistor, 2.4 GHz, on 0.508 mm RO4350B (εr 3.66, tan δ 0.0037).

| 2.4 GHz | mom25d | Circuit made from the layout, in Qucs-S |
| --- | --- | --- |
| S11, best | -45 dB at 2.5 GHz | -33 dB at 2.5 GHz |
| S21 and S31 | -3.1 dB | -3.1 dB |

Median \|dS\| between the two, 1 to 4 GHz: 0.073.

Something to try: `rfsolve convert circuits/wilkinson --to qucs,kicad-sch` makes a schematic from this board. Change the resistor there and see what happens to S32, but not to S21.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/wilkinson --solvers mom25d`) on 2026-12-29. On 2026-12-30 also with openEMS (median \|dS\| to mom25d 0.017) and EMerge (0.033): S21 and S31 are -3.1 and -3.2 dB at 2.4 GHz, and S32 is -26 to -28 dB in all three.
