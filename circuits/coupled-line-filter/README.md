# Edge-coupled band-pass filter, 5.8 GHz

Three half-wave resonators, 0.1 dB Chebyshev, designed for 6 % bandwidth on 0.508 mm RO4350B (εr 3.66, tan δ 0.0037). The gaps are 0.128 and
0.886 mm; the narrow one is near the limit of a standard board process.

| Solver | Time | Best S21 | −3 dB from the best | −20 dB |
| --- | --- | --- | --- | --- |
| mom25d | 9 s | -1.9 dB | 5.55 to 5.93 GHz | 5.36 to 6.12 GHz |
| circuitRF | 54 s | -1.8 dB | 5.57 to 5.94 GHz | 5.38 to 6.14 GHz |
| EMerge | 16 min | -2.6 dB | 5.49 to 5.87 GHz | 5.27 to 6.09 GHz |
| Fieldforge (metal box) | 2 min | -1.5 dB | 5.59 to 5.98 GHz | 5.43 to 6.17 GHz |
| Hertzon, planar | 10 s | -1.9 dB | 5.55 to 5.93 GHz | 5.37 to 6.11 GHz |
| Hertzon, 3D with an adaptive mesh | 4 min | -1.9 dB | 5.58 to 5.96 GHz | 5.38 to 6.17 GHz |
| openEMS, `normal`, with [flat cells beside the copper](../../docs/solver-notes.md#traps) | 186 min | -1.9 dB | 5.55 to 5.94 GHz | 5.36 to 6.15 GHz |
| *Qucs-S circuit model* | | -1.6 dB | 5.55 to 5.98 GHz | 5.35 to 6.22 GHz |

openEMS agrees with the others since its mesh has a line on every copper edge (2026-12-30): its band edges are within 0.4 % of mom25d at −3 dB. With the flat cells beside the copper (2026-12-30, later) its median \|dS\| to mom25d went from 0.147 to 0.056, and the largest from 0.30 to 0.11. Before that its passband was 25 % too wide, 5.38 to 5.87 GHz.
Median \|dS\| between the two is still 0.139, because S changes fast at the edges of a narrow band. It is by far the slowest solver here.

In all solvers the filter comes out about 1 % low. That is normal for a design from formulas, and correcting it is what a field solver is for.

The band is only 5 to 6.6 GHz on purpose: EMerge solves about 21 frequencies, and in a sweep of 3 to 9 GHz it stepped over the passband.

**Where a wider line meets a coupled line, both share the edge at the gap** (since 2026-12-29, the maintainer's correction). Before, all steps were centred, as Qucs-RFlayout draws them, and corners came within 0.026 mm (at the 50 Ω lines)
and 0.039 mm (inside the resonators) of the line beside. Now no copper is closer than 0.128 mm. In mom25d this moves the band edges by up to 4 MHz (fine mesh: 2 MHz) and \|S\| by at most 0.03. Only mom25d and openEMS were run again; the other rows are from the centred board.
The circuit keeps its elements and nodes, but `MSTEP` assumes centred lines ([how much that matters](../../docs/solver-notes.md#circuit-models-of-steps-and-tees)). `rfsolve from-qucs` draws the board this way by itself.

Something to try: shorten all resonators by 1 % and run it again.

**`native/`** has this filter as other programs saved it: `kicad.dxf`, `sonnet.sonx` and `genesys.wsg`, without results and licence numbers. [What they are for](../README.md#core-examples-can-we-read-what-other-programs-save); [a worked example with the Sonnet project](../../docs/sonnet-example.md).

Designed from formulas by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/coupled-line-filter --fleet` on 2026-12-27. mom25d again on 2026-12-29, with [exact copper edges](../../docs/solver-notes.md#traps). On 2026-12-30 again with openEMS and its [mesh repaired](../../docs/solver-notes.md#corrected-in-rfsolve).
