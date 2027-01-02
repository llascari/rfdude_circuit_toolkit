# Parts on a board: values, and S-parameter files in their place

A board is copper with parts on it. The field solver is needed for the copper; the parts come from their values, or from files that somebody measured. This page says what is put in the place of what, how to do it, what is left out, and what is planned.
Words: [port across a part, co-simulation](../GLOSSARY.md#ports-and-results).

| You want | Section |
| --- | --- |
| to tune by hand, and see the curves follow | [In the browser](guide.md#try-values-of-the-parts) |
| to use the file of a maker for a capacitor | [In four steps](#a-makers-file-in-four-steps) |
| to know what the file replaces and what it does not | [What is replaced](#what-is-replaced-and-what-stays) |
| to know which files are good | [Which files](#which-files-can-be-used) |
| to try many values or files, or to know what 5 % parts do | [Many values, and tolerances](#many-values-and-tolerances) |
| to see it in a schematic, tune by hand, or add a diode with bias | [The copper as a block](#the-copper-as-a-block-in-a-schematic) |
| to use an amplifier or a filter module | [Not possible yet](#parts-with-more-than-two-pads) |
| to know how far to trust it | [Checks](#how-it-was-checked), [limits](#what-is-not-in-the-result) |

## What is replaced, and what stays

It is the same idea as in a schematic, where a symbol of a capacitor is overridden by an S-parameter block: the symbol stays, and its model changes.

```text
   drawn:    P1 ====== [ C1 3.6 pF ] ====== P2        copper, and a part with a value

   solved:   P1 ====== o  port C1  o ====== P2        mom25d: copper only, with a port between the pads of each part

   added:              [ c_maker.s2p ]                circuit theory, in milliseconds: the file, or a value, at that port
```

| | Where it comes from |
| --- | --- |
| Lines, pads, vias, gaps, and how they couple | the field solver, always |
| Place, size and reference of the part | the board, always |
| How the part behaves | **its value** with the usual inductance and loss of its package, or **the file** |
| Inductance and loss of the package | with a value: 0.25 nH for an 0402 R or C and so on, 0.1 ohm for L, 0.03 ohm for C. With a file: what is in the file, nothing is added |

The copper is solved once and kept beside the result (`copper.sNp`, `copper.json`). Another value or another file does not solve it again. Other copper, band, points, quality or version of mom25d does.

## Where you can name a file

| Where | How | State |
| --- | --- | --- |
| **On the part in KiCad**, for every run of this board | a field `S-parameters` with the name of the file | works |
| **On the command line**, for this run | `--part C1=c_maker.s2p` | works |
| In a field of the window of `rf-solve` | the field `--part` under the options | the same option |
| **In `circuit.toml`**, for every run of this folder | `C1 = "c_maker.s2p"` or `C1 = "4.7pF"` under `[parts]` | works |
| **Several files, to compare them** | `rf-sizes my_filter.kicad_pcb C1=a.s2p,b.s2p` | works, [more](#many-values-and-tolerances) |
| As an S-parameter block in a schematic of Qucs-S, Genesys and so on | the block of that program | not read: the [neutral netlist](rfnet.md) has no such block. [Step 7](#steps) |

**Which one wins:** `--part`, then `[parts]`, then the field, then the value of the part. `--part C1=3.6pF` switches a file off for one run, also when the file is not there. A file that is named and missing stops the run; the value is never taken in silence.

## A maker's file, in four steps

1. Get the `.s2p` file of the part **in series** from its maker, and put it beside the board.
2. In KiCad open the properties of C1, add a field with the name `S-parameters`, and type the name of the file, for example `c_maker.s2p`. Do it in the schematic and update the board from it (have the fields updated too), or directly on the board. A folder before the name and `${KIPRJMOD}` work. Small or capital letters in the name of the field do not matter.
3. Save the board, and look at what will be used:

   ```bash
   rfsolve check my_filter.kicad_pcb
   ```

   It prints `C1 is c_maker.s2p, 0.05 to 6 GHz; in series between its pads; its way to ground is left out (about 0.05 and 0.05 pF)`.
4. Solve, and try others:

   ```bash
   rf-solve my_filter.kicad_pcb 0.1:4                            # with the file of the field
   rf-solve my_filter.kicad_pcb 0.1:4 --part C1=other.s2p        # at once: the copper is not solved again
   rf-solve my_filter.kicad_pcb 0.1:4 --part C1=3.6pF            # the plain value, to see what the file changes
   rf-solve my_filter.kicad_pcb 0.1:4 --part C1=open --part L2=short
   ```

The Value of the part may be a part number when there is a file. Each run replaces the result of the one before; `--out <folder>` keeps both. The report lists each part with its value or file, the band of the file, and what the board had.

## Which files can be used

| File | How it is read |
| --- | --- |
| `.s1p` | the part is the load of one port: its impedance from one pad to the other |
| `.s2p` | the part lies in series between two lines: port 1 at one pad, port 2 at the other. Which pad is which does not matter |
| any reference impedance | converted to 50 ohm |

What stops the run, with the reason:

- **The band of the board goes outside the file.** Nothing is guessed there. Between the frequencies of the file a smooth curve is drawn through its points, so a file with few points near a resonance is not exact there.
- **The part was measured from the line to ground** (shunt). Many makers offer both files for one capacitor; take the one in series.
- **S21 and S12 differ**, as in an amplifier, or the file has more than two ports.
- **The field is on a part that has not two pads beside each other on the signal layer.**

A file that gives out more power than it takes, by more than 1 % in the size of the reflection, is used, and the report says so. Small values of this kind are noise of the measurement.

### Look at how the file was measured

A file holds all that lay between the calibration planes of the maker. Look at the data sheet or the notes of the file:

- **Lines or pads of the test board still in the file** count twice, because your pads and lines are in the copper already.
- **The height of the maker's board.** The inductance of a part depends on how high it sits above the ground. A file measured on another board is a little wrong on yours.
- **A bias** for a diode, or a direct voltage for a capacitor with a high dielectric constant: the file holds for that one only.

## What is not in the result

- **The way from the part to ground.** The port lies between the two pads, not from each pad to ground, so only the impedance from pad to pad can be used. A `.s2p` file also has the small capacitance from each side to the ground of the maker's board. It is left out, and the output says how large it is. Your own pads and their capacitance are in the copper. Compare the number with your circuit: 0.05 pF is 637 ohm at 5 GHz.
- **Fields between parts,** such as two inductors side by side. No solver here has them today.
- **Parts that change with the signal,** as a diode at high power.

## Which solver takes what

| | Value, `open`, `short` | S-parameter file | Another value |
| --- | --- | --- | --- |
| mom25d | added to the solved copper | yes | at once |
| Sonnet, [if you have it](../README.md#if-you-have-sonnet) | [a component of Sonnet](#with-sonnet) | yes | solved again |
| EMerge, openEMS | R, L and C in the field | skipped, with the reason | solved again |
| Fieldforge, circuitRF, Hertzon | skipped, unless all parts are `open` or `--no-parts` is given | skipped | |

To check a board with files by another method, give the parts values that are close, `--part C1=3.6pF`, and run `rf-compare`: that checks the copper, and the files are then the only thing that one solver alone has.
A [translation](translate.md) to another program writes the value of the part and says so; a part with a file and no value that can be read is left out, with a message.

### With Sonnet

Each part becomes a component of the project, with Sonnet's own calibrated ports at the two pads. You can open the project and change it there.

- **One ideal value** (R, L or C) is an ideal component, so its value can be edited in Sonnet.
- **A part with a package, or with the file of its maker,** is a Data File component. Its file stands beside the project, for example `board_C1.s2p`, and belongs to it: copy both. Any model between two pads can take its place, for example a capacitor as R, L and C in series: replace the file, and solve again.
- **The ground of a part floats,** so only the impedance from pad to pad counts, as in the other solvers.
- **The gap between the pads is not in the result twice:** Sonnet takes away what its ports add, and the part is exactly its value or file. mom25d puts the part into a copper bridge over the gap, and the inductance of that bridge comes on top. Which of the two fits a real part depends on how the inductance of its package, or its file, was measured.
- **Needed:** copper under both pads and one open gap between them. Otherwise `rfsolve` stops and names the part.

## Many values, and tolerances

```bash
rf-sizes my_filter.kicad_pcb 0.1:4 C1=3.3,3.9,4.7pF L1=6.8:10:0.8nH     # each value, and every result over the value
rf-sizes my_filter.kicad_pcb 0.1:4 C1=a.s2p,b.s2p                       # the files of two makers
rf-tolerances my_filter.kicad_pcb 0.1:4 'C*=5%' L1=0.3nH height=0.02mm    # what the parts and the board do, with an estimate of the yield
```

Or with the mouse: `rf-tolerances --window` has a row for each R, L and C of the board, and **Sizes and parts** beside it takes values. [Guide](guide.md#parts-of-a-board).

- **With mom25d this costs almost nothing:** cases with the same copper share it, and only the parts are added. On [`lc-lowpass`](../circuits/lc-lowpass/README.md) (`fast` mesh, 30 points) the copper took 31 s, and the 34 other cases of a study with 30 random boards about 3 s together.
  A case with another board thickness, Dk or etching has another copper and is solved. So random boards on which the board varies too take a solution each.
- **Names:** as on the board. `C*` in a tolerance is every part whose name begins with C; `C1=2%` beside it counts more for C1. Each part varies on its own, as parts of different reels do.
- **Values** need their unit: `3.3,3.9,4.7pF`, or start, stop and step. Tolerances are a percentage or a value: `5%`, `0.2pF`. Parts of the board with a file have no tolerance.
- **Together with sizes:** in a sweep of a Qucs-S schematic or FreeCAD model, a name that is no size is looked for among the parts of its board. `--grid` solves every combination.
- **Each design of a sweep is saved** as a circuit folder, `designs/C1-4.7pF/`: the board as it is, and the value under `[parts]` in its `circuit.toml`. So it can be solved with other solvers as it is.
- **The other solvers** that take R, L and C work too, with a full solution for each case. Files are for mom25d and Sonnet.

To keep a value without a change of the board:

```toml
[parts]
C1 = "4.7pF"
L2 = "l_maker.s2p"        # beside this file
R3 = "open"
```

## The copper as a block in a schematic

```bash
rf-solve my_filter.kicad_pcb 0.1:4 --sheet
```

A second way to look at the same thing, for debugging, for tuning by hand and for what belongs in a circuit simulator. It separates the two halves: **the block changes when the metal changes, and all the rest is circuit.** In the results folder, under `block/`:

```text
P1 ---|1           3|--- C1 --- ground
      |  copper.s5p 4|--- L1 --- ground
P2 ---|2           5|--- L2 --- ground
```

| File | What it is |
| --- | --- |
| `my_filter_block.sch` | for Qucs-S: the solved copper as one block with N ports, and every part connected to it |
| `circuitrf/` | the same for circuitRF: open the folder as a workspace, cell `my_filter_block` |
| `my_filter.sch`, and the cell `my_filter` | beside them, the usual schematic of the board, with a [circuit model for each line](../rfsolve/README.md#a-schematic-from-a-layout). Simulate both: the difference is what the field solver knows and the models do not, and the packages of the parts, which this one leaves out |
| `copper.sNp` | the block. Its first line names the ports |

- **What looks odd and is right:** each part goes from its pin to ground, also one that is in series on the board. The port of the block lies between the two pads already, so "ground" is only the second pad here.
- **The sheets are yours.** They are written once. A later run of the board, with or without `--sheet`, renews only `copper.sNp`, so what you tuned or added stays. It says which parts have another value on the board than when the sheets were made. When parts were added or left out on the board, nothing is renewed and a message says so: rename the folder `block`, and run with `--sheet` again.
- **The usual schematic is a proposal made once.** It does not follow the board when that changes.
- **The check:** when the sheets are made, both programs calculate the block, if they are on the computer, and the output says how far they are from `rfsolve`.
- **Inductance and loss of the package** are parts of their own, `C1_L` and `C1_R`. Set them to what you know.

### Bias, diodes and other nonlinear parts

They need the block at direct current too, which no field solver gives here. But copper at direct current is only connections: which pads and ports lie on the same piece, and which piece has a hole to ground. From that the row at 0 Hz in `copper.sNp` is calculated, exactly and without loss. So it is not extrapolated, and also right when the band begins at several GHz.

| | The row at 0 Hz |
| --- | --- |
| circuitRF 1.11.10 | used for the operating point. Checked with a diode biased through the block |
| Qucs 26.2.0 | **not used:** it takes the block as open at direct current, whatever the file says. Use its sheet for S-parameters only, or bring the bias in beside the block |

Between 0 Hz and your lowest frequency each program draws its own line. Begin the band low, for example at 0.05 GHz, when that matters. A part from a file gets its row at 0 Hz from its kind: a capacitor is open, an inductor a short. A file for a part of another kind, such as a diode, has none.

## Parts with more than two pads

An amplifier, a transistor or a filter module works on the same principle, and **is not possible yet**. Its port lies from a pad to ground and not between two pads, which also brings the way to ground into the result. Three things have to be said for each part, and a file says none of them:

- which port of the file is at which pad;
- where its ground is: the pads and vias that carry it;
- at which plane its maker measured: the edge of the pad, or its middle.

Until then: put ports P1, P2 and so on where the part sits, solve the copper, and join the two files in a circuit simulator.

## How it was checked

On [`lc-lowpass`](../circuits/lc-lowpass/README.md) with mom25d 0.3.1, on 2027-01-01, by \|dS\| (linear, no unit; the S-parameter that differs most at each frequency). Quality normal and 0.1 to 4 GHz with 40 points, unless stated.

| What was compared | Largest | Median |
| --- | --- | --- |
| Parts added afterwards, against the same parts in the field of mom25d; C1 = 3.6 pF as drawn | 0.0013 | 0.0005 |
| The same, C1 = 4.7 pF without solving the copper again | 0.0012 | 0.0006 |
| The same in a metal box, 14 frequencies | 0.0001 | below 0.0001 |
| C1 from a `.s2p` file, against the value 3.6 pF | 0.000002 | |
| C1 = 4.7 pF: mom25d with the part added, against EMerge 3.1.0 with the part in the field, 21 frequencies | 0.077 | 0.052 |
| For scale: what the change from 3.6 to 4.7 pF itself does | 0.33 | 0.032 |

- **The block sheets**, \|dS\| between each program and the sum that `rfsolve` makes, on this board with C1 from a file: 0.00005 in Qucs 26.2.0, 0.0000015 in circuitRF 1.11.10. The tests do it for blocks with 2 to 12 ports.
- **Bias through the block** in circuitRF: 5 V over 50 ohm at P1, a diode from P2 to ground. \|S21\| at 0.1 GHz is 0.017 (linear, no unit), and 0.017 with plain inductors in place of the block; with the supply at 0 V both give 0.66.
- **Studies and sweeps:** a case with C1 at 3.42 pF from the shared copper, and the same value with `--part` in a run of its own: \|dS\| is 0. The estimate of 30 random boards against the same boards calculated: the −3 dB edge is missed by less than 0.5 MHz, of a spread of 34 MHz.
- The file was calculated from R, L and C, with 0.05 pF from each pad to ground, which was found and left out as it should be. **No file of a maker and no measured board has been compared yet.** If you have both for one board: [what helps](ideas.md#measured-data).
- The 0.0013 on an open board comes from the [impedance of the port lines](solver-notes.md#traps), not from the parts.
- Adding the parts takes about a millisecond.
- The formula for a part in series is in the [literature list](literature.md), and the tests check it against files that are made of known parts.

## Steps

The [first new thing of 0.2.0](ideas.md#next-in-this-order), chosen by the maintainer on 2027-01-01.

1. **Done, 2027-01-01. Another value, `open` or `short`** without solving the copper again.
2. **Done, 2027-01-01. S-parameter files** for parts with two pads, as an option and as a field in KiCad.
3. **Done, 2027-01-01. Values and files in sweeps and tolerance studies,** and under `[parts]` in `circuit.toml`: [how](#many-values-and-tolerances).
4. **Done, 2027-01-01. A table of the parts in the browser:** type a value, and the curves follow: [guide](guide.md#try-values-of-the-parts).
5. **Done, 2027-01-01. The copper as a block in a schematic** (the maintainer's idea): [how](#the-copper-as-a-block-in-a-schematic). The bench of `uhf-pin-filter` stays as it is: mom25d needs [fewer cells](ideas.md#next-in-this-order) for that board first.

Proposed on the same day, and not decided:

6. **Files for parts with more than two pads.** [What it needs](#parts-with-more-than-two-pads).
7. **S-parameter blocks in schematics** read and written when a schematic is translated.
