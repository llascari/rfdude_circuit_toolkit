# K-band diplexer

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

One common port and two filters of three strips each: about 22 to 25 GHz (port 3) and 28 to 31 GHz (port 2). RO3035, 0.254 mm, no vias, in a metal
box of 22 x 4 mm with its cover 1.5 mm above the board. Design by L. Lascari, 2024, published as "RFDUDE rough Kx band diplexer" on
<https://www.rfdude.com/downloads>.

| File | What it is |
| --- | --- |
| [`source/diplexer.dxf`](source/diplexer.dxf) | the layout as exported, in metres |
| [`source/schematic.pdf`](source/schematic.pdf), [`source/equations.txt`](source/equations.txt) | dimensions, material and tolerances |
| `diplexer.kicad_pcb` | made from the DXF, ready to solve |
| [`diplexer.csch`](diplexer.csch), [`diplexer.ctech`](diplexer.ctech) | the schematic of `aa_design_combined` in the Genesys workspace, in circuitRF's format, renamed `diplexer`: 35 parts, tapers kept as circuitRF tapers. Its stackup is in the `.ctech`. Layout formats still come from the board |

**Do not use `cu_etch_fact` of the equations for tolerances.** That part of the example was probably never finished: it shortens each resonator twice as much as etching does and moves the outer ones ([why](../../docs/sweeps.md#the-diplexer-as-an-example)). The nominal layout has it at 0 and is not affected.

The board was made with

```bash
rfsolve from-dxf source/diplexer.dxf --er 3.6 --height 0.254 --tand 0.0015 --port 11.5,3.75 --port 16.7,0.25 --port 5.6,0.25 --out diplexer.kicad_pcb
```

The strips, gaps and taps in the DXF agree with the schematic. Copper 18 µm and roughness 1.9 µm come from the substrate of the design.

## Results

The report was solved with mom25d 0.3.1 and its triangles. The mom25d rows below are older, on its grid: in the report the −20 dB points of the first row lie 0.03 to 0.15 GHz lower, and the best values are −0.9 dB in both bands.

The design was made with Genesys and Momentum; their curves are in the [publication](https://www.rfdude.com/downloads) and [not repeated here](../../docs/commercial-programs.md).

−20 dB points in GHz, best value in the band, and the largest coupling between ports 2 and 3:

| Solver | Low band (S31) | High band (S21) | Best S31 / S21 | S32 |
| --- | --- | --- | --- | --- |
| mom25d, in the box, 23 s | 19.61 to 26.00 | 25.26 to 32.56 | −0.9 / −1.0 dB | −27.1 dB |
| the same, smooth copper | 19.68 to 26.15 | 25.39 to 32.74 | −0.7 / −0.7 dB | −26.9 dB |
| the same, rough, `--quality fine` | 19.54 to 25.79 | 25.03 to 32.24 | −1.1 / −1.2 dB | −26.6 dB |
| the same, smooth, `--quality fine` | 19.61 to 25.94 | 25.14 to 32.43 | −0.8 / −0.8 dB | −25.9 dB |
| Fieldforge, in the box, smooth copper, 16 min | 19.36 to 26.25 | 25.38 to 32.94 | −0.5 / −0.4 dB | −22.5 dB |
| the same, `--quality fine`, 124 min on an old computer with 6 threads | 19.18 to 26.31 | 25.20 to 32.61 | −0.4 / −0.5 dB | −20.5 dB |
| Hertzon 3D, in the box, rough, `--quality fine`, 10 min | 19.53 to 26.11 | 25.29 to 32.65 | −1.1 / −1.1 dB | −26.4 dB |
| the same, smooth copper | 19.55 to 26.17 | 25.32 to 32.73 | −0.8 / −0.7 dB | −25.6 dB |
| mom25d, open board | 19.12 to 25.85 | 25.05 to 32.53 | −1.3 / −1.4 dB | −24.7 dB |
| circuitRF, open board, 9 min | 19.24 to 25.92 | 25.08 to 32.56 | −1.1 / −1.0 dB | −24.4 dB |
| openEMS, open board, 37 min | 19.03 to 25.79 | 24.96 to 32.34 | −1.2 / −1.3 dB | −24.6 dB |
| the same, `--quality fine`, 71 min | 19.08 to 25.83 | 25.00 to 32.44 | −1.2 / −1.2 dB | −24.7 dB |
| mom25d, open board, `--quality fine` | 19.05 to 25.65 | 24.83 to 32.21 | −1.5 / −1.5 dB | −24.3 dB |

- **The box is checked in 3D** (Hertzon's adaptive mesh, walls and cover of copper). With the fine mesh and rough copper, every −20 dB point is within 0.11 GHz of mom25d with the normal mesh and 0.41 GHz with the fine one, and the loss within
  0.1 dB of it with the fine one. Its own convergence test (0.01 between two meshes) was not met after 18 passes; from the normal to the fine setting the points moved by up to 0.19 GHz.
- The mesh of mom25d moves the points by up to 0.3 GHz. The 3D result lies nearer to its normal mesh.
- Fieldforge, the second method in the box, puts every −20 dB point within 0.32 GHz of mom25d with smooth copper (it has no roughness), but its coupling
  between ports 2 and 3 is 4 dB higher than in mom25d and in 3D, and its line impedance 57 Ω. It gave 24 solved points; its curve through them was not trusted.
- **A finer mesh takes Fieldforge further from 3D, not nearer** (2027-01-02; Fieldforge 0.1.0, ba45a52, 24 solved points with a cubic curve between them, against Hertzon 3D with the fine mesh, smooth copper). The median of
  \|dS\| (linear, no unit) rises from 0.145 to 0.201, and the coupling between ports 2 and 3 from −22.5 to −20.5 dB, where 3D has −25.5 and mom25d −26.0 dB. mom25d with the fine mesh is at 0.141. So two methods agree on this coupling
  and Fieldforge does not. We do not know why: shifted port planes do not explain it.
- openEMS (2026-12-30) agrees with mom25d on the open board in the band edges within 0.7 %. The rest is mostly phase, and mom25d's own mesh moves it as much ([comparison](../../docs/solver-notes.md#how-they-compare)). With its [flat cells beside the copper](../../docs/solver-notes.md#traps), which only the `fine` mesh gets here, its points moved up by 0.04 to 0.15 GHz.
- The box matters: without it the lower edge moves down by 0.5 GHz and the coupling between the bands rises by 2 dB.
- Roughness costs 0.3 to 0.4 dB in both methods. It moves the −20 dB points down by 0.07 to 0.19 GHz in mom25d and by 0.02 to 0.08 GHz in 3D.
- The ground of mom25d has the losses of the copper, but its cover is always a perfect conductor. In a design that matters, give the cover the properties
  of the real metal, in a solver that can.
- The 1.9 µm fits a real foil: electrodeposited copper, see below.
- The two rough mom25d rows with the normal mesh were solved again on 2026-12-29, with [exact copper edges](../../docs/solver-notes.md#traps). They change nothing with the fine mesh; the smooth row with the normal mesh is from before.
- Fieldforge without `--box` uses a box 11.5 mm wide, which resonates inside the band. Do not use that result.

## Which copper foil

Rogers' [data sheet](https://rogerscorp.com/-/media/project/rogerscorp/documents/advanced-electronics-solutions/english/data-sheets/ro3000-laminate-data-sheet-ro3003----ro3006----ro3010----ro3035.pdf) (revision of January 2024)
lists one standard cladding for RO3035: **electrodeposited** copper of 18 or 35 µm. Rogers' [note on copper foils](https://www.rogerscorp.com/-/media/project/rogerscorp/documents/advanced-electronics-solutions/english/properties---detailed-characteristics/copper-foils-for-high-frequency-circuit-materials.pdf)
also names RO3035 for **rolled** copper and for a resistive foil (OhmegaPly), so ask before you design with those. It gives the roughness as RMS (Sq) on the side of the dielectric:

| Foil, 18 µm | Roughness, RMS | Low band, −20 dB | High band, −20 dB | Best S31 / S21 | S32 |
| --- | --- | --- | --- | --- | --- |
| electrodeposited, standard | 2.0 µm (35 µm foil: 2.4) | 19.53 to 25.78 GHz | 25.02 to 32.24 GHz | −1.16 / −1.22 dB | −26.6 dB |
| rolled | 0.4 µm | 19.59 to 25.90 | 25.11 to 32.38 | −0.86 / −0.87 dB | −26.0 dB |
| perfectly smooth | 0 | 19.61 to 25.94 | 25.14 to 32.43 | −0.84 / −0.84 dB | −25.9 dB |

(mom25d in the box, `--quality fine`.) Rolled copper saves 0.3 dB in both bands and moves the upper edges up by 0.12 to 0.14 GHz. It holds less well on the
board. The circuit keeps its 1.9 µm: within 0.03 dB and 0.01 GHz of 2.0. How far the loss can be trusted: [solver notes](../../docs/solver-notes.md#roughness-of-the-copper).

Run it: `rfsolve run circuits/diplexer-kband --box --solvers mom25d`. In 3D: `--solvers hertzon-fem --quality fine`. Next: the [tolerance analysis](../../docs/sweeps.md).
