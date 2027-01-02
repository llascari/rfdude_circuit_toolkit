# Stepped low-pass filter from a Gerber file, measured

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

Seven sections on 1.55 mm FR-4 (εr 4.45, tan δ 0.0188, the designers' values), plates 10.69 mm and lines 0.345 mm wide, 67 x 11 mm. A student team at the Politecnico di Torino designed it in AWR for 2.4 GHz, had it made and **measured it** in June 2026
(Keysight P9371A, 1 to 6.5 GHz). [The project, with its report and the plots of the measurement](https://github.com/thomas-vitale/microstrip-lpf-2.4ghz).

**What it is good for:** a layout file of another program, a board that nobody here drew, and a measurement to judge the result by.

\|S21\| at the markers of the measurement, in dB, and where it crosses −3 dB:

| | 1.043 GHz | 2.503 GHz | 2.662 GHz | 2.817 GHz | 4.813 GHz | −3 dB |
| --- | --- | --- | --- | --- | --- | --- |
| **measured** | −0.42 | −1.85 | −1.75 | −3.03 | −40.17 | 2.817 GHz |
| mom25d (35 s) | −0.42 | −1.77 | −1.54 | −2.63 | −37.1 | 2.835 GHz |
| mom25d, `fine` | −0.43 | −1.78 | −1.57 | −2.49 | −37.0 | 2.843 GHz |
| circuitRF (26 min) | −0.41 | −1.69 | −1.65 | −3.09 | −39.6 | 2.81 GHz, between points 150 MHz apart |
| Hertzon, planar (3 min) | −0.40 | −1.68 | −1.54 | −3.58 | −40.7 | 2.793 GHz |
| openEMS (33 min) | −0.41 | −1.80 | −1.61 | −2.27 | −38.9 | 2.857 GHz |
| openEMS, `fine` (114 min) | −0.41 | −1.78 | −1.59 | −2.24 | −39.4 | 2.859 GHz |

- **The three planar solvers are within 1 % of the measured corner,** and within 0.6 dB at the markers up to it. In the stopband they are up to 3.2 dB from the measurement.
- **openEMS is 1.4 % above the measured corner.** Until its [repair](../../docs/solver-notes.md#traps) on 2026-12-30 it was 4.8 % above: the cells in the height of the board were taller than the thin lines are wide. This circuit showed it. A finer mesh does not bring it closer: `fast` gives 2.866, `normal` 2.857 and `fine` 2.859 GHz, and mom25d with `fine` 2.843 GHz.
- **Do not read too much into it.** εr of FR-4 is seldom known better than a few percent, and 1 % in εr moves the corner by about 0.4 %. The connectors are in the measurement, and its report does not tell the calibration.
- There is no Touchstone file of the measurement, only the markers and plots. So `circuit.toml` names none, and `rfsolve` draws no measured curve.
- `rfsolve elements` finds a model for each piece, but four plates only 3.95 mm from their neighbours, which couple: that is for a field solver.

## From the Gerber file to the board

```bash
lp rfsolve/extra/gerber_to_dxf.py circuits/lowpass-gerber/source/P_NETWORK_7_LAYER1.gbr lowpass_gerber.dxf      # lp: docs/other-formats.md
rfsolve from-dxf lowpass_gerber.dxf --er 4.45 --height 1.55 --tand 0.0188 --copper 0.035 --port 0.2,1.25 --port 67.519,1.25
```

The copper came out with 368.852 mm². The thickness of the copper, 0.035 mm, is our assumption. Solved on 2026-12-30, the times on a laptop that did other work too.

**Source and licence:** `source/P_NETWORK_7_LAYER1.gbr` is `gerber/P_NETWORK_7_LAYER1.gbr` of the project at commit 6ef7ca5, unchanged. MIT, Copyright (c) 2026 Thomas Vitale ([text](source/LICENSE)). The DXF and the KiCad board were made from it.
