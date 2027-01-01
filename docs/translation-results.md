# What came out of the translation work

A dated record of 2026-12-28 and 29, moved here from the [plan](plan.md) word for word: the trials, what was found and repaired, and numbers. For how to use it now, see [`rfsolve/README.md`](../rfsolve/README.md#translate-layouts-into-other-programs). Add dated notes; do not rewrite it.

**Note of 2027-01-01.** `double-folded-stub` and `bandstop-stubs` are not in this repository. Of Genesys, `rfsolve` reads and writes only parts and units that the maintainer's own workspaces show; diodes, field effect and PNP transistors, current sources, crystals, coupled ideal lines and networks other than R, L and C in series are left out and named. What is said here about such parts is for Qucs-S, circuitRF, KiCad and LTspice.

## From a layout to a schematic

Wished for by the maintainer on 2026-12-28, to model an existing board with circuit elements. Not common, and never exact: a layout does not say which lines, tees and gaps the designer meant, so
the result is a proposal to check. At first we did not write our own recognition ([changed later](#from-a-layout-to-a-schematic)): [circuitRF](https://github.com/potatobeanradio/circuitRF) has it ("Create Schematic from Artwork"), also without a window
(`circuitrf recognize`). It finds lines, bends, tees, open ends, vias to ground and R, L, C, and reports what it guessed. Coupled lines come as single lines without coupling, and an open end has no model.
The way is therefore: any layout → circuitRF layout (`rfsolve convert --to circuitrf`) → `circuitrf recognize` → its schematic, and with phase 5 also Qucs-S and KiCad. The test for it: the schematic, calculated, against a
field solver on the same layout.

First trial on 2026-12-28, with circuitRF layouts from our writer, which also draws the ground (without it circuitRF took the signal copper for ground):

| Example | What came out | Against mom25d |
| --- | --- | --- |
| `open-stub` | three lines and a tee, right | notch at 2.55 GHz, mom25d 2.51 GHz |
| `format-test` | six lines, two tees and the via, right | median \|dS\| 0.09 from 0.5 to 12 GHz |
| `double-folded-stub` | **wrong:** both stubs are missing | median \|dS\| 1.05 |
| `diplexer-kband` | **not usable:** coupled lines without coupling, two lines left out, a gap shorted | not compared |

So it helps with simple boards of lines, tees and vias, and not with folded or coupled lines. Always compare the schematic with a field solver before using it.

**Built on 2026-12-29**, in `rfsolve convert`: a layout without a schematic gives one when a schematic format is asked for. circuitRF does not name everything that it leaves out, as was written here after the trial: it takes wide pieces for pads without a size, and says nothing about a gap.
So the answer is used only if

- the parts have the area of the copper, within 3 %. On the 13 examples the right ones had 98 to 100 %, the wrong ones 89 % or less;
- no two pieces of copper are closer than 3 board heights, and circuitRF names no lines that couple, nothing left out and nothing shorted;
- all ports and vias are there, and each bend is square or cut in half in the copper itself (circuitRF calls all of them square).

| Example, median \|dS\| in Qucs-S | From its own schematic | From mom25d | Its own schematic from mom25d |
| --- | --- | --- | --- |
| `line-50ohm` | 0.000 | 0.024 | 0.024 |
| `open-stub` | 0.000 | 0.050 | 0.050 |
| `format-test` | 0.000 | not solved | |
| `bandstop-stubs` | 0.001 | 0.114 | 0.114 |
| `lowpass-measured` | 0.471 | **0.042** | 0.429 |

The low-pass is a better circuit than the one it was drawn from: there each plate is a line 20.5 mm wide and 1.5 or 2.5 mm long, here it is a cross with two stubs. The other eight examples are refused, for coupled lines, gaps or wide plates.

**Changed later on 2026-12-29:** `rfsolve` makes the schematic itself, from the [standard elements](../rfsolve/README.md#can-a-circuit-simulator-do-it) in the copper; circuitRF is asked only for other shapes. 12 of the 14 examples give one now, in all six schematic formats. Each was read again and is the same. Genesys itself was not asked, it needs its window.
Median and largest \|dS\| of the schematic, calculated in Qucs-S:

| Example | From its own schematic | From mom25d |
| --- | --- | --- |
| `line-50ohm` | 0.000 / 0.000 | 0.024 / 0.047 |
| `lowpass-measured` | 0.471 / 0.598 | 0.042 / 0.091 |
| `open-stub` | 0.000 / 0.000 | 0.051 / 0.102 |
| `impedance-step` | 0.000 / 0.000 | 0.080 / 0.184 |
| `patch-antenna` | 0.000 / 0.000 | 0.186 / 0.858 |
| `filter-29ghz` | 0.003 / 0.010 | 0.210 / 0.744 |
| `coupled-line-filter` | 0.016 / 0.027 | 0.241 / 0.558 |
| `diplexer-kband`, open | it has none | 0.329 / 0.661 |
| `bandstop-stubs`, `format-test`, `shorted-stubs` | up to 0.001 / 0.002 | not compared here |

The first column shows that the recognition is right. The second one shows the limits of circuit models: at a steep filter edge a small shift gives a large \|dS\|, and a patch radiates, which no line model knows. **So such a schematic of a coupled filter or of the diplexer is a start for a design, not a replacement for the field solver.** `lowpass-sheen` gives a schematic too, but there was no result to compare it with. Refused: `double-folded-stub`, three coupled lines, and `stub-measured`, two odd corners.

## Phase 0: what changed

- **Qucs-S to board:** vias come over. A part that cannot be drawn, a port away from a line and a gap in the port numbers are refused before the old board is touched.
- **Genesys:** a dielectric above the copper is refused. A guessed band, a result changed to 50 ohm and a metal that is not copper get a NOTE. One bad design or one program that hangs
  no longer ends the workspace.
- **Roughness:** kept when a circuitRF layout is solved, and named when a board file cannot hold it. A box that is left out is named.
- **Hertzon:** a board with R, L or C is refused; `--no-parts` leaves them out. A circuitRF layout can go there directly.
- **[Exit status](../rfsolve/README.md#exit-status-for-scripts)** 1 when something is missing. **Tests** show a missing program as skipped.
- **Git** takes designs only from `circuits/`, and a test asks for source and licence.

## Phase 1: what came out

- **The four examples exist**, and `rfsolve examples` compares files that other programs saved with our boards ([table](../circuits/README.md#core-examples-can-we-read-what-other-programs-save)).
  The files were made by script, without a window: KiCad's DXF export, Sonnet's `soncmd -ReadWrite`, circuitRF's layout from a schematic. Genesys saved its file on 2026-12-28.
- **Two faults found and repaired:** Qucs-RFlayout draws widths in mil and inch as zero, without a message; and our DXF reader refused every DXF that KiCad writes.
- **Checked:** Sonnet, DXF, circuitRF and Genesys layouts at levels 1 and 2, Genesys schematics at levels 1 and 3.
- **Genesys layout, level 2:** the K-band diplexer that the maintainer solved again on 2026-12-28 has the same copper (0.0 µm), ports, stackup, box and roughness as our board.
- The public Sonnet projects were not needed and not downloaded.

## Phase 2: what changed

- **`rfsolve convert`** writes one design file, or all layouts of a Genesys workspace, for KiCad, DXF, Sonnet, circuitRF and Hertzon. **`rfsolve formats`** shows what each can hold.
  Batch, job file, report and pictures are phase 3.
- **One record in the middle:** the package [`formats/`](../rfsolve/core/formats/__init__.py) with `Layout`, messages, the table and one module for each format. A test checks that formats know no other
  format, no solver and no command line.
- **New outputs:** DXF and circuitRF layout. Sonnet to DXF works without KiCad; a test forbids it to start another program.
- **A via or a part that the target cannot hold** is refused for that target, and the others are written. `--allow vias,parts` leaves them out. This is the recommended answer to decision 6.
- **Same boards as before:** for all 13 circuits, the prepared board and what circuitRF, Hertzon and Sonnet get are the same files as with the code before.
- **There and back:** the four examples through DXF, Sonnet, circuitRF and KiCad keep copper, ports, vias, stackup, box and roughness, as far as the format holds them.
- **A fault found and repaired:** where a pad had left points on the end of a line, the DXF reader took only a piece of that end as the port: 0.5 mm in place of 3.06 mm.
- **Not done:** the thickness of plating in vias is not in the record, only one signal layer is written, and no person has opened the new DXF and circuitRF files in the other programs' windows yet.

## Phase 3: what came out

- **`rfsolve convert`** takes files, folders, patterns or a job file, and writes a report, a picture for each design and one overview ([how](../rfsolve/README.md#translate-layouts-into-other-programs)).
- **More than planned:** every written file is read back and compared with its source, so that a mistake is found in words too, not only in the picture.
- **Checked:** all 13 circuits to all 5 formats in 9 seconds: 64 files the same within the stated limits, one refused as expected (a via to Hertzon). The outline mirrored and the via left out on
  purpose are marked WRONG and red for KiCad, DXF, Sonnet and circuitRF. Text, binary and empty files with the ending of each format are refused with a reason.
- **What the check found:** round via pads that KiCad and circuitRF add reach 11 µm beyond the copper of a Sonnet project. They are named now. The width of a port on a tapered line was read from KiCad a
  little way inside the line, 0.69 mm in place of 0.77 mm; it is the end of the line now.
- **Limits:** the pictures and the check use our own readers, so a fault that a reader makes the same way in the source stays hidden. The files that other programs saved guard against that. Hertzon
  files are read only for this check. Pictures of schematics came with phase 5; a Genesys design without a layout is named in the report.
- **The first real batch** (2026-12-28): 21 files of the maintainer, of 2002 to 2025, for analysis only; they stay outside Git. **The first run was not good:** seven Genesys designs came out
  "ok" or "ok, with losses" with copper missing, in three of them most of it, and only a NOTE said that a shape was not known. The read-back check cannot see that, for it compares with what our own reader found. Six more layouts were not
  readable, one file gave a program error, and one design was called WRONG that was right. Repaired since, with made-up layouts as tests:
  - a Genesys layout with a shape that is not known is refused: copper would be missing;
  - Genesys layouts in mil or metres, with more than two coupled lines, curves, radial stubs, lines drawn by hand, or ports of the field solver only; files of Genesys 2012; empty layouts;
  - a Sonnet port that is narrower than its edge becomes the whole edge, and the report says so with both widths;
  - a DXF that does not say its unit waits for an answer, with the size of its copper to judge by, and is no longer refused.

  The second run: nothing WRONG, no program error, 99 files written. What it still refuses has a stated reason: a solder mask or a second dielectric over the copper, a stripline, parts where a format cannot hold them, files older than about 2005 that only
  Genesys or Sonnet can open, and vias to Hertzon.

## Phase 4: what came out

- **`rfsolve window`** ([how](../rfsolve/README.md#in-a-window)) edits a job, runs `rfsolve convert` and shows its report and pictures. The job of each run stays in the output folder.
- **More than planned:** the ports of a DXF are set by clicking the ends of its lines in the picture.
- **`install.sh --convert`** installs translating and the window without the solvers, with an entry in the menu of the desktop.
- **Checked** on a screen that nobody sees: every button and field that starts, answers, stops or repeats a run. In a sandbox with an empty home folder: installed in 14 seconds, and the four examples translated in 4 seconds
  with one press; also with KiCad hidden.
- **Not checked:** another computer or another Linux, a person who does not know the project, and a complete new installation with the solvers after the change of `install.sh`.
- **Not built:** dropping files onto the window (Tk needs an extra package for it), and Windows (decision 8).

## Phase 5: what came out so far

- **`rfsolve convert --to qucs,circuitrf-sch,kicad-sch`** takes the schematics of Genesys, Qucs-S and circuitRF, one or many, with names and formulas. A file that has a layout and a schematic gives both.
- **Every written schematic is read again** and compared with its source: parts, values, connections, stackup. Then Qucs-S, circuitRF or KiCad makes its own netlist of the file, and that is compared too, with the ground by its name.
- **Checked:** the 11 Qucs-S examples and the native circuitRF schematic to all three formats. For analysis only, 238 schematics of the maintainer: 714 files, all the same in both comparisons. About half of them (114) have parts
  that cannot be translated, and need `--allow parts`.
- **Qucs-S to circuitRF and back** gives the same S-parameters: median \|dS\| below 0.0003 in nine of eleven examples, 0.002 and 0.005 in the others.
- **Between the programs** (level 4): the same single line agrees to 0.003. Steps and tees do not, because the programs have [other models for them](solver-notes.md#circuit-models-of-steps-and-tees).
- **What the check found in our own older files:** the ground symbols in circuitRF schematics were not connected, because one floating ground looks right in a netlist unless its name is checked. Make such files again. A name that Genesys
  gives a new value from its old one (`w=w*2`) defined itself in Qucs-S.
- **A schematic and its layout can differ** (decision 7): each is translated as it is, and both say so. The layout is probably older ([why](genesys-format.md#the-layout)).
- **Drawings with symbols from old libraries**, whose pins are at other places, are laid out anew with named nets in place of wires. The connections come from the netlist in the workspace.
- **Genesys files are written too** (`--to genesys`): schematic, substrate, equations and a linear analysis; Genesys makes the layout from them. The frame is the approved example that Genesys saved, without its parts;
  the records of the parts are made by the program. Names of symbols and parameters and codes of units were counted in the maintainer's files; no record of a design was copied.
- **Checked for Genesys files:** our way of writing gives that example back to the byte. All 13 example schematics of this repository, and 249 from the maintainer's own workspaces, came back with the same parts, values, stackup and connections, in the list of
  connections and once more in the drawing. A trial file put together from records of existing workspaces did open, solve and save.
- **Genesys itself, by hand** (2026-12-29): the maintainer opened four written workspaces, solved and saved them. Read again, each has the same parts, values, stackup and connections as its source. Not tried in Genesys: the layout that it makes from such a schematic.
- **LTspice drawings are read** (2026-12-29): jumpers are not, and a pasted sub-circuit cannot be compared by the check. What was read goes unchanged to all programs but Genesys.
- **A schematic from a layout** is [built](#from-a-layout-to-a-schematic) (2026-12-29). Repaired on the way: a net without a label could get the name of a labelled one (`n1`) in our readers of Qucs-S, circuitRF and KiCad, and the two counted as one net. Corners that circuitRF writes as `MBend` are read.
- **Ideal lines** (2026-12-29): `TLE` and `TLP` of Genesys, `Tline` of circuitRF and `TLIN` of Qucs-S, and a symbol for KiCad.
  - Checked against theory: a made-up line with an open and a shorted stub, written to all four programs, read back and passed on from Genesys to Qucs-S to circuitRF to KiCad, and calculated in Qucs-S and circuitRF: largest \|dS\| 2e-7.
  - An angle without a unit is in **radians** in circuitRF, and Genesys keeps its own numbers in radians too. The netlist looked right with 60 radians in place of 60 degrees; only the calculation showed it.
  - Genesys itself, by hand: the maintainer opened our made-up workspace, ran and saved it. Parts, formulas and connections are unchanged.
  - Repaired on the way: a made-up name for a formula, such as `r1_value`, could be one that the source has already, and then defined itself.
- **Two ideal coupled lines** (2026-12-29): `CTLIN` of Qucs-S, `CLine` of circuitRF, and a symbol for KiCad.
  - Checked against theory with the even mode slower, faster and as fast as the odd one, with something else at each of the four pins: \|dS\| below 1e-5 in Qucs-S and circuitRF.
  - circuitRF refuses an even mode impedance below the odd one, so such a part is refused there by name.
- **LTspice** (2026-12-29): `--to ltspice`, with [our own microstrip parts](solver-notes.md#microstrip-parts-for-ltspice). Checked with LTspice itself: the 11 Qucs-S examples.
  Its netlist has the connections of the source for all.
- **Placeholders** (2026-12-29): `--allow placeholders` draws a box in KiCad, Qucs-S and circuitRF for each part of a Genesys schematic that is not known, with its pins, their names, its nets, model and values. Without the option such a schematic is refused as before.
  - The places of the pins come from the symbol, or from the wire or part that Genesys names for each pin. Where nothing tells them, the sheet is laid out anew with named nets.
  - No simulator takes a box for a part. In KiCad it is excluded from simulation. In Qucs-S it is a subcircuit and in circuitRF a cell, with a resistor to ground at each pin whose value, `placeholder_without_a_model`, nobody defines: the simulator stops and names it.
    To go on, put a model in that file or cell. A box that got one is no placeholder any more.
  - Repaired on the way: the short symbols of R, L and C in Genesys have their pins nearer together.
- **Diodes and bipolar transistors** (2026-12-29), with `BIPNPN`, `VDC` and `IPROBE` from Genesys, are real parts in KiCad, Qucs-S and circuitRF. All have the same SPICE equations; [`devices.py`](../rfsolve/core/devices.py) holds the names.
  - Every parameter is written, because the usual values differ: the blank transistor of circuitRF is one certain type.
  - Two things to know: the inductances of the leads matter, and Genesys puts the substrate on ground, not behind a diode.
  - PNP transistors are checked against theory only.
- **Direct voltage in a port, and designs inside parts** (2026-12-29): the voltage is a DC source of its own, and a part that is itself a design of the workspace is drawn as what it holds. So is a transistor with a pin for its substrate (`BIPNPN4`).
  - Repaired later that day: the voltage was left out, without a word, if the only diodes or transistors were inside a part. A pulse source counts with its first level, `V1`. Make such schematics again.
  - A library model is a list of parts without a drawing: it is laid out in rows. The values of the part win over the usual ones of the design.
  - **A network** of R, L and C in series (`SRX`) is drawn as R, L and C. An amplifier with one has [no operating point](solver-notes.md#traps), and KiCad has no microstrip to simulate it with.
  - **Ideal transformers** (`TRF`) are parts of Qucs-S and circuitRF. For KiCad the sheet carries a small subcircuit for its simulator. A centre tap (`TRFCT`) is two transformers with their primaries side by side. All three programs agree with theory.
    At direct current [the programs differ](solver-notes.md#traps); the sheet says so if there are diodes or transistors.
- **Field effect transistors** (2026-12-29): n-channel junction FETs and MOSFETs of level 1 are real parts in KiCad, Qucs-S, circuitRF and LTspice, [with what differs between them](solver-notes.md#field-effect-transistors-in-several-programs).
  - Checked against their equations, and between the open programs.
- **Left:** curved lines (`MCURVE`) and other field effect transistors are named, and left out or drawn as placeholders. Devices are not written for Genesys.

**Not to be built:** a plug-in system, a file format of our own, a database or web server, our own reader for the old `.son` (Sonnet saves it as `.sonx`),
a third layout generator, own line models.
