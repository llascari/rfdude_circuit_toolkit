# Patch antenna

A patch of 37.2 x 28.8 mm for 2.45 GHz with a quarter-wave feed line, on 1.6 mm FR-4 (εr 4.4, tan δ 0.02).

| Solver | Time | Best match | S11 there |
| --- | --- | --- | --- |
| mom25d | 37 s | 2.39 GHz | -15 dB |
| circuitRF | 4 min | 2.40 GHz | -14 dB |
| EMerge | 22 min | 2.35 GHz | -10 dB |
| openEMS | 7 min | 2.37 GHz | -15 dB |
| Fieldforge (metal box) | 53 s | 2.40 GHz | -21 dB |
| *Qucs-S circuit model* | | 2.48 GHz | -23 dB |

- The solvers of an open board put it about 3 % below 2.45 GHz: the design formulas are only that good. **It is left untuned on purpose**: shorten
  the patch until the match is at 2.45 GHz.
- Fieldforge solves a closed metal box. Nothing can radiate, so its result is a resonator and not an antenna.
- Qucs-S treats the patch as a wide line and does not know that it radiates either.
- FR-4 is a poor board for a patch: much of the power heats the board. `rfsolve` does not report the efficiency yet.

Made by [`make_basic.py`](../make_basic.py). Solved with `rfsolve run circuits/patch-antenna --fleet` on 2026-12-27. On 2026-12-30 again with openEMS and its [flat cells beside the copper](../../docs/solver-notes.md#traps): the match moved from 2.366 to 2.372 GHz, and the median \|dS\| to mom25d fell from 0.060 to 0.029.
