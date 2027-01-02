# Low-pass filter of Sheen et al.

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

The best known test circuit for time-domain solvers: a wide line of 20.3 mm across two offset feeds. First in D. M. Sheen, S. M. Ali, M. D. Abouzahra and J. A. Kong, "Application of
the three-dimensional finite-difference time-domain method to the analysis of planar microstrip circuits", IEEE Trans. MTT 38, 1990, pages 849 to 857, with a measurement.

We did not have that paper. The sizes come from listing 6 of a [chapter with open access](https://www.intechopen.com/chapters/1181866) (IntechOpen 2024, CC BY 3.0) that solves it again:
0.795 mm, εr 2.2, no loss; wide line 20.3 x 2.5 mm, feeds 2.44 mm wide. They can differ a little from the original.

GHz where \|S21\| crosses a value. The first row is read from figure 4 of the chapter:

| Solver | −3 dB | −10 dB | −20 dB | Zeros |
| --- | --- | --- | --- | --- |
| *Time domain (FDTD), the chapter* | 5.58, 10.29, 16.31 | 6.01, 9.55 | 6.48, 8.89 | 7.0, 8.3 |
| mom25d (82 s) | 5.56, 10.20, 16.31 | 6.02, 9.48 | 6.48, 8.83 | 6.95, 8.21 |
| circuitRF (83 s), 41 points | 5.53, 10.25, 16.49 | 6.03, 9.53 | 6.48, 8.86 | 8.3; the first one falls between two points |
| openEMS (86 s) | 5.57, 10.21, 16.72 | 6.02, 9.45 | 6.49, 8.80 | 6.95, 8.21 |
| Hertzon, planar (7 min) | 5.55, 10.19, 16.58 | 6.01, 9.45 | 6.48, 8.77 | 7.03, 8.11 |

- Three planar solvers and a time-domain one agree within 1.1 % in the frequencies of −3, −10 and −20 dB below 11 GHz, and within 2.5 % in the −3 dB near 16.5 GHz (highest of the four against the lowest). Two different methods, so this is a good test of a new solver.
- mom25d fails when the band begins at 0.5 or 1 GHz and ends at 20 GHz ([why](../../docs/solver-notes.md#traps)). So the band here begins at 2 GHz. circuitRF and Hertzon were solved from 0.5 GHz.
- There is no Qucs-S schematic: a feed at an offset on a wide line is not a circuit model.

The board comes from `lowpass_sheen.dxf`: `rfsolve from-dxf lowpass_sheen.dxf --er 2.2 --height 0.795 --tand 0 --copper 0.018 --port 13.4,11 --port 6.9,-8.5`. Solved on 2026-12-28, with openEMS on 2026-12-30.
