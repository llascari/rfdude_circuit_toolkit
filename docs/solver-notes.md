# What we learned about the solvers

The numbers here belong to the versions that stood in [`rfsolve/install.sh`](../rfsolve/install.sh) then; newer ones [are tried](updates.md) and can give others. Measured on 2026-12-27 with the two filters in [`circuits/`](../circuits/README.md).

`double-folded-stub` (two folded stubs at 13 GHz on 0.127 mm alumina) and `bandstop-stubs` (three open stubs at 10 GHz on 0.635 mm alumina) are test circuits that are not in this repository. What was learned with them stays here.

What the words and columns mean: [glossary](../GLOSSARY.md#comparing-results).

## How they compare

Low-pass filter, 0.1 to 5 GHz. \|dS\| is the size of the complex difference from mom25d, which was closest to all others.

| Solver | Time | \|dS\| median | \|dS\| max | −3 dB | −20 dB | Passband against the measurement |
| --- | --- | --- | --- | --- | --- | --- |
| mom25d | 45 s | - | - | 1.471 GHz | 2.059 GHz | 0.12 dB |
| circuitRF | 8 min | 0.015 | 0.017 | 1.478 | 2.060 | 0.08 dB |
| EMerge | 13 min | 0.028 | 0.059 | 1.431 (14 points only) | 2.049 | 0.16 dB |
| Fieldforge | 20 min | 0.034 | 0.041 | 1.471 | 2.075 | 0.03 dB |
| openEMS, before the edge correction | 11 min | 0.091 | 0.199 | 1.493 | 2.024 | 0.13 dB |
| openEMS, now | 22 min | 0.057 | 0.354 | - | 2.013 | - |
| *measured* | | | | 1.427 | 2.043 | |

Stub filter, 0.5 to 4 GHz (compared from 1 to 3 GHz), a harder case with lines of 0.25 to 10.5 mm:

| Solver | Time | \|dS\| median | \|dS\| max | −3 dB | −20 dB |
| --- | --- | --- | --- | --- | --- |
| mom25d | 2 min | - | - | 1.779 GHz | 2.203 GHz |
| Fieldforge, grid before | 23 min | 0.078 | 0.122 | 1.785 | 2.226 |
| Fieldforge, now | 106 min | 0.120 | 0.276 | 1.775 | 2.198 |
| EMerge | 12 min | 0.139 | 0.350 | 1.799 | 2.214 |
| openEMS, before the edge correction | 5 min | 0.359 | 0.821 | 1.821 | 2.206 |
| openEMS, now | 68 min | 0.054 | 0.116 | 1.796 | 2.194 |
| circuitRF | 110 min | 0.046 | 0.127 | 1.776 | 2.195 |
| *measured* | | | | 1.881 | 2.343 |

openEMS on the smaller circuits, median \|dS\| before and after the edge correction: 50 ohm line 0.060 and 0.020, open stub 0.046 and 0.020, impedance step
0.038 and 0.021, patch 0.126 and 0.054, 29 GHz filter 0.682 and 0.285.

The solvers agree with each other and not with the measurement, and that was the useful result: something outside the solvers differs. A lower εr of the [board](../circuits/README.md#measured-circuits-not-in-the-repository) than the schematic says would explain it. Nobody measured the board's εr, so this is not verified.

**All twelve circuits, open boards, normal mesh** (2026-12-28, on the lab computers; mom25d before its [exact copper edges](#traps)). For each solver: the median over its \|dS\| (median over the band) from each of the others. Small means that it agrees with
the rest; it does not prove that it is right.

| Circuit | mom25d | circuitRF | Hertzon | Hertzon 3D | openEMS | Fieldforge | EMerge |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 50 ohm line | 0.025 | 0.029 | 0.022 | 0.070 | 0.025 | 0.076 | 0.037 |
| Open stub | 0.035 | 0.042 | 0.033 | 0.057 | 0.040 | 0.109 | 0.063 |
| Impedance step | 0.033 | 0.035 | 0.032 | 0.063 | 0.033 | 0.051 | 0.053 |
| Patch antenna | 0.049 | 0.054 | 0.043 | 0.053 | 0.047 | 0.066 | 0.067 |
| Double folded stub | 0.026 | 0.031 | 0.033 | 0.041 | 0.026 | - | **0.117** |
| Three stubs, 10 GHz | 0.089 | 0.073 | 0.089 | - | 0.107 | 0.088 | **0.233** |
| Sheen low-pass | 0.061 | 0.073 | 0.063 | 0.077 | 0.078 | 0.145 | 0.090 |
| 29 GHz filter | 0.132 | 0.181 | 0.177 | 0.128 | 0.311 | **0.432** | 0.234 |
| 5.8 GHz filter | 0.161 | 0.134 | 0.131 | 0.161 | - | 0.207 | **0.309** |
| K-band diplexer | 0.110 | 0.101 | 0.104 | - | **1.054** | - | - |
| Low-pass, measured | 0.038 | 0.038 | - | - | 0.065 | 0.064 | 0.053 |
| Stub, measured | 0.082 | 0.117 | - | 0.075 | 0.114 | 0.154 | **0.282** |

mom25d, circuitRF and Hertzon stay together on every circuit. EMerge with its fixed mesh is furthest away on circuits with stubs, although the same engine with the adaptive mesh (Hertzon 3D) is not.
On the measured stub circuitRF took 76 minutes and solved only 41 frequencies; its curve between them is not certain.

**How far the finer mesh moves a result** (`--quality fine`, median \|dS\| from `normal`): circuitRF 0.000 to 0.018 on ten circuits, but [that was the same mesh with more frequencies](#corrected-in-rfsolve); really finer it is 0.000 to 0.008 on five. Hertzon 3D 0.004 to 0.016 on five, and 0.07 on the diplexer. openEMS 0.006 to
0.046 on seven, and 0.06 on the diplexer. EMerge 0.003 to 0.062 on six: on the double folded stub it moves by 0.003 and stays 0.12 from the others, so there the mesh is not the reason. mom25d 0.002 to 0.010 on most, but 0.04 on the 29 GHz
filter, 0.08 on the measured stub, 0.12 on the 5.8 GHz filter and 0.3 on the diplexer. Solve filters with narrow gaps with both meshes.

**openEMS and mom25d on the diplexer** (open board, 18 to 33 GHz, 2026-12-30, openEMS with its [mesh repaired](#corrected-in-rfsolve)). Median \|dS\|:

| | openEMS normal | openEMS fine | circuitRF, normal and fine |
| --- | --- | --- | --- |
| mom25d normal | 0.213 | - | 0.114 |
| mom25d fine | - | 0.102 | 0.261 |
| mom25d, cells 0.6 times those of fine | - | 0.137 | 0.100 |
| openEMS normal | - | 0.063 | 0.182 |
| openEMS fine | 0.063 | - | 0.180 |

- **The difference is mostly phase.** The magnitudes alone differ by 0.05 to 0.08. The −3 dB edges of openEMS and mom25d lie within 0.2 GHz (0.7 %), with either mesh.
- **It halves with the fine mesh, but because mom25d moves, not openEMS.** mom25d moves by 0.25 from normal to fine and by 0.21 from fine to the finest, most of the way back: it has not settled, so 0.2
  between it and another solver means nothing here. openEMS moves by 0.063.
- **No solver stands alone.** circuitRF lies about 0.6 % higher in frequency than openEMS, and mom25d changes sides with its mesh. Which one is right is open: it needs a solver whose mesh has
  settled on the open board, or a measurement.
- **circuitRF's fine result is no check here.** It moves by 0.001, but its reference planes, one mesh cell inside each pad, stay at the same place, so its mesh hardly changed although it was asked for finer cells.
  **How to notice it:** compare `plane_shift_mm` in the two `circuitrf.json`.

Use mom25d while you draw, and a second planar solver before you order a board. A 3D solver is a second opinion for planar circuits: [which one when](howto.md#choose-a-solver). A design with parts (R, L, C) works in mom25d, EMerge and openEMS.

## Triangles or the grid in mom25d

mom25d 0.3.1 can cut copper into a rectangular grid or into triangles. `rfsolve` took the grid until 2027-01-01 and takes triangles since then; `--mesh grid` gives the old one. Solved on that day, all 24 circuits here, open boards, 41 frequencies, parts as ports in 50 ohm.

**Slanted copper is where they differ, and the triangles are right.** A line of 1.112 mm on 0.508 mm of εr 3.66 goes to the side at 45 degrees. The two corners are always the same, so its electrical length less that of a straight line as long as its middle must not depend on the slanted part. In mm, at 5 GHz:

| Slanted part | Grid, normal | Grid, fine | Triangles, normal | Triangles, fine |
| --- | --- | --- | --- | --- |
| 4.2 mm | −0.06 | −0.08 | −0.16 | −0.17 |
| 8.5 mm | +0.08 | +0.03 | −0.14 | −0.15 |
| 17 mm | +0.35 | +0.23 | −0.16 | −0.17 |

A stub that ends in a round pad of 4.4 mm has its notch at 3.250 GHz with triangles of three sizes, and at 3.200 GHz on the grid (normal).

**How far the two are apart.** Largest \|dS\| of all ports and frequencies, linear, no unit:

| Circuit | Grid, normal to fine | Triangles, normal to fine | Triangles, fine to cells 0.6 times as large | Triangles to grid, both fine |
| --- | --- | --- | --- | --- |
| `diplexer-kband`, without its box | 0.646 | 0.063 | 0.032 | 0.310 |
| `filter-29ghz` | 0.167 | 0.087 | 0.073 | 0.058 |
| `coupled-line-filter` | 0.051 | 0.059 | 0.024 | 0.052 |
| `shorted-stubs` | 0.057 | 0.015 | 0.011 | 0.023 |
| `lowpass-gerber` | 0.040 | 0.020 | 0.004 | 0.007 |
| the other 16 that the grid could solve at both qualities | up to 0.021 | up to 0.022 | up to 0.019 (15 of them) | up to 0.014 |

- **On the diplexer most of it is phase,** and the grid had not settled there. The triangles settle, but that is the same method with another mesh, and no proof by another one. In its metal box it is the same (11 frequencies, 18 to 33 GHz): normal to fine 0.643 on the grid and 0.060 with triangles, 0.351 between the two fine ones.
- **Unknowns and time**, grid → triangles. On one idle computer, 16 threads, mom25d 0.3.1, median of two or three runs that lay within 5 % of each other, with the start of the program; the first two circuits with 61 frequencies and their copper edges moved by 0.0125 mm, `lc-lowpass` with those of its `circuit.toml`:

  | Circuit, mesh | Unknowns | Time | Triangles are |
  | --- | --- | --- | --- |
  | `filter-29ghz`, normal | 3027 → 1267 | 57 → 21 s | 2.7 times faster |
  | `filter-29ghz`, fine | 5495 → 2704 | 39 → 43 s | 1.1 times slower |
  | `diplexer-kband` in its box, normal | 1674 → 1169 | 34 → 20 s | 1.7 times faster |
  | `diplexer-kband` in its box, fine | 3287 → 2572 | 101 → 64 s | 1.6 times faster |
  | `lc-lowpass`, normal | 8405 → 3067 | 53 → 15 s | 3.6 times faster |

  Why the grid of `filter-29ghz` takes longer with the normal mesh than with the fine one was not looked into. Without slanted copper or parts triangles can be slower: `line-50ohm` 1415 → 1429 unknowns, 15 → 27 s, on computers of different speed. `bandpass-9th-kicad` had 478,000 unknowns on the grid, which nobody tried, and has 7284 now. Boards of straight lines gain nothing.
- **A study whose copper moves needs one mesh for all cases.** An open stub from 8.5 to 9.5 mm in steps of 0.1 mm, S21 at 4.5 GHz, largest \|dS\| from a smooth curve (third order), linear, no unit: grid 0.0001, a new triangle mesh for each length 0.0008, one triangle mesh moved with the copper 0.00005. One step moves S21 by 0.028. So `rfsolve` moves the triangles of the nominal board since 2027-01-01.
  Nine etch values from −0.025 to +0.025 mm, 61 frequencies, mom25d 0.3.1. Roughness is the largest distance of a −3 or −20 dB edge from a smooth curve (second order) through its nine values, in MHz; the shift is that of the lowest −3 dB edge of \|S21\| at the two limits, in MHz:

  | Circuit, mesh | Roughness: [following grid](../GLOSSARY.md#solvers) | new triangles each time | moved triangles | Shift: following grid | moved triangles |
  | --- | --- | --- | --- | --- | --- |
  | `coupled-line-filter`, normal | 1.6 | 1.7 | 0.3 | +19 / −15 | +19 / −17 |
  | `coupled-line-filter`, fine | 0.9 | 2.0 | 0.2 | +19 / −17 | +19 / −17 |
  | `filter-29ghz`, normal | 15.6 | 22.2 | 6.8 | +488 / −383 | +477 / −402 |
  | `filter-29ghz`, fine | 16.5 | 18.9 | 10.3 | +512 / −396 | +491 / −405 |
  | `diplexer-kband` in its box, normal | 5.6 | 14.0 | 5.0 | +647 / −559 | +643 / −624 |
  | `diplexer-kband` in its box, fine | 3.8 | 14.3 | 4.3 | +600 / −604 | +642 / −627 |

  New triangles each time are the roughest in all six rows. Moved triangles are the smoothest in five; on the fine diplexer the following grid is, by 0.5 MHz.

- **How far a mesh can be moved:** a stub of 9 mm made 4 to 16 mm long, or 1.11 mm made 0.5 to 1.6 mm wide, was as close to a fine mesh as with new triangles (largest \|dS\| 0.003 to 0.010 against 0.004 to 0.010). Where the longest side of a triangle grew by more than half it was worse. `rfsolve` stops at 1.35 times and gives such a case its own triangles. mom25d's own way (`mesh(kind="tri", like=...)`) needs the same corners in both boards, which etching does not give, and no parts; `follow.py` matches the corners itself.
- **Holes:** a hole of 0.3 mm at the end of a line has 0.015 nH more with triangles and mom25d's plain model of a hole than on the grid, and 0.006 nH more with its finer one (`wall=True`), which `rfsolve` takes for boards with up to 50 holes.
- **A trap in that finer model:** where a hole is nearly as wide as its track (0.4 mm, in the ground areas of `bandpass-9th-kicad`, fine) it leaves a triangle without area, and the solver stops with `matrix is singular`. *How to notice it in your own script:* `min(mesh.area)` is 0. `rfsolve` looks for it and gives such a hole the plain model.

## Roughness of the copper

mom25d wants the roughness as Rz, peak to valley. Rogers gives RMS values, and the usual conversion is Rz = 3.5 x RMS. Checked with a 50 ohm line on a
0.1 mm LCP board, which Rogers has measured with two foils (figure 2 of its note on copper foils, read from the plot). Loss in dB per inch:

| | 10 GHz | 20 GHz | 30 GHz | 40 GHz | 50 GHz |
| --- | --- | --- | --- | --- | --- |
| *Measured, electrodeposited foil, 2.0 µm RMS* | 0.48 | 0.87 | 1.24 | 1.62 | 2.03 |
| mom25d, roughness 2.0 | 0.51 | 0.88 | 1.23 | 1.57 | 1.89 |
| mom25d, roughness 6.9 (converted) | 0.99 | 1.78 | 2.48 | 3.12 | 3.68 |
| *Measured, rolled foil, 0.4 µm RMS* | 0.30 | 0.48 | 0.69 | 0.88 | 1.12 |
| mom25d, roughness 0.4 | 0.41 | 0.63 | 0.83 | 1.01 | 1.16 |

**Enter the RMS value of the data sheet as it is.** Converted, the loss is twice too high. The extra loss of the rough foil still comes out about a
quarter too small. The board data are assumed (εr 3.0, tan δ 0.0025), because the note does not state them.

**Hertzon 3D cannot model the rough foil** (2026-12-29). Extra loss of the 2.0 µm foil over the 0.4 µm foil, dB per inch, from lines of 10 and 20 mm at `--quality fine`; the assumed tan δ drops out:

| | 10 GHz | 20 GHz | 30 GHz | 40 GHz | 50 GHz |
| --- | --- | --- | --- | --- | --- |
| *Measured* | 0.18 | 0.39 | 0.55 | 0.74 | 0.91 |
| mom25d | 0.10 | 0.26 | 0.43 | 0.58 | 0.78 |
| Hertzon 3D | 0.16 | 0.17 | 0.16 | 0.15 | 0.13 |

Its formula (Hammerstad-Jensen) can at most double the resistance of the copper, and the 2.0 µm foil is at that limit in the whole band. EMerge has the same engine. mom25d follows the measurement, 0.08 to 0.16 too low.
Roughness also slows the wave: from the 0.4 to the 2.0 µm foil the effective εr rises by 0.03 to 0.04 in mom25d and by 0.002 to 0.013 in Hertzon 3D. **Nobody measured the phase,** so neither is confirmed there, and band edges on rough copper stay uncertain.
Two lengths of line on a rough and a smooth foil would decide it, but [no such measurement is planned](ideas.md#measured-data).

## Circuit models of steps and tees

Qucs-S and circuitRF agree on a line (median \|dS\| 0.003, a wide one 0.001) but not on a step (0.13 to 0.15), found on 2026-12-28 with single parts, nor quite on a tee or a cross. The
field solver mom25d has none of these models:

| Example | Against mom25d | Qucs-S | circuitRF | Which one is closer |
| --- | --- | --- | --- | --- |
| [`impedance-step`](../circuits/impedance-step/README.md) | median \|dS\| | 0.080 | 0.012 | circuitRF |
| `bandstop-stubs` | median \|dS\| | 0.114 | 0.169 | Qucs-S |
| | −20 dB band, mom25d 9.10 to 10.90 GHz | 8.95 to 11.68 | 8.95 to 11.82 | |

So a difference between the two programs after a translation is no sign of a wrong translation, and neither is the better one for all circuits. No other solver or measurement has confirmed mom25d on these two yet.

**Several lines at one edge have no model at all,** such as two thin lines at the two corners of one wide stub. To take the edge as one point (`rfsolve convert --allow joints`) is tempting, for the circuit can then be calculated.
On [`lowpass-gds`](../circuits/lowpass-gds/README.md) it gave mom25d's corner within 0.1 %. Six made-up stubs of this kind show that this was luck (2026-12-30, mom25d `normal`, Qucs-S 26.2, 0.5 to 6 GHz):

| Stub, two lines at its corners | First notch, mom25d | With a plain joint | Largest \|dS\| below 0.04 wavelengths |
| --- | --- | --- | --- |
| 2.5 x 11.5 mm, lines 0.5 mm, on 0.51 mm of εr 3.38 | 3.86 GHz | 3.59 GHz, −7 % | 0.09 |
| 5 x 11 mm, the same | 4.49 GHz | 3.83 GHz, −15 % | 0.10 |
| 8 x 10 mm, the same | 5.95 GHz | 4.12 GHz, −31 % | 0.10 |
| 12 x 14 mm, the same | 4.54 GHz | 2.93 GHz, −35 % | 0.08 |
| 5 x 12 mm, lines 1 mm, on 1.55 mm of εr 4.4 | 3.33 GHz | 2.92 GHz, −12 % | 0.10 |
| 10 x 12 mm, the same | 4.08 GHz | 3.00 GHz, −26 % | 0.11 |

The last column takes only frequencies at which the stub is less than 0.04 wavelengths wide (in the dielectric). So there is no frequency below which the plain joint is good. The two thin lines run side by side, so the model of coupled lines has a part in these numbers;
nobody has separated the two, and only mom25d was asked. **What to do:** leave such a place to a field solver.

**Our converter had switched off circuitRF's model of tees and crosses (found and repaired on 2026-12-29).** These parts have arms in circuitRF. If they end exactly at the edge of the junction, circuitRF takes the part for plain lines, as its manual says,
and that is how we wrote them. Now they are 0.1 µm longer. **Make circuitRF schematics with tees or crosses again.** What was written here before about circuitRF's tee was about our files. Median \|dS\|, before and now:

| Circuit | Compared with | circuitRF before | circuitRF now | Qucs-S |
| --- | --- | --- | --- | --- |
| `double-folded-stub`, two tees | mom25d | 0.262 | 0.235 | 0.291 |
| `bandstop-stubs`, three tees | mom25d | 0.202 | 0.169 | 0.114 |
| [`format-test`](../circuits/format-test/README.md), two tees | mom25d | 0.040 | 0.067 | 0.103 |
| [`open-stub`](../circuits/open-stub/README.md), one tee | mom25d | 0.045 | 0.150 | 0.050 |
| four crosses alone, three boards | mom25d | 0.11 to 0.34 | 0.04 to 0.06 | 0.03 to 0.04 |
| five tees alone, three boards | mom25d | 0.03 to 0.05 | 0.04 to 0.08 | 0.04 to 0.05 |

- The translation is right now: the parts have the arms that circuitRF's manual asks for.
- For a cross the model is much better than none. **For a tee on common boards (0.5 to 1.6 mm thick) circuitRF's model is slightly worse than none, against mom25d.** On 0.127 mm alumina it is better: lines of 0.1219 mm, the branch
  begins 53 to 57 µm inside the edge of the main line in mom25d, 62 µm in circuitRF, 54 to 56 µm in Qucs-S, and 0 without the model.
- mom25d with the fine mesh gives the same for these single parts within 0.004. A second method, openEMS, was run for one tee with an open stub of 2.3 mm on that alumina: zero at 12.57 GHz, mom25d 12.63, Qucs-S 12.80, circuitRF 12.83 (before 12.49).
  Both circuit models are higher mainly because their lines have an effective εr of 6.57 to 6.58 at 13 GHz, mom25d 6.73.

**A square bend** (0.1219 mm lines on 0.127 mm of εr 9.9, 5 to 20 GHz, 2026-12-29) is electrically shorter than its centre line, by 61 to 70 µm in mom25d, about 54 µm in circuitRF and about 85 µm in Qucs-S. So the models err to opposite sides, and neither far.
By an estimate, not a simulation, this makes about 0.2 GHz between them on the double folded stub. With the tees repaired, 0.15 to 0.2 GHz is what is left there of 0.5. Hertzon 3D gave no usable result: the bend ran out of memory at 48 GB.

**A step whose lines share an edge** has more inductance than a centred one of the same widths, for the current has further to go to the side. Found with mom25d on 2026-12-29 (0.508 mm, εr 3.66, 1 to 7 GHz, normal and fine mesh within 2 pH):
57 to 64 pH more from 1.112 to 3.0 mm, and 1 to 3 pH from 1.112 to 0.909 mm. `MSTEP` of Qucs-S has no offset. So for the small steps at coupled lines its error does not matter; for a step of 1 to 3 or more it does. [Wadell's formula](literature.md#a-correction-to-wad91), after Hoffmann, gives 71 to 73 pH and 4 pH; `from-qucs` prints its low-frequency value in a NOTE.
In a Qucs-S schematic from a layout it is an inductor. Against mom25d (normal mesh, 1 to 8 GHz, two lines of 10 mm) that lowers the median \|dS21\| from 0.052 to 0.026 for 3.0 to 1.112 mm, but \|dS11\| gets worse at worst, 0.038 for 0.019.
For 1.112 to 0.6 mm it changes little: 0.041 to 0.037, less than the other differences between the two.

**circuitRF's `recognize` makes lines too long at a step that is not centred:** by half of the way sideways, each. `rfsolve` takes that off again (2026-12-29). Before, a schematic from such a layout had it, or was refused: 0.128 mm on each line at 1.112 to 0.6 mm.

**A line at 45 degrees between two others** becomes a straight line as long as its middle in our schematics, without a model of its two corners. In circuitRF's field solver each corner makes the path 0.08 to 0.12 mm shorter (1.112 mm on 0.508 mm of εr 3.66, 2 to 10 GHz, 2026-12-30), about 0.2 board heights.
mom25d gave about 0.07 mm with the coarser cells it had until 2026-12-30, once [its error along the slanted edge](#traps) is taken off. The largest \|dS\| of the simple model up to 10 GHz was 0.03 to 0.06 in circuitRF for a way to the side, round a corner, a short cut of 1.4 mm and an arc of 4 mm radius. Only this one board was tried.

## Field effect transistors in several programs

Checked on 2026-12-29 with a made-up amplifier: S-parameters at 1, 3 and 5 GHz, at the operating point, in Qucs-S, circuitRF and ngspice (from the KiCad schematic). All three agree to four digits with an n-channel junction FET, and with a MOSFET of level 1 without an oxide, with overlap and with junction capacitances. The exceptions:

- **`Tox` of a MOSFET, the gate capacitance.** Qucs-S and ngspice agree (within 1e-4); circuitRF is up to 0.45 away at 5 GHz, where \|S21\| is 0.94. circuitRF calculates with the charge of the channel instead of Meyer's capacitances, and says so in its manual. Which one is nearer to a real transistor was not checked.
- **`Tox` = 0** means no gate capacitance. Qucs refuses it, so an oxide 1 m thick is written there. LTspice takes a usual value if none is written, so the 0 is always written.
- **`M` of a junction FET** (grading of its capacitances): ngspice takes 0.5 for every value, without a word. The KiCad sheet says so.
- **`Mjsw`** is 0.5 if not stated, as in level 1 of SPICE. The blank parts of Qucs-S and circuitRF have 0.33, so it is always written there.
- circuitRF has no 1/f noise (`Kf`, `Af`) for the junction FET.

## Microstrip parts for LTspice

LTspice has no microstrip parts. `rfsolve/ltspice/rf_microstrip.lib` has ours, made of its lines, L, C and R, from the published formulas named in its head. Three parts have constants that we fitted to mom25d: the step, the tee and the cross.
Written for LTspice 26.1.1. [Our comparisons are not shown](commercial-programs.md), to respect its licence. What to expect, from the formulas alone:

- **Good for a first look, not for the design of a filter** with several tees, open ends and lines at one fixed speed: the errors add up. Use a field solver or another circuit simulator for that, and compare on your own computer.
- The main limit is the fixed speed: a real microstrip line gets slower with frequency. LTspice's line cannot. Set `board_f0` to the frequency that matters.
- The three fitted parts are good on the boards that they were fitted on (0.127 to 1.6 mm thick, εr 3.5 to 9.9). mom25d cannot be an independent proof for them, because they come from it.
- R, L, C, transformers, ideal lines, diodes and transistors are LTspice's own.
- LTspice takes neither a ring of inductors without resistance nor a node without a path for direct current. So each inductor has 0.1 mΩ, and each node 10⁻¹¹ S to ground (`.options gshunt`).
- LTspice writes its settings anew at every run. Several at once lose the answer to its question about usage data, and it then waits for ever behind an invisible window. `rfsolve` gives it read-only settings of its own.
- **The old LTspice XVII under Wine** (10.0, seen 2027-01-01) refuses a file that lies directly in Wine's own folder (`WINEPREFIX`): "Directory … no longer exists", again in a window that nobody sees. Folders below it are fine. Until that day `rfsolve` did this at its first start, and waited for minutes at every call. To see such a window: `xvfb-run`, and `import -window root` on its display.
- XVII writes a part T1 of ours as `XT1` into its netlist, newer versions as `X§T1`. `rfsolve` reads both.

The data of the fits is in the shared artifact folder, `microstrip-for-ltspice/2026-12-29/`.

## A solder mask on the copper

It lowers the frequency, more on a thin board and between coupled lines. A mask of 0.02 mm, εr 3.8, tan δ 0.02 (typical values, not of one product), found on 2026-12-29:

| Circuit | Board | Static calculation | mom25d |
| --- | --- | --- | --- |
| [`coupled-line-filter`](../circuits/coupled-line-filter/README.md), 5.7 GHz | 0.508 mm, εr 3.66 | −1.3 to −1.6 % | −1.4 % |
| [`filter-29ghz`](../circuits/filter-29ghz/README.md) | 0.254 mm, εr 2.2 | −4.2 to −4.8 % | −5.0 % |
| line of 50 ohm | 1.6 mm, εr 4.4 | −0.5 % | not converged |

- In the filters the loss grows by 0.2 to 0.3 dB in mom25d. With 0.04 mm the static calculation gives −2.2 to −2.6 % and −6.6 to −7.4 %.
- The static calculation solves the field in the cross section of the lines, for each part of the filter. The first number is for copper without thickness, the second for copper of 35 µm (0.018 mm at 29 GHz) with the mask over its edges too. A grid twice as fine changes εr by less than 0.001.
  The two methods agree on a plain line: 0.02 to 0.6 mm of cover raise the effective εr by the same within 0.006.
- Real masks are not flat, and thicker beside the copper than on it. Nothing here was measured.
- **mom25d needs small cells for a thin layer on the copper.** With the usual cells of `--quality normal` the filter at 5.7 GHz went *up* by 1.7 % and the open stub on FR-4 by 7 %: wrong in sign, and without a warning. The filter needed cells of a fifth of the usual size.
  So the solvers here still get no mask, and `rfsolve convert` refuses one [unless it may leave it out](../rfsolve/README.md#translate-layouts-into-other-programs).

## Hertzon

**Since 0.5 the planar solver has two kinds of board** (seen with 0.5.7, 2026-12-31). The setup option *Board* is "As drawn" unless a project says otherwise: the board and its ground end at their outline. "Infinite" is the way of 0.4 and of our other planar solvers.
`rfsolve` asks for "Infinite" since that day. With it, 0.5.7 gives the numbers of 0.4.30: largest \|dS\| 0.0037 on five circuits.

*How to notice "As drawn":* a phase that no other solver has. The 30 mm of [`line-50ohm`](../circuits/line-50ohm/README.md) are 15.7° longer at 6 GHz, as if each port stood 0.7 mm further out, and \|dS\| from mom25d is 0.27 instead of 0.03. The cause was not looked for; its ports are not the same.
The −3, −10 and −20 dB frequencies move by 1 % or less, closer to the published values on [`patch-gerber`](../circuits/patch-gerber/README.md) (+0.2 instead of +0.3 to +0.6 %) and [`lowpass-sheen`](../circuits/lowpass-sheen/README.md) (−1.0 to +0.3 instead of −1.6 to −0.3 %). So it may be the better model of a real board, but not of the phase between our ports.
*Correction:* a version of this page of the same day called 0.5.7 closer to the published values, without saying that this was another kind of board.

[Hertzon](https://github.com/c8501024/Hertzon) 0.4.29 brings two solvers: its own planar method of moments (`hertzon`) and EMerge with an adaptive mesh (`hertzon-fem`). The planar one,
with 4 threads, against mom25d (\|dS\|):

| Circuit | Time | Median | Largest |
| --- | --- | --- | --- |
| 50 ohm line | 12 s | 0.015 | 0.038 |
| Open stub | 17 s | 0.022 | 0.046 |
| Impedance step | 19 s | 0.022 | 0.053 |
| Patch antenna | 5 s | 0.016 | 0.117 |
| Stub filter | 16 s | 0.061 | 0.200 |
| 5.8 GHz filter | 14 s | 0.041 | 0.176 |
| 29 GHz filter | 8 s | 0.076 | 0.245 |

As close to mom25d as circuitRF is, and much faster on large copper: 16 s instead of 110 min for the stub filter. Limits: open boards only, a ground without
loss, smooth copper, no vias from `rfsolve` yet. Memory grows with the bandwidth and the square of the unknowns, because a wide sweep keeps 7 to 11 full matrices. The
low-pass filter (13,700 unknowns, 3 GB each) ran out of memory at 16, 24 and 48 GB, the last after 19 minutes. mom25d solves it in 45 s: use that.
Without a limit it goes on until the computer has nothing left: at 57 GB Linux stopped it and the desktop session with it (2026-12-30, [`lowpass-gds`](../circuits/lowpass-gds/README.md), 0.1 to 6 GHz).
`rfsolve` sets a limit since then. If you start Hertzon yourself: `systemd-run --user --scope -p MemoryMax=16G -p MemorySwapMax=0 hertzon ...`

**circuitRF asks first.** Version 1.11.8 estimates its memory, also against a limit that is set for it, and refuses what does not fit. `circuitrf em board.cem --dry-run` gives the estimate alone, in a second:
for the same filter 25,416 unknowns, 29 GB and 5 min for each frequency point. `"AcceleratedSolve": true` at the top level of the `.cem` (inside `PlanarMesh` it does nothing, without a word) brings that to
at least 6 GB, but it warns that preparing each point may take many minutes on fine lines. Not run to the end here.

**The 3D solver is worth its time on small, high-frequency circuits,** and it is the only 3D one here that takes the metal box.

| Circuit | Time | EMerge, fixed mesh | Result |
| --- | --- | --- | --- |
| 5.8 GHz filter | 4 min | 16 min | \|dS\| from mom25d 0.16, 0.38 (EMerge 0.31, 0.59) |
| 29 GHz filter | 4 min | 30 min | \|dS\| from mom25d 0.06, 0.38 (EMerge 0.20, 0.61) |
| Diplexer in its box | 5 to 10 min | not possible | −20 dB points [within 0.11 GHz of mom25d with the normal mesh, 0.41 GHz with the fine one](../circuits/diplexer-kband/README.md) |
| Impedance step, from 0.5 GHz | 33 min | 6 min | \|dS\| from mom25d 0.07, 0.14 (EMerge 0.04, 0.06) |

On the 29 GHz filter its median \|dS\| is 0.060 from mom25d,
0.092 from circuitRF and 0.098 from Hertzon's planar solver. Its own test asks for a
change below 0.02 between two meshes; 12 passes did not reach that on the filters. At low frequencies the air around the board is many times larger than
the board: the 50 ohm line from 0.5 GHz had used 19 GB and was not finished after 15 minutes with 6 threads.

## Corrected in rfsolve

`rfsolve` uses the openEMS and EMerge runners of RFsim. The rows about RFsim and Qucs-RFlayout are possible contributions to those projects.

| Where | What was wrong | What it did | Now |
| --- | --- | --- | --- |
| RFsim, openEMS | FR-4 loss as a fixed conductivity, right only at the middle of the sweep | low-pass filter: \|S21\| 0.83 instead of 0.98 at 0.1 GHz | a Debye material with constant tan δ |
| RFsim, openEMS | cell size from the wavelength only: 1.7 mm for lines of 1 mm | stub filter: 7 dB wrong at 2 GHz, Z0 46 Ω | cells also follow the narrowest lines, and grow away from copper |
| RFsim, EMerge | a curve with few poles through the solved frequencies | stub filter: −20 dB at 1.05 GHz, where the solver itself had about −0.5 dB | only the frequencies that were solved |
| Qucs-RFlayout | positions are rounded: gaps of 0.35 um between parts | one filter became three pieces of copper | gaps below 2 um are closed |
| Qucs-RFlayout | knows only nets that Qucs names by itself, and goes by how a symbol is turned, not by its pins | a schematic joined by names: four pieces of copper instead of two; bends that do not bend | a wire in place of each name; the board is refused if parts lie apart or over each other |
| RFsim, openEMS | no correction for the field at the edge of narrow copper: a line acts wider than drawn | RO4350B line: 46.3 Ω instead of 50.2 (mom25d) | copper drawn narrower by a third of the edge cell, mesh lines beside each edge: 49.8 Ω |
| RFsim, openEMS | mesh lines are graded only where the space is wider than the largest cell. On a thin board up to about 4 GHz that leaves a cell of 4 mm beside one of 0.3 mm | 50 Ω line on 0.508 mm RO4350B, 1.4 to 3.4 GHz: 21 Ω and εeff 14.6. [`branch-line`](../circuits/branch-line/README.md): median \|dS\| to mom25d 0.636 | more mesh lines where a cell is over twice as wide as the one beside it: 49.6 Ω, εeff 2.94, median \|dS\| 0.042. 1.0 to 2.6 times the cells. A result whose εeff is above that of the board is not kept |
| RFsim, openEMS | four equal cells in the height of every board: 0.39 mm on 1.55 mm of FR-4 | a line of 0.345 mm: [6 % too little inductance](#traps), a low-pass 4.8 % too high | a mesh line close above and below the copper |
| RFsim, openEMS | of several mesh lines that are close, for example at a port and at the copper under it, one is kept, and it can lie beside the edge of the copper: 3 nm in [`attenuator-10db`](../circuits/attenuator-10db/README.md), 18 µm in `format-test`, 34 µm in `coupled-line-filter` | an edge without its own line carries no current, and the wave is slow. `attenuator-10db`: εeff 3.24, \|S21\| right, its phase 22° off at 6 GHz | a line exactly on every copper edge, and its close neighbours dropped: εeff 2.94, phase 0.3° off, median \|dS\| to mom25d 0.033 instead of 0.067 (EMerge: 0.019). `format-test`: 0.013 instead of 0.207; `lowpass-measured`: 0.031 instead of 0.052; [`coupled-line-filter`](../circuits/coupled-line-filter/README.md): band edges within 0.4 % of mom25d, before 3 % off |
| openEMS | its series formula for an inductor integrates twice, and rounding leaves a voltage that never decays | 4 nH: 2.33 times the power out, and no end after 45 minutes | the parallel formula with 5 fF: [right from 1 to 20 nH](#traps) |
| mom25d 0.2.0 | grid lines come only from copper edges along x and y, and the grid ends at the last one | [copper that goes further with a round or slanted end is cut off](#traps), without a word | a grid line at the outer limits of the copper |
| RFsim, EMerge | the lines that `rfsolve` adds at the ports were rounded: steps of 5 nm in the outline | EMerge stopped with "Could not create line", for example on `wilkinson` | corners closer than 0.1 µm become one |
| RFsim, EMerge | the face of a port is 10 board heights wider than its line on each side, whatever is beside it. On [`wilkinson`](../circuits/wilkinson/README.md) two ports are 4 mm apart, and their faces of 11 mm lay over each other | EMerge found no mode at port 2 and stopped: "You assigned the wrong materials to geometries" | each face ends just before the middle to its neighbour (`emerge_ports.py`): Z0 48.0 Ω there, 48.9 Ω at the port with room |
| circuitRF | its reference plane is one mesh cell inside the pad | wrong phase; impedance step \|dS\| 0.241 | plane read from its log and moved: 0.011 |
| circuitRF | `rfsolve` wrote `"Auto": true` into the mesh settings, and then circuitRF takes no notice of `CellsPerWavelength` and `EdgeCells` (1.11.8, found on 2026-12-30) | `--quality fast` and `fine` had the mesh of `normal`, so a "check with a finer mesh" checked nothing | `fast` and `fine` switch it off. Median \|dS\| from `normal`, on `open-stub`, `line-50ohm`, `bandstop-stubs`, `coupled-line-filter` and `filter-29ghz`, 9 frequencies each: 0.001 to 0.004 and 0.000 to 0.008, largest 0.024. Results with `normal` are the same as before |
| Fieldforge | a board with one port gets a second one | patch: power 22.6 | the extra port is left open |
| Fieldforge | its ports add a short piece of wall | about 0.3 nH at each port | measured with two extra lines and removed |

## EMerge 3

Found on 2026-12-31 with EMerge 3.1.0 and its solver SPARTA. `rfsolve` works with EMerge 2 and 3, and 3.1.1 is the tested version since 2027-01-02, with [the same results as 3.1.0](updates.md#moved).

- **It needs smaller elements at the copper edges than EMerge 2.8.9.** [`lowpass-gerber`](../circuits/lowpass-gerber/README.md), 1.55 mm of FR-4, copper: the frequency where \|S21\| is −3 dB, and its error against the measured 2.817 GHz. 3.1.0 from the exported script (points 0.15 GHz apart), 2.8.9 from `rfsolve run` (0.075 GHz apart):

  | EMerge | Elements at the edges | Tetrahedra | −3 dB | Error in frequency |
  | --- | --- | --- | --- | --- |
  | 2.8.9 | 0.775 mm (0.5 board heights) | 79,133 | 2.877 GHz | +2.1 % |
  | 3.1.0 | 0.775 mm | 91,151 | 2.924 GHz | +3.8 % |
  | 3.1.0 | 0.55 mm (0.35 board heights) | 162,482 | 2.877 GHz | +2.1 % |
  | 3.1.0 | 0.4 mm | 272,574 | 2.880 GHz | +2.2 % |
  | 3.1.0 | 0.3 mm | 449,335 | more than 54 GB | |

  Perfect metal in place of copper gives nearly the same (2.956 GHz at 0.775 mm), so the metal is not the reason. EMerge settles about 1.6 % above mom25d here (2.834 GHz); why is open.
- **`normal` takes 0.35 board heights since then.** Median \|dS\| over the band to mom25d 0.2.0 and to Hertzon 0.5.7 (complex, linear, no unit), on the circuits where the two versions differed most:

  | Circuit | 2.8.9, old mesh | 3.1.0, old mesh | 3.1.0, new mesh | Time, 2.8.9 and 3.1.0 new |
  | --- | --- | --- | --- | --- |
  | `bandstop-stubs` | 0.211, 0.170 | 0.287, 0.250 | 0.192, 0.142 | 431 s, 150 s |
  | `lowpass-gerber` | 0.056, 0.066 | 0.075, 0.086 | 0.056, 0.054 | 858 s, 207 s |
  | `stub-measured` | 0.266, 0.219 | 0.252, 0.248 | 0.141, 0.153 | 829 s, 298 s |
  | `coupled-line-filter` | 0.244, 0.264 | 0.399, 0.422 | 0.333, 0.356 | 1399 s, 812 s |
  | `lowpass-gds` | 0.027, - | 0.044, - | more than 46.8 GB | 2588 s, - |

  mom25d and Hertzon are 0.06 apart on the first four. So EMerge is a [second opinion](howto.md#choose-a-solver) for such circuits, no more. If it runs out of memory, take `--quality fast`: larger elements, and fewer frequencies.

- **It can use the port mode of another frequency, without a word.** It first solves each port at the mean of all frequencies. If that is one of the list but for rounding, 3250000000.0000005 and 3250000000.0 Hz, it takes the
  slope between the two, which is noise, for the change of the mode with frequency. It then holds the mode for one below cutoff, and keeps the mode of the middle for the frequencies that follow.
  - **What it did:** [`line-50ohm`](../circuits/line-50ohm/README.md), 21 points from 0.5 to 6 GHz: \|S21\| −8.9 instead of −0.06 dB at 0.5 GHz, and −0.83 instead of −0.65 dB at 6 GHz.
  - **When:** with `np.linspace(0.5, 6, N) * 1e9` for N = 19, 21, 37 and 41 on Python 3.12 and 3.13, for N = 29 and 39 on 3.10 and 3.11, and for no other odd N up to 41: since 3.12 `sum()` rounds in another way, and EMerge takes the mean with it. So an example that shows the fault on one computer may not on another. Only a port whose face has more than one material is hit, as with every microstrip.
  - **How to notice it:** for each port, `available_modes` holds modes by wave number `k0`; each mode must have that same `k0`.
  - **What to do:** give the frequencies in whole Hz, evenly spaced. `rfsolve` repairs the slope (`predicted` in [`emerge_ports.py`](../rfsolve/core/emerge_ports.py)) and stops if a mode belongs to another frequency.
  - **Not known before, as far as we can see** (looked on 2026-12-31): nothing in the issues, pull requests and discussions of EMerge, and the same code in all its branches and in the branches of its 38 forks that have this function. The nearest is pull request
    [82](https://github.com/FennisRobert/EMerge/pull/82), for a mean that is exactly one of the frequencies. Reported on 2026-12-31 as [issue 121](https://github.com/FennisRobert/EMerge/issues/121).
  - **Repaired in 3.1.1**, by pull request [122](https://github.com/FennisRobert/EMerge/pull/122). Tried on 2027-01-01 from its source (72b327f), before it was on PyPI, and again on 2027-01-02 with the package from PyPI: no wrong mode with 19, 21 and 41 points, where 3.1.0 has 9, 10 and 20. It also finds the mode at 0.1 GHz in a
    sweep of 5 points up to 10 GHz, which 3.1.0 replaces by the one of 2.575 GHz. `rfsolve` still uses 3.1.0 with its own repair.
- **Memory:** it builds the equations of all frequencies before it solves the first one. `run_sweep(frequency_groups=4)` holds four at a time. `rfsolve` does this.
- **`WavePort`, new in version 3, was no better here** than `ModalPort` on the 50 ohm line: one bad point at 3.25 GHz, and three times the time. We keep `ModalPort`.
- **It limits S-parameters to what is physical, by default** (`mw_cap_sp_single` and `mw_cap_sp_col`, in version 2 too). A sum of power of 1.000 is therefore no proof that a result is right.

## openEMS threads

**`rfsolve` gives openEMS 4 threads,** whatever the size of the model; `--threads` changes that. More are hardly ever worth it: openEMS waits for the memory, not for the processor, as far as we can tell. The measurements:

On the [stub-measured board](../circuits/README.md#measured-circuits-not-in-the-repository), `fast`, 0.5 to 4 GHz with 201 points, one run each on a lab computer with 20 threads and nothing else running, 2026-12-30:

| Threads | Time |
| --- | --- |
| 4 | 2369 s |
| 8 | 2422 s |
| 16 | 2640 s |

A second set of runs on another lab computer (20 threads, a fleet worker, same board and settings, 2026-12-30 overnight):

| Threads | Time |
| --- | --- |
| 2 | 3306 s |
| 4 | 2751 s |
| 8 | 2733 s |
| 16 | 3063 s |

The two computers are not the same speed: 4 threads took 2369 s on the first and 2751 s on the second. Compare the counts within one computer. On the second, 4 and 8 are about equal, 2 is 20 % slower and 16 is 12 % slower. More threads did not help on this model; the cause is not measured. The runner of RFsim by itself takes 4 threads below 150 000 cells and 8 above. Each time is one run, not a mean. Before b11b2d4, `rfsolve run --threads` was ignored for openEMS, so the earlier runs of this kind used the runner's own choice.

**On some processors 8 threads are much slower than 4** (2027-01-02, openEMS 0.0.36.post1.dev142, RFsim 5143601). [`lowpass-sheen`](../circuits/lowpass-sheen/README.md), 2 to 20 GHz, normal mesh, 299 367 cells, one run each, wall time of the whole program in seconds:

| Threads | i7-12700H | i9-13900H | Core Ultra 7 255H, first computer | the same processor, second computer |
| --- | --- | --- | --- | --- |
| 1 | 54 | 49 | 54 | 54 |
| 2 | 35 | 34 | 38 | 47 |
| 4 | 26 | 26 | 43 | 42 |
| 6 | 26 | 26 | 54 | 47 |
| 8, the choice of RFsim's runner here | 26 | 26 | 63 | 51 |

On `patch-gerber` (2.2 to 2.7 GHz) 4 threads were faster than the runner's own choice on all three computers tried: 59 instead of 67 s (i7-12700H), 50 instead of 62 s (i9-13900H), 96 instead of 113 s (Core Ultra 7 255H).
On a Core Ultra try `--threads 2` as well. The cause is not measured; that processor has no hyper-threading, and two kinds of slower cores beside its six fast ones.

**Large models do not need more either** (2027-01-02, same versions). Speed of the engine in million cells per second (MC/s, more is faster), with 4 / 6 / 8 threads. Runs of 26 s that were then stopped, median of the one to six readings that openEMS gave in that time, one run each:

| Model | Million cells | i7-10870H | i7-12700H | i9-13900H | Ryzen 9 8945HS | Core Ultra 7 255H | i7-9750H |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `lowpass-sheen`, fine | 0.71 | 85 / 85 / 75 | 167 / 173 / 165 | 172 / 170 / 156 | 153 / 162 / 156 | 140 / 152 / 154 | 71 / 71 / 70 |
| `diplexer-kband` in its box, normal | 1.1 | 64 / 61 / 59 | 115 / 121 / 118 | 116 / 121 / 114 | 115 / 125 / 121 | 114 / 134 / 114 | 59 / 59 / 59 |
| `filter-29ghz`, fine | 2.2 | 67 / 66 / 65 | 102 / 107 / 110 | 100 / 110 / 103 | 103 / 109 / 111 | 112 / 122 / 101 | 65 / 67 / 67 |
| `diplexer-kband` in its box, fine | 3.4 | 73 / 72 / 73 | 97 / 99 / 99 | 93 / 99 / 94 | 107 / 110 / 116 | 111 / 109 / 107 | 71 / 71 / 71 |

8 threads against 4 here: from 11 % slower to 9 % faster. The largest gain on any of these laptops was 13 % less time, for the small `lowpass-sheen` above (normal mesh) on the Ryzen: 26 s, not 30 s. 6 were up to 18 % faster on one computer, mostly 0 to 10 %. These are laptops; the author of RFsim measured 43 % more speed with 8 threads than with 4 on a desktop i7-12700K (1.62 million cells), so try `--threads 8` on a desktop computer.

## Traps

- **Sonnet accepts a component that it does not understand.** A project written by a program, with a wrong word for the kind of a component or of its terminal width, gives only a `Project File Warning`; em then solves something else and ends with status 0 (em 19.54.2026, 2027-01-02).
  **What to do:** read the output of `em -v` for that warning. `rfsolve` takes it as a failure.
- **Sonnet does not solve a project twice in the same folder:** `Project must be cleaned before it can be analyzed` (em 19.54.2026). Run `soncmd -clean my_filter.sonx` first; it takes away the saved data of that project, not the `.s2p` beside it. `rfsolve` does this for its own copies.
- **openEMS must run long enough.** Stopping when the energy is down by 40 dB (1e-4) left a ripple of several dB in everything below −40 dB. `rfsolve`
  waits for 60 dB, for twice the time; `--quality fast` does not.
- **Qucs-S stops its DC solution early.** With its usual `reltol` of 0.001 the node voltages looked right, but the capacitances of a transistor were those of an earlier step: \|S21\| of an oscillator at 1.1 GHz
  was wrong several times over. With 1e-5 or less it agrees with circuitRF (median \|dS\| 5e-5). `rfsolve` writes 1e-6; set it in your own sheets too.
- **Qucs takes the outer base-collector capacitance of a transistor at 0 V.** `Xcjc` splits `Cjc` into an inner and an outer part. The outer one, `Cjc (1 - Xcjc)`, does not follow the bias: at −10.2 V Qucs still used the full 41.3 fF. Seen in 26.2.0 on
  2026-12-29. There is no parameter to repair it, so `rfsolve convert` warns. circuitRF does not have this fault.
- **circuitRF finds no operating point if lines, inductors or vias form a ring.** Two microstrip lines side by side, as at the emitter of an amplifier, are both shorts at direct current. circuitRF
  then writes 0 V everywhere, says `Converged 0` in the file only, and works out S-parameters for a transistor without current, wrong by up to 6.1 of 6.4 (2026-12-29). 0.001 ohm in series with one of them cures it: 2.1761 V, the same as Qucs-S.
  `rfsolve convert` names the part that closes the ring, in the report and on the sheet.
- **An ideal transformer at direct current** is not the same everywhere: in Qucs-S its windings are shorts, circuitRF, LTspice and the subcircuit for KiCad pass the voltage by the ratio. What Genesys does is not known here.
  With diodes or transistors beside it the operating points differ (2026-12-29).
  A real transformer has inductance: in KiCad take two inductors and the coupling `K` of ngspice, in circuitRF `Mutual`. Checked in ngspice, 2 to 1 between 50 ohm: with 1 µH at the secondary and K = 1 the output is that of the ideal part (0.400) at 100 MHz, about half
  of it (0.213) at 1 MHz, and 0 V at direct current.
- **Names that crash or stop Qucs.** An equation named `lin` crashes `qucsator_rf`, because `Type="lin"` then means that equation; other words of its settings may do the same. A net label with a space makes `qucs-s -n` open a window and wait. `rfsolve` renames both.
- **EMerge memory.** 115,000 tetrahedra took 27 GB. A limit of 24 GB stopped it.
- **Fieldforge** solves a closed metal box. Its box resonances are real for the box and absent on an open board.
- **Fieldforge draws lines in whole cells**, and a line in the middle of an odd number of cells can only be 1, 3 or 5 cells wide. This matters more
  than a fine grid. The stub filter has lines of 1.04 and 1.08 mm between ports of 2.79 mm. Cells across the port, and \|S21\| at 2.02 GHz:

  | Cells | 5 | 6 | 7 | 8 | 10 | mom25d |
  | --- | --- | --- | --- | --- | --- | --- |
  | Narrow lines drawn as | 0.56 mm | 0.93 mm | 1.19 mm | 0.70 and 1.39 mm | 1.11 mm | |
  | \|S21\| | −22.7 dB | −17.1 dB | −12.8 dB | −13.8 dB | −12.0 dB | −12.7 dB |

  `rfsolve` picks a grid that draws the narrow lines exactly if one of eight does, else within about 4 %, and warns when none does. On the 29 GHz filter that
  cut the largest \|dS\| from circuitRF from 1.00 to 0.63, for twice the time. On the stub filter it took 4.6 times as long and gained little: the
  −20 dB point is now that of circuitRF and openEMS, the magnitudes agree as before, and the phase is further away from the others.
- **mom25d and the place of a hole** (repaired on 2026-12-29). Its grid has no lines at a via: the current enters the cells inside the hole, or the one cell around it. A small move was lost or became a jump to the next cell.
  `rfsolve` now puts grid lines through each hole, up to 20 of them. Both holes of [`shorted-stubs`](../circuits/shorted-stubs/README.md) moved by 0.1 mm so that both stubs are longer or shorter, shift of the centre of the −20 dB band:

  | | longer | shorter |
  | --- | --- | --- |
  | normal mesh before | −56 MHz | +376 MHz |
  | normal mesh now | −98 MHz | +119 MHz |
  | fine mesh now | −119 MHz | +124 MHz |
  | circuit model of Qucs-S, stubs 0.1 mm longer or shorter | −117 MHz | +119 MHz |

- **mom25d and a very wide band.** The [Sheen filter](../circuits/lowpass-sheen/README.md) from 0.5 or 1 GHz to 20 GHz stops with "SVD did not converge"; from 2 to 20 GHz, or 0.5 to 8 GHz,
  it works. Every solved frequency gives good numbers. The fault is in mom25d (2a9d8aa; not tried again with 0.3.0), where it makes the port data smooth over the whole band: the line impedance becomes
  negative at the low end, and its root is not a number. Begin higher or solve two bands. Not reported to its author.
  With `--quality fine` the same message stopped [`line-50ohm`](../circuits/line-50ohm/README.md) from 0.5 to 6 GHz with 201 points. That was a port line of ours that was too short, and is [repaired](#traps).
  On 2026-12-29 the Sheen filter from 0.5 to 20 GHz did finish with 201 points, but gave out 1.020 times the power at 0.5 GHz. With port lines about twice as long: 1.002.
- **mom25d, a wide line and the fine mesh.** It fits the waves on each port line in a window that ends 1.5 line widths from both ends. Our port lines were too short for that when the line is
  more than twice as wide as the board is high, and the Sheen filter stopped with "feed line too short". They are longer now, and it solves in 3 minutes.
- **Hertzon's planar solver can show a false peak.** `bandstop-stubs`, a board without dielectric loss: at 14.3 GHz \|dS\| 0.52 from mom25d and power 1.083.
  mom25d and circuitRF have nothing there. The warning in `summary.txt` finds it.
- **A box or an open board** can be the whole difference between two solvers: same circuit, on `bandstop-stubs` the band edges of mom25d move when the box is taken away. Compare solvers with the same walls.
- **Lines at 45 degrees are too long in mom25d, and long ones can be wrong in circuitRF** (2026-12-30). A line of 1.112 mm on 0.508 mm of εr 3.66 goes 3, 6 or 12 mm to the side at 45 degrees. Its electrical length less that of a straight line as long as its middle, at 2 to 10 GHz:

  | Slanted part | 4.2 mm | 8.5 mm | 17 mm |
  | --- | --- | --- | --- |
  | mom25d, normal | +0.03 to +0.04 mm | +0.25 to +0.27 mm | +0.41 to +0.51 mm |
  | mom25d, fine | −0.01 to −0.02 mm | +0.10 to +0.14 mm | +0.35 to +0.40 mm |
  | circuitRF, 20 to 60 cells per wavelength | −0.15 to −0.23 mm | −0.16 to −0.24 mm | **−0.2 to −2.6 mm** |

  - **How to read it:** the corners are the same in all three boards, so what grows with the length is the error of the mesh. In mom25d, whose edge is a staircase there, it is 3 to 4 % of the slanted length, and the fine mesh helps little.
  - **Better since later that day:** `rfsolve` gives mom25d cells of at most half the board height on slanted and round copper. The same kind of lines, extra length before → now, at 2 to 10 GHz: to the side 0.26 → 0.08 to 0.11 mm, round a corner 0.11 → 0.00 to 0.04 mm, an arc 0.18 → 0.07 to 0.12 mm. The table shows the cells before that.
  - **circuitRF's 17 mm line** is wrong by up to 2.6 mm at 10 GHz, still 1.0 mm with 60 cells per wavelength, and power out against power in looks right. Its log is the only warning: `largest neighbour size ratio` was 18 or more there, and about 7 or less in the good runs. Whether the length or the place of the edges on the grid decides was not looked into.
  - **What to do:** turn the board so that long lines run along x or y. If that is not possible, solve it in two programs and look at the phase, not only at the magnitude.
- **A pin through the board at a port** (repaired in `rfsolve` on 2027-01-01). `bandpass-9th-kicad` and `bandpass-kicad` have coaxial connectors whose centre pin goes through a plated hole. Two things shorted the port, and mom25d showed −68 to −70 dB in the pass band, without a warning:
  the hole was taken for a via to the ground, though its net is the signal; and mom25d's line behind the port, as wide as the pad, grazed the ground pads of the connector. *How to notice it:* \|S11\| of 1.00 at all frequencies, from a port that should reach a line. In a script of your own, give mom25d only the holes of the ground net, and no copper behind a port for the length of its line.
- **A trick to tell a corner from the mesh:** solve the same shape with its line longer, and a straight line of the same length each time. What stays is the corner, what grows is the mesh.
- **circuitRF: correct the reference planes before you compare the phase of two meshes.** They lie one cell inside each pad, so they move with the mesh: from 1.5 to 0.5 mm for both ports together here. Without that a finer mesh looked 15° wrong at 10 GHz. `rfsolve` reads the planes from the log.
- **mom25d and copper that ends round** (repaired in `rfsolve` on 2026-12-30). An open stub, 8 mm long with a round pad of 4.4 mm at its end, was gone completely: S21 was that of a bare line, −0.1 dB at most, and S11 −57 dB.
  Its grid ended at the last straight edge, that of the line. With a square pad it was right. Now, on `normal`, mom25d puts the notch at 3.070 GHz, openEMS at 3.000 and EMerge at 3.236 GHz, on the pad as drawn (no hole; see below). Fieldforge and circuitRF were not run on this pad.
  None of the 20 circuits here then was hit: their grids are the same as before. **Hit are** boards solved with mom25d whose outermost copper on one side is round or slanted, for example a radial stub. **How to notice it:** a result that is too good, like a line without the stub.
  Whoever uses mom25d alone adds `lay.add_rect(x, y, x, y)`, a rectangle without area, at the outer corners.
- **mom25d and the size of a round pad** (repaired in `rfsolve` on 2026-12-30). A cell is copper or not, by its middle, so a round pad on coarse cells has another size. On the open stub above (round pad of 4.4 mm, no hole, 1 to 10 GHz, 201 points, 2026-12-30), mom25d's notch depends on its largest cell. Square pad of the same size for comparison:

  | Largest cell | 0.97 mm | 0.61 mm | 0.365 mm | 0.243 mm | 0.152 mm | 0.091 mm |
  | --- | --- | --- | --- | --- | --- | --- |
  | Notch, round pad | 2.946 GHz | 3.067 GHz | 3.188 GHz | 3.198 GHz | 3.197 GHz | 3.211 GHz |
  | Notch, square pad | 3.100 GHz | 3.125 GHz | 3.176 GHz | 3.195 GHz | 3.199 GHz | 3.212 GHz |
  | Cells, round pad | 478 | 936 | 1822 | 3188 | 6740 | 19702 |

  The round pad settles below 0.365 mm, to within 0.02 GHz of the square pad. Its default `normal` cell is 0.784 mm and gives 3.070 GHz. `rfsolve` now makes the cells at most half the board height, or a twentieth of the pad if that is more.
  **How to notice it:** `fast` and `normal` disagree, and the curve jumps instead of settling. None of the circuits here has such a pad.
- **Thin curved lines.** mom25d draws copper on a rectangular grid, so a curve is a staircase. The ring of a Wilkinson divider (0.56 mm wide, feeds of
  1.06 mm, circuitRF's bundled example, copper only) at 2.4 GHz, where the circuit model gives S21 = −3.15 dB:

  | Largest cell | 1.06 mm | 0.53 mm | 0.26 mm | 0.13 mm |
  | --- | --- | --- | --- | --- |
  | \|S21\| of mom25d | −87 dB | −63 dB | −3.12 dB | −3.12 dB |

  With coarse cells the ring falls apart, and nothing warns of it. `rfsolve` now makes the cells of mom25d at most a third of the width of a curved line. The
  circuits stored here have no curves, and their results do not change.
- **openEMS and curved lines: repaired on 2026-12-30.** openEMS has a rectangular mesh, so a curve becomes a staircase. RFsim's mesh put a line at each corner point that happened to lie along x or y, some 8 µm apart, and none
  elsewhere. *How to notice it:* a very small time step, and more power out than in (1.66 times on a Wilkinson divider with a round ring). *What helped:* lines at even distances across the whole curve, exact lines only on long straight
  edges, and the full size of the copper along a curve (straight edges are drawn a third of a cell smaller, because a line lies on them; no line follows a curve). Compared with EMerge, which has triangles along the curve:

  The pad has no hole. An earlier copy of this board had a 0.8 mm hole in its middle, joined to the edge by a slit, by mistake; its numbers are not used here.

  | Open stub 8 mm long, round pad of 4.4 mm, on 0.508 mm of εr 3.66 | Notch | Notch lower than EMerge's 3.236 GHz by | Largest \|dS21\| to EMerge |
  | --- | --- | --- | --- |
  | openEMS, `fast` | 2.761 GHz | 14.7 % | 0.345 |
  | openEMS, `normal` | 3.000 GHz | 7.3 % | 0.187 |
  | openEMS, `fine` | 3.120 GHz | 3.6 % | 0.085 |
  | mom25d with [its repair](#traps), `fast`, `normal`, `fine` | 3.123, 3.070, 3.167 GHz | 3.5, 5.1, 2.1 % | 0.083, 0.123, 0.050 |

  EMerge: 21 points from 1 to 10 GHz, `normal` mesh. **A curve that sets the frequency is still 2 to 15 % off at the notch** with these meshes. openEMS `fine` is not converged: from `normal` to `fine` the notch moved by 0.12 GHz, so a finer openEMS mesh is still to be tried.
- **Parts (R, L, C)**, checked on the same divider with its 100 Ω resistor, at 2.4 GHz:

  | | S11 | S21 / S31 | S23 | Time |
  | --- | --- | --- | --- | --- |
  | circuit model of circuitRF, published | −47.5 dB | −3.15 dB | −36.4 dB | |
  | mom25d | −34.3 dB | −3.12 / −3.12 dB | −36.7 dB | 35 s for 13 points |
  | EMerge, `--quality fast` | −39.7 dB | −3.18 / −3.18 dB | −42.0 dB | 41 min |

  Without the resistor mom25d, Fieldforge and Hertzon agree on −3.1 dB, and on −6 dB for S22 and S23, as theory says. The normal mesh of EMerge needed more than 48 GB.

  With L and C: a low-pass of 4 nH, 3.2 pF, 4 nH (circuitRF's bundled "Lumped LC", its parts lined up with the lines) has its −3 dB point at 1.367 GHz in mom25d
  and 1.366 GHz in EMerge (normal mesh, 870 s). The publisher's planar solver gives 1.41 GHz, and the circuit model 1.78 GHz.
- **No open solver tried here calculates the thickness of the copper as a shape.** They take the copper as a sheet and use its thickness for the loss at most. Proof: [`coupled-line-filter`](../circuits/coupled-line-filter/README.md) (gaps between
  coupled lines, 5 to 6.6 GHz, `normal`) with copper of 0.005 and of 0.035 mm, 2026-12-30:

  | Solver | What it gets | Shift of both −3 dB edges, 0.005 to 0.035 mm | Largest \|dS\| |
  | --- | --- | --- | --- |
  | mom25d 0.2.0 | thickness, for the loss | 0 MHz | below 0.00001 |
  | circuitRF 1.11.8 | thickness, `CurrentModel` "Sheet" | 0 MHz | 0.0004 |
  | Hertzon 0.4.30, planar | thickness of a sheet with loss (`UseThickness`) | 0 MHz | below 0.00001 |
  | Fieldforge 0.1.0 | no thickness | 0 MHz | below 0.00001 |
  | EMerge 2.8.9 | no thickness: a sheet with two surfaces | 0 MHz | below 0.00001 |
  | openEMS 0.0.36 | thickness of a sheet with loss | +1.5 and +1.7 MHz | 0.017 (S21; only port 1 was driven to the end) |

  The loss does not change either: even 0.005 mm is about six skin depths at 5.8 GHz. Hertzon 3D gets the same kind of sheet, and was not run.

  **Copper as a solid, in EMerge 2.8.9:** it moves both edges up, and the upper one more, so the filter gets wider. `coupled-line-filter`, whose narrowest gaps are 0.128 mm, perfectly conducting copper, a solid on the sheet against the sheet alone (2026-12-30):

  | Copper | Lower and upper −3 dB edge, cells of 0.25 mm at the copper | The same, with cells of 0.09 mm in the narrowest gaps |
  | --- | --- | --- |
  | sheet | 5.512 and 5.894 GHz | 5.506 and 5.901 GHz |
  | 0.035 mm | +19 and +34 MHz | +25 and +38 MHz |
  | 0.070 mm | +33 and +72 MHz | +37 and +78 MHz |

  So a sheet puts this filter about 0.5 % too low and 3 to 4 % too narrow. A run has 120 000 to 160 000 tetrahedra and takes 10 to 22 minutes. *Tricks:* let the solid begin 0.6 mm inside the ports, so that the ports still see the sheet that they were made for.
  Do not refine all the copper: with 0.127 mm EMerge stopped with "ModalPort is not properly configured. No modes are defined", also for the plain sheet, and 0.06 mm in the gaps needed more than 26 GB.

  **The cheap way, two sheets joined by vias, in mom25d** (a layer of air as thick as the copper between them) is right for 0.070 mm, and not good enough for 0.035 mm:

  | Copper | Shift against 0.005 mm with the same vias |
  | --- | --- |
  | 0.035 mm | −1 to +11 and +23 to +31 MHz, by the mesh and the number of vias |
  | 0.070 mm | +24 to +31 and +72 to +79 MHz |

  Compare only runs with the same vias: they change the grid, and that alone moves the edges by some MHz. `fast` cannot be used for it: with 0.035 mm the passband came out 10 dB too low.
  **What to do:** agreement between these solvers says nothing about thick copper. For narrow gaps use a solver that takes the copper as a solid, or a measurement.
- **openEMS and inductors** (repaired in `rfsolve`). Before the repair, one part in a 50 ohm line, `--quality fast`, \|S21\| against circuit theory (package included):

  | Part | 0.5 GHz | 1.5 GHz | 3 GHz | 5 GHz |
  | --- | --- | --- | --- | --- |
  | 100 Ω | −6.03 (−6.02) dB | −6.04 (−6.02) dB | −6.03 (−6.02) dB | −6.08 (−6.03) dB |
  | 1 pF | −10.27 (−10.45) dB | −3.08 (−3.17) dB | −0.93 (−0.91) dB | −0.35 (−0.25) dB |
  | 4 nH | **−0.86 (−0.09) dB** | **−0.29 (−0.65) dB** | **−1.28 (−2.16) dB** | −4.58 (−4.45) dB |

  The energy does not die away: with the stricter end of `normal` the 4 nH line was not finished after 45 minutes, and the low-pass reached its limit of
  2.4 million time steps. mom25d is within 0.3 dB for all three parts.

  **The cause is openEMS's formula for a series part** (found on 2026-12-30). `operator_ext_lumpedRLC.cpp` calculates a pure series inductor from the differentiated
  equation, L·I″ = V′, so it integrates twice. A constant voltage with a steady current then never decays, which a real inductor does not allow. In exact arithmetic
  this state does not arise; the rounding of single precision makes it. The element calculated alone, with a pulse and a time step like those of the run, keeps a false
  voltage of 3e-4 V in single and 1.5e-6 V in double precision; the full run shows 1e-4 to 1e-3 V. The same 4 nH through openEMS's *parallel* formula, which integrates
  once and needs a small capacitance, is right (`--quality fast`, mesh of 2026-12-30; largest sum of \|S\|² over the band, which must not exceed 1):

  | 4 nH as | 0.5 GHz | 1.5 GHz | 3 GHz | 5 GHz | Sum of \|S\|² |
  | --- | --- | --- | --- | --- | --- |
  | series part | −0.25 dB | −0.16 dB | −1.81 dB | −3.70 dB | **2.33** |
  | series part with 1 Ω | −1.68 dB | −0.15 dB | −1.71 dB | −3.64 dB | **1.24** |
  | parallel part with 10 fF | −0.09 dB | −0.69 dB | −2.31 dB | −4.21 dB | 1.000 |
  | parallel part with 20 fF | −0.08 dB | −0.69 dB | −2.36 dB | −4.44 dB | 0.999 |
  | circuit theory, package included | −0.09 dB | −0.65 dB | −2.16 dB | −4.45 dB | |

  **The repair, in `rfsolve` since 2026-12-30:** each inductor goes through the parallel formula with 5 fF beside it. \|S21\| against mom25d (`normal`):

  | Board, 50 ohm line | 0.5 GHz | 1.5 GHz | 3 GHz | 5 GHz | Sum of \|S\|² | Time |
  | --- | --- | --- | --- | --- | --- | --- |
  | 1 nH, `fast` | −0.02 (−0.03) dB | −0.09 (−0.10) dB | −0.26 (−0.27) dB | −0.51 (−0.62) dB | 1.000 | 66 s |
  | 4 nH, `fast` | −0.09 (−0.10) dB | −0.68 (−0.67) dB | −2.12 (−2.16) dB | −4.38 (−4.57) dB | 0.998 | 102 s |
  | 4 nH, `normal` | −0.08 (−0.10) dB | −0.60 (−0.67) dB | −2.21 (−2.16) dB | −4.84 (−4.57) dB | 0.998 | 169 s |
  | 20 nH, `fast` | −1.47 (−1.48) dB | −6.81 (−6.78) dB | −12.50 (−12.45) dB | −17.89 (−17.80) dB | 1.001 | 323 s |
  | 4 nH and 4 nH, 6 mm apart, `normal` | −0.27 (−0.30) dB | −1.50 (−1.58) dB | −1.16 (−1.21) dB | −6.95 (−6.34) dB | 0.998 | 268 s |

  [`lc-lowpass`](../circuits/lc-lowpass/README.md) with two times 8.2 nH ends by itself after 16 minutes, with other runs beside it; its −3 dB point is within 0.3 % of mom25d. Good to know when you use openEMS yourself:

  - **How much capacitance:** 20 fF is too much for large values. It put 20 nH at 5 GHz to −21.7 instead of −17.8 dB. With 5 fF the part resonates at 36 GHz with 4 nH and at 16 GHz with 20 nH.
  - **How to notice the fault:** the energy in the log stops falling, and the sum of \|S\|² is above 1. Energy that goes up and down while it falls is only the ringing of a filter.
  - **The time step need not be shorter.** RFsim shortens it with the square root of the inductance, to a quarter at 4 nH and a ninth at 20 nH: right for the series part, not needed for the parallel one.
    Until 2026-12-30 `rfsolve` did the same. The parallel part was stable at the full step from 0.05 to 20 nH, on boards 0.508 and 1.6 mm thick (`fast` mesh, energy down to 1e-6). The full and the shortened step gave the same S21 within 0.02 dB,
    with 21 000 instead of 176 000 steps at 20 nH on the 1.6 mm board. `rfsolve` now shortens the step only below 0.11 nH, which is a margin of 1.5. No step was found at which it becomes unstable, because openEMS allows no longer one.
  - **Its loss is left out,** with a warning, because the parallel formula has no series resistance.
  - **Small resistors are right,** although they go through the series formula with the inductance of their package: 1, 2, 5, 10 and 22 Ω in the line came to rest, \|S21\| within 0.1 dB of circuit theory up to 5 GHz. With 0.25 nH the wrong state dies away in 0.25 ns; with 4 nH and 1 Ω it does not in time.
  - Not tested: more than 20 nH.
- **openEMS on a thick board: too much power at the upper end.** On 1.6 mm (εr 3.66, 50 ohm line 3.5 mm wide, 20 mm long) a plain line gives 1.04 (`fast`) and 1.06 (`normal`) times the power at 6 GHz, and 1.21 to 1.24 with 4 or 20 nH in it. Up to 3 GHz it is right, and on
  0.508 mm everywhere. The time step is not the reason. **It is the coarse mesh along the line, near the ports** (looked into later on 2026-12-30): the power at 6 GHz jumps with the length of the line instead of changing slowly, all with `normal`:

  | Length | 15 to 19.5 mm | 20 to 23 mm | 25 to 40 mm | 80 mm | 20 mm, `fine` |
  | --- | --- | --- | --- | --- | --- |
  | Largest power at 6 GHz | 1.00 to 1.01 | 1.05 to 1.06 | 0.97 to 0.98 | 0.94 | 0.975 |

  Flat cells beside the copper (0.13 mm instead of 0.4 mm) and an absorber 25 mm away instead of 8 mm change nothing. Which line of the mesh does it was not found. **What to do:** look at the power in the table of `rfsolve run`; where it is above 1, use `--quality fine`.
- **openEMS and a thin line on a thick board: cells too high** (repaired in `rfsolve` on 2026-12-30). RFsim gives the dielectric four equal cells in height, whatever is on it. A line of 0.345 mm, 8 mm long, between lines of 2.9 mm on 1.55 mm of εr 4.45
  (a piece of [`lowpass-gerber`](../circuits/lowpass-gerber/README.md), without loss) had 6 % too little inductance. At 2.8 GHz, openEMS with the `fast` mesh:

  | First cell above and below the copper | Edge cell in the plane | Inductance |
  | --- | --- | --- |
  | 0.39 mm, as RFsim makes it | 0.123 mm | 4.83 nH |
  | 0.2 mm | 0.123 mm | 4.98 nH |
  | 0.123 mm, **now** | 0.123 mm | 5.03 nH |
  | 0.06 mm | 0.06 mm | 5.01 nH |
  | mom25d `normal` and `fine`, circuitRF | | 5.12, 5.08, 5.10 nH |

  - **Finer cells only in the plane made it worse,** so a "finer mesh" that leaves the height alone looks settled at the wrong value: refine all three directions. `rfsolve` now puts a mesh line above and below the copper, as far away as the edge cell is wide, where the cell was more than 1.5 times that.
  - **On the whole filter** the −3 dB point went from 2.950 to 2.857 GHz (`normal`), from 2.933 to 2.866 (`fast`). Measured: 2.817 GHz. The time grew by a quarter.
  - **How to notice it in your own model:** lines narrower than the first cell above the board is high. Boards with 50 Ω lines only are hardly touched.
- **A gap that the grid closes** (repaired in mom25d with its exact edges). mom25d joined copper 0.03 mm apart and showed a working filter; EMerge showed the open circuit that was drawn. For a board from
  circuitRF, `rfsolve` warns when no line touches a pad of a part.
- **Copper on whole nanometres.** In openEMS a copper edge 4e-10 mm inside a mesh line carries no current: the line acts narrower and the wave slower.
- **EMerge solves few frequencies** (21 in `rfsolve`). Over 3 to 9 GHz it stepped over the passband of the 5.8 GHz filter: keep the band narrow.
  The 29 GHz filter needed more than 36 GB, and the diplexer more than 48 GB.
- **A box resonates.** Fieldforge's own box for the diplexer is 11.5 mm wide and showed −7 dB coupling at 29.7 GHz where there is none. Use the real one
  (`--box`).
- **mom25d in a box** needs the normal or the fine mesh: the fast one put a passband at −7.6 dB. Even from normal to fine the
  [diplexer](../circuits/diplexer-kband/README.md) moves by up to 0.3 GHz at 32 GHz.
- **mom25d and small changes of the copper** (found and repaired on 2026-12-29). Etching of ±0.025 mm moves an edge by only 0.0125 mm. Four things in the grid moved the band edges as much as that, or more:

  | What the usual grid does | Now, in a study with etching |
  | --- | --- |
  | A copper edge goes to a grid line that is already there, if that is closer than a quarter of the largest cell: 0.036 mm on the [diplexer](../circuits/diplexer-kband/README.md) with the fine mesh | every straight edge has its line, and the lines move with the copper |
  | From one etch value to the next there is a line more or less | the same lines for all values. Where two edges on one line part, two are added |
  | At a corner cut at 45° the middle of a cell lies exactly on the edge, and rounding decides whether it is copper | what is copper in the nominal board stays copper |
  | Cells are cut into triangles in a pattern that goes by their number. One line more turns all behind it: 40 MHz on the diplexer | always an even number of lines more |

  Nine etch values from −0.025 to +0.025 mm, nominal and limits included. Largest distance of a −3 or −20 dB band edge from a smooth curve (second order) through its nine values:

  | Circuit | Usual grid, normal / fine mesh | [Following grid](../GLOSSARY.md#solvers), normal / fine mesh |
  | --- | --- | --- |
  | diplexer in its box | 855 / 61 MHz | 5 / 3 MHz |
  | [29 GHz filter](../circuits/filter-29ghz/README.md) | 16 / 114 MHz | 14 / 8 MHz |
  | [coupled-line filter](../circuits/coupled-line-filter/README.md), 5.8 GHz | 8 / 18 MHz | 2 / 1 MHz |

  **Smooth is not yet right:** on the 29 GHz filter the usual grid with the normal mesh was smooth and wrong. Its falling −3 dB edge moved by +12 / +20 MHz at the two limits, with the fine mesh by +217 / −248 MHz. With the following grid it is +162 / −123 and +152 / −129 MHz.
  On the diplexer an even finer mesh (cells a third smaller than fine) changes no etching shift by more than 29 MHz (normal) or 55 MHz (fine), of up to 605. The meshes of all 16 boards were checked for lines and cells, without solving. Not solved: boards whose edges are mostly slanted or curved, where only the cells are kept. Thickness and εr were never touched by this.
- **mom25d has exact copper edges since 2026-12-29,** in every run: an edge gets its own grid line unless one is within 2 µm. Before, it moved by up to a quarter of the largest cell. Of our 16 boards 6 change, by a median \|dS\| of 0.01 to 0.11 (normal mesh); the others by 0.003 or less.
  Normal and fine mesh now agree better with a finer one: 0.108 to 0.006 on the coupled-line filter, 0.037 to 0.004 on the measured stub. Median \|dS\| from the other solvers of 2026-12-28, open boards, before and after:

  | Circuit | circuitRF | Hertzon | Hertzon 3D | Fieldforge | EMerge | openEMS |
  | --- | --- | --- | --- | --- | --- | --- |
  | coupled-line filter | 0.136, 0.038 | 0.041, 0.064 | 0.162, 0.094 | 0.192, 0.226 | 0.320, 0.292 | - |
  | three stubs, 10 GHz | 0.022, 0.025 | 0.090, 0.057 | - | 0.057, 0.044 | 0.246, 0.217 | 0.107, 0.086 |
  | diplexer | 0.106, 0.114 | 0.105, 0.106 | - | - | - | not usable |
  | stub, measured | - | - | 0.042, 0.032 | 0.162, 0.111 | 0.207, 0.265 | 0.062, 0.101 |

  Closer on the first two, mixed on the others. The measurement of the stub cannot tell. Time on one computer, before and after: coupled-line filter 4 and 9 s, three stubs (open) 13 and 13 s, diplexer in its box 22 and 23 s. **A narrow gap is no longer closed:** circuitRF's example "Lumped LC" has gaps of 16 and 33 µm beside two pads. It was solved as a working filter, and is now the open circuit that it is; the warning "No line touches" was there before. `run` now [stops at such a gap](../rfsolve/README.md#rules-for-a-board).
- **LTspice in Wine** sometimes gets no window, writes nothing and still ends without an error: once in 164 starts, probably when a run begins just as another one's screen ends. `rfsolve` sees Wine's message (`nodrv_CreateWindow`) and starts it again, up to three times.
- **A port close to a wall of the box** is shorted by the wall in Fieldforge and in Hertzon's 3D solver, because their ports stand upright at the end of the line. mom25d puts its ports on the
  wall itself and has no such problem. The ports of `bandstop-stubs` are 0.01 mm from the walls. Median and largest \|dS\| from mom25d, 5 to 15 GHz:

  | Walls behind the ports | Fieldforge | Hertzon 3D |
  | --- | --- | --- |
  | 0.01 mm away, as in the published box | 1.02, 1.99 (S11 is 0 dB everywhere) | 0.97, 1.69 |
  | 3 mm away | 0.10, 0.34 | 0.09, 0.21 |

  A finer mesh does not help. Use mom25d for such a box. The diplexer's ports are 0.25 mm from the walls, as far as the board is high, and there the 3D solver and mom25d agree.

  **How close is too close?** Half the board height. Measured on 2026-12-29 with a straight line, 1.1 mm wide on 0.508 mm of εr 3.66, with walls behind both ports; median \|dS\| from mom25d in the same box, 1 to 8 GHz (0.02 times: a line of 12 mm in a larger box, 1 to 10 GHz):

  | Wall behind the port, in board heights | 0.02 | 0.1 | 0.25 | 0.5 | 1 | 3 |
  | --- | --- | --- | --- | --- | --- | --- |
  | Hertzon 3D | 0.74 | 0.17 | 0.09 | 0.06 | 0.05 | 0.05 |
  | Fieldforge | 1.00 | | | 0.06 | | 0.05 |

  Since then `rfsolve` skips both solvers when a wall is closer than that, and `to-hertzon` warns. Fieldforge moves the walls to its grid (at 0.5 the wall was really at 0.72), so the moved wall is checked too, and must leave a cell of the grid empty. One line on one board was measured, not other widths or materials.
- **`--quality fine` was not always finer**, before 2026-12-29. Hertzon's planar solver has only two meshes, and `normal` already takes the better one: `fine` gives the same numbers, and `rfsolve` now says so. Fieldforge stayed on the
  grid of `normal` on nine of the twelve circuits that it can solve, because it looks for one that draws the lines exactly. Now `fine` has at least 1.5 times as many cells across the port line. If that needs more than 9000 cells of copper (about 14 GB), as on
  the [measured stub](../circuits/README.md#measured-circuits-not-in-the-repository), it keeps the grid of `normal` and says so. What the finer grid does, median \|dS\|, on 4 threads:

  | Circuit | Cells across the port | Moves by | From mom25d (`normal`), before and after | Time |
  | --- | --- | --- | --- | --- |
  | [`line-50ohm`](../circuits/line-50ohm/README.md) | 3 to 5 | 0.051 | 0.077, 0.030 | 38 s to 81 s |
  | [`open-stub`](../circuits/open-stub/README.md) | 3 to 5 | 0.099 | 0.103, 0.074 | 51 s to 106 s |
  | [`impedance-step`](../circuits/impedance-step/README.md) | 5 to 8 | 0.018 | 0.047, 0.046 | 88 s to 284 s |
  | [`coupled-line-filter`](../circuits/coupled-line-filter/README.md) | 6 to 9 | 0.117 | 0.183, 0.242 | 202 s to 447 s |

  So Fieldforge's `normal` is uncertain by up to about 0.1 on these. On the coupled-line filter the finer grid goes away from mom25d; its narrow gap is only 0.7 and then 1.0 cells wide, and which solver is right there is open. Older `fine` results of Fieldforge on the nine circuits are those of `normal`.
- **mom25d, the fine mesh and low frequencies: repaired on 2026-12-29.** With `--quality fine` results were wrong near 0.5 GHz. The mesh was not the reason, as was written here before: `rfsolve` made the port line shorter when the cells were smaller,
  and mom25d finds the waves on a short line badly when they are long. Only the port line was changed, 0.5 to 6 GHz, \|dS\| at 0.5 GHz from the normal mesh:

  | Fine mesh with | [`impedance-step`](../circuits/impedance-step/README.md) | [`open-stub`](../circuits/open-stub/README.md) |
  | --- | --- | --- |
  | the short port line, as before | 0.129 | 0.197 (power 1.43) |
  | the port line of `normal`, as now | 0.003 | 0.001 |

  Results with `normal` are the same to the last digit, and long enough: a longer line moves them by 0.006 or less at 0.1 GHz. **Solve again** what was solved with `fine` below about 2 GHz, without a box. Boards with curved lines had the short port line at every quality;
  no circuit here has one, so that was not measured. The filters with narrow gaps still move with the fine mesh (5.8 GHz filter 0.12, 29 GHz filter 0.04): that is the mesh.
- **mom25d, port lines and low frequencies: longer since 2026-12-31.** The lines above were still short for long waves. Now a port line has at least 0.2 wavelengths of the lowest frequency, counted with the highest εr of the board, and at most 100 mm. mom25d 0.2.0, `normal`,
  \|dS\| from a line of 0.4 wavelengths, median and largest, 101 points:

  | Circuit, band | as before | 0.1 wavelengths | 0.2 wavelengths |
  | --- | --- | --- | --- |
  | [`open-stub`](../circuits/open-stub/README.md), 0.5 to 6 GHz | 0.011, 0.023 | 0.006, 0.021 | 0.004, 0.006 |
  | [`impedance-step`](../circuits/impedance-step/README.md), 0.5 to 6 GHz | 0.013, 0.021 | 0.006, 0.017 | 0.003, 0.009 |
  | [`stub-measured`](../circuits/README.md#measured-circuits-not-in-the-repository), 0.5 to 4 GHz | 0.002, 0.029 | the same line | 0.002, 0.005 |

  *How to notice a short line:* more power out than in at the lowest frequency. The [Sheen filter](../circuits/lowpass-sheen/README.md) from 0.5 to 20 GHz gave 1.020 times, and gives 0.998 with 0.2 wavelengths. *Why 100 mm:* from 0.1 GHz, 73 mm was already within 0.003 on `lowpass-measured`, and 0.2 wavelengths would be 293 mm.
  *What it changes:* on 22 circuits in their own bands, band edges at −3 and −20 dB move by 0.4 % or less, so the tables on the circuits' pages stay as they are. One −20 dB crossing of [`plane-pair`](../circuits/plane-pair/README.md) moves from 0.745 to 0.765 GHz.
  Nothing changes in a box or in a band that starts high. *Price:* up to 2.7 times the unknowns.
- **Hertzon's 3D solver and `lowpass-measured`:** "Simulation requires too many elements", with the normal and the fast mesh. The board is large and its band begins at 0.1 GHz.
- **Lossless covers.** The cover of the box is a perfect conductor in mom25d. A completely lossless cover can mislead: where the solver allows it, use the
  conductor properties of the real metal.
- **circuitRF** opens its window for unknown options such as `--help`. It also updates itself when its window was used, even with a
  `no-auto-update` file beside it. That is no fault: the new version stays, and the results name it.
- **Different computers give the same answer:** mom25d on three machines differed by less than 1e-8.
- **Qucs does not read an S-parameter file at direct current.** The setting `duringDC` of an `SPfile` offers open, short and so on, but also with a row at 0 Hz in the file no current went through the block (26.2.0, 2027-01-01). circuitRF 1.11.10 takes that row
  for the operating point, and the lowest frequency, with a message, when there is none.
- **mom25d finds the impedance of a port line in two ways.** With ports at the ends of lines only, from the potential of the line; with a port inside the board too (`add_gap_port`), from reciprocity with that port. On
  [`lc-lowpass`](../circuits/lc-lowpass/README.md) at 0.1 GHz that gave 50.00 and 50.35 ohm (0.3.1, 2027-01-01), which changes S by \|dS\| 0.001 to 0.002 (linear, no unit). So a board whose parts are added after the field solver differs that much from one
  with the parts in the field (`add_lumped`). In a metal box, where no line is fitted, both agree within 0.0001. Which of the two impedances is nearer to the truth was not looked into.
- **Measured data:** compare the magnitude only, unless you know where the calibration planes were.

## Open

- **openEMS on filters.** The edge correction stays: on the stub filter the median \|dS\| fell from 0.359 to 0.054 and the largest from 0.821 to 0.116, for
  68 minutes instead of 5. It is no cure for everything: the 29 GHz filter comes out 3 to 4 % low, and the largest error of the low-pass filter grew from
  0.199 to 0.354. On the 5.8 GHz filter with gaps of 0.128 mm it took 165 minutes and was the worst of all: median \|dS\| 0.75 from mom25d, passband 25 % too
  wide, lower band edge 3 to 4 % low. Do not use openEMS for a filter with narrow gaps. Next test: the same filter with two cells across the gap.
