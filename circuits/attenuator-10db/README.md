# Attenuator, 10 dB

Three 0402 resistors as a pi: 95.3, 71.5 and 95.3 ohm. Exact would be 96.2 and 71.2 ohm; these are values that one can buy. 0.508 mm RO4350B.

| | mom25d | Circuit made from the layout, in Qucs-S | The same, with 0.25 nH in series with each resistor |
| --- | --- | --- | --- |
| S21 at 0.5 GHz | -10.1 dB | -10.1 dB | -10.1 dB |
| S21 at 6 GHz | -9.7 dB | -10.0 dB | -9.9 dB |
| S11 at 6 GHz | -26 dB | -31 dB | -26 dB |
| median \|dS\| to mom25d, 0.5 to 6 GHz | | 0.045 | 0.019 |

**What it shows:** the inductance of the packages. The field solvers here give each 0402 part 0.25 nH; a schematic made from a layout has only its value.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/attenuator-10db --solvers mom25d`) on 2026-12-29. On 2026-12-30 also with openEMS (median \|dS\| to mom25d 0.033) and EMerge (0.019).
