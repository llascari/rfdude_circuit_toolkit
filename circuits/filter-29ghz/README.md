# Edge-coupled band-pass filter, 29 GHz

The test filter of "Tolerance Analysis for Planar Microwave Circuits" (L. Lascari, 2013, on <https://www.rfdude.com/pubs>). Board from slide 11:
RT/duroid 5880, 0.254 mm, εr 2.2, tan δ 0.0009. Dimensions from slide 29, in mm:

| Line, 50 ohm | Resonator width | Resonator length | Outer gaps | Inner gaps |
| --- | --- | --- | --- | --- |
| 0.75 | 0.275 | 1.85 (each coupled section) | 0.125 | 0.35 |

One difference: the original has a short taper between the 50 ohm line and the first resonator. Here it is a step and 0.25 mm of narrow line.

| Solver | Time | Best S21 | −3 dB from the best | −20 dB |
| --- | --- | --- | --- | --- |
| mom25d | 54 s | -0.8 dB | 27.23 to 30.37 GHz | 25.61 to 31.51 GHz |
| circuitRF | 61 s | -0.9 dB | 27.47 to 30.53 GHz | 25.78 to 31.71 GHz |
| EMerge | 30 min | -1.4 dB | 26.73 to 29.91 GHz | 24.79 to 31.27 GHz |
| openEMS | 26 min | -0.9 dB | 27.23 to 30.48 GHz | 25.57 to 31.68 GHz |
| Fieldforge (metal box) | 13 min | -0.7 dB | 27.21 to 30.79 GHz | 25.52 to 32.41 GHz |
| Hertzon, planar | 11 s | -0.8 dB | 27.44 to 30.46 GHz | 25.87 to 31.56 GHz |
| Hertzon, 3D with an adaptive mesh | 4 min | -1.0 dB | 27.33 to 30.63 GHz | 25.61 to 31.78 GHz |
| *Qucs-S circuit model* | | -0.7 dB | 27.05 to 30.88 GHz | 25.67 to 32.44 GHz |

- The 3D solver in Hertzon finds the same filter as the three open planar ones: median \|dS\| 0.06 to 0.10. EMerge with the mesh of `rfsolve`
  differs from it by 0.16, although Hertzon uses EMerge too. So the mesh is the likely reason, not the method; the adaptive one was also 8 times faster here.
- The result of the talk itself is on its slide 24. It is [not repeated here](../../docs/commercial-programs.md).
- openEMS agrees with the open planar solvers since its mesh has a line on every copper edge (2026-12-30): median \|dS\| to mom25d 0.076, its band edges within 0.4 % at −3 dB and 0.5 % at −20 dB. Before, it was 2 to 4 % low and the median was 0.283. With its [flat cells beside the copper](../../docs/solver-notes.md#traps) (later the same day) the lower edges came closer to the planar solvers, by 0.5 and 0.8 %.
- Fieldforge now gets a grid that draws the narrow lines with their true width (before: 7 % wrong). Its largest difference from circuitRF fell from 1.00
  to 0.63, but the median stayed at 0.37: its port calibration still fits badly at 29 GHz, and its box resonates in the band.

Next: the [tolerance sweep](../../docs/sweeps.md) of the talk, with its published results to compare with.

Made by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/filter-29ghz --fleet` on 2026-12-27. On 2026-12-30 again with openEMS and its [mesh repaired](../../docs/solver-notes.md#corrected-in-rfsolve).
