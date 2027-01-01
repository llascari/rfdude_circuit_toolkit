# Stub low-pass filter from a GDSII file

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-01, with mom25d 0.3.0 and Hertzon 0.5.7. The table has rows of 2026-12-30 too, so its mom25d, an older version, differs a little.

Seven open stubs, 2.5 mm wide, joined by lines of 0.5 mm, on 0.51 mm RO4003 (εr 3.38, tan δ 0.0022, copper 17 µm, the values of its layer file), 49.5 x 17.5 mm. It is an example of
[gds2sim](https://github.com/VolkerMuehlhaus/gds2sim) by V. Mühlhaus and the IHP PDK authors, who solve it with Palace, a 3D finite element solver. **No measurement and no result of theirs was found.**

**What it is good for:** a real GDSII file of others, and a hard test: thin lines beside wide plates, over a wide band.

| Solver, 0.1 to 6 GHz | −3 dB | −20 dB | \|S21\| at 1 / 1.5 / 2 GHz | |
| --- | --- | --- | --- | --- |
| mom25d | 2.195 GHz | 2.301 GHz | −0.29 / −0.46 / −1.04 dB | 42 s |
| mom25d, `fine` | 2.192 GHz | 2.301 GHz | −0.31 / −0.49 / −1.08 dB | 3 min |
| openEMS | 2.205 GHz | 2.313 GHz | −0.24 / −0.36 / −0.84 dB | 2 h |
| circuitRF, `fast` | about 2.18 GHz | about 2.30 GHz | −0.21 / −0.39 / −1.02 dB | 1 h 56 min; 21 points, 0.295 GHz apart, so the edges are read between points |
| circuit models of Qucs-S, see below | 2.194 GHz | 2.303 GHz | −0.39 / −0.36 / −0.77 dB | less than 1 s |
| mom25d 0.3.0, 2027-01-01 | 2.199 GHz | 2.303 GHz | −0.25 / −0.39 / −0.93 dB | 2 min |
| Hertzon 0.5.7, planar, 2027-01-01 | 2.182 GHz | 2.286 GHz | −0.25 / −0.40 / −0.96 dB | 39 min, 11.8 GB |

- **A second method agrees:** openEMS (time domain) puts both edges 0.5 % above mom25d (moments). circuitRF, a second planar solver, lies close to mom25d. Up to 2.1 GHz the median \|dS\| to mom25d is 0.030 for openEMS and 0.014 for circuitRF. On the steep edge it reaches 0.22 for openEMS. Hertzon, a third planar solver, puts both edges 0.8 % below mom25d 0.3.0. An older version of it ran out of memory here. In the report openEMS is missing: it ran into its time limit of 100 minutes that day.
- **The circuit models agree with mom25d on the corner.** They are independent of it, but simpler, and not complete here. With tees and bends as plain joints too, −3 dB is at 2.205 and −20 dB at 2.333 GHz. So
  0.5 % is what this says; that they are 1 MHz apart is partly luck.
- **In the stopband they do not agree:** at 3 and 4 GHz mom25d gives −84 and −75 dB, the circuit models −113 and −126 dB. They know no coupling between the stubs. openEMS gives −80 and −73 dB, circuitRF −78 and −93 dB: all field solvers are below −70 dB, but the exact depth is not to be believed.
- **Three joints have no model:** two thin lines end at the two corners of one stub. `rfsolve elements` names them. `rfsolve convert circuits/lowpass-gds --to qucs --allow placeholders` draws a box at each. For the row above they were taken as plain joints: `--allow joints`.
  **That it fits so well here is luck:** on [six made-up stubs of this kind](../../docs/solver-notes.md#circuit-models-of-steps-and-tees) the notch came out 7 to 35 % too low.
- The ground here has no end. In the GDSII file it is 56.6 x 23.6 mm.
- The layer file gives the copper 3.3e7 S/m. A board does not carry that; the solvers here use 5.8e7 S/m, so the loss comes out a little low.

## From the GDSII file to the board

```bash
lp rfsolve/extra/gds_and_dxf.py circuits/lowpass-gds/source/pcb_lowpass.gds                         # the layers. lp: docs/other-formats.md
lp rfsolve/extra/gds_and_dxf.py circuits/lowpass-gds/source/pcb_lowpass.gds 10/0 lowpass_gds.dxf
rfsolve from-dxf lowpass_gds.dxf --er 3.38 --height 0.51 --tand 0.0022 --copper 0.017 --port 7.5,19.75 --port 57,19.75
```

The list shows the ports as tiny shapes on layers 201 and 202, with their middle: these are the two `--port`. The copper is 236.0 mm². Solved on 2026-12-30 with mom25d on a laptop; the other rows on the lab computers, the same day.

**Source and licence:** `source/pcb_lowpass.gds` and `source/pcb_ro4003.xml` are from `gui/src/examples/pcb_lowpass` of gds2sim at commit cc47d026, unchanged. GPL-3.0 ([text](source/LICENSE)). The layer file `pcb_ro4003.xml` is a Rogers RO4003 board stackup, not an IHP file. The example script's header names the IHP PDK authors, and its package [gds2palace](https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2) is set up for the IHP SG13G2 open PDK, which is Apache-2.0 per its [repository](https://github.com/IHP-GmbH/IHP-Open-PDK) (checked on GitHub, not in the files here). No IHP file is in this circuit, so no IHP licence text is copied. The DXF and the KiCad board were made from the first.
