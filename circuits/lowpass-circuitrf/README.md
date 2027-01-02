# Stub low-pass from a circuitRF schematic and layout

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

Three open stubs of 100, 25 and 100 Ω, joined by lines of 100 Ω, on 0.508 mm RO4350B (εr 3.66, tan δ 0.0037). A Butterworth filter of third order for 2 GHz in the form of Richards and Kuroda: each piece is an eighth of a wavelength long there. It is an example that comes with circuitRF.

**What it is good for:** [origin files](../README.md#origin-files-one-for-each-open-format) of circuitRF's schematic and layout formats that nobody here made, and a theory to judge the result by.

| \|S21\| | −3 dB | −20 dB |
| --- | --- | --- |
| *theory, lines without loss, steps or tees* | *2.000 GHz* | *2.892 GHz* |
| mom25d 0.3.0, 201 points, 38 s | 1.930 GHz (−3.5 %) | 2.922 GHz (+1.0 %) |
| circuitRF 1.11.10, 41 points, 65 min | 1.929 GHz (−3.7 %) | 2.926 GHz (+1.1 %) |
| Hertzon 0.5.7, planar, 3 s | 1.909 GHz (−4.5 %) | 2.907 GHz (+0.5 %) |

- **The theory:** \|S21\|² = 1 / (1 + tan⁶θ), with θ = 45° at 2 GHz.
- **Why all three are lower at −3 dB** was not looked into. The theory knows no tees, no width of the lines and no coupling. All three are moment methods; openEMS, another method, ran out of time (100 minutes). Solved on 2027-01-01; in %: against the theory.
- **Its schematic is one part**, `Mlad`, which holds the whole filter. `rfsolve` does not read that part: `rfsolve convert circuits/lowpass-circuitrf --to qucs` makes a proposal from the copper instead. For the check, circuitRF draws the layout from the schematic.

```bash
rfsolve examples lowpass-circuitrf --solve                                                  # the board against both origin files, and the values
rfsolve from-circuitrf "source/Stub Lowpass/layout/Stub Lowpass.clay" --out stub_lowpass.kicad_pcb    # how the board was made
```

**Source and licence:** `source/` is a part of `examples/Planar Filters` of [circuitRF](https://github.com/potatobeanradio/circuitRF) 1.11.10, unchanged. MIT, Copyright (c) 2026 potatobeanradio ([text](source/LICENSE)). The KiCad board was made from it.
