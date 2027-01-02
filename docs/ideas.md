# Ideas for later

Work to pick up later, for us or for anybody who wants to help: [how to contribute](../CONTRIBUTING.md). Write an issue before you start something larger, so that nobody does it twice.

**Good places to begin,** because they are small or need no knowledge of the whole program:

- try the [window on Windows or macOS](install.md#5-windows) and report what happens: nobody has yet;
- a board that you measured, with its Touchstone file and an open licence: [what is needed](#measured-data) most;
- a [second origin file](#origin-files-gaps) for a format that has only one;
- the gaps of [LTspice](#translation-between-programs-a-batch-command-and-a-window) and of [circuitRF layouts](#circuitrf-layouts-what-is-left).

## Next, in this order

Chosen by the maintainer on 2027-01-01 for 0.2.0. All else on this page waits.

1. **Parts after the field solver:** change a value, or take a maker's file, without solving again. [What works and the steps](parts.md#steps); all but the table in the browser (step 4) is built.
2. **Small cells only where they are needed** in mom25d. [Why](#edges-on-the-grid-of-mom25d).
3. **A Python script from the window** (the maintainer, 2027-01-01: "soon"). As each window shows its command, it also gives a short script with comments for the whole job: import, translate, solve, sizes and tolerances, report. To learn from, and to set up jobs.
   It calls the commands, one for each step, and reads `results.csv` and the Touchstone files; not the inside of the program, which changes. It comes from the same place as the command ([`command_line.py`](../rfsolve/core/command_line.py)), so that both stay the same.
   To decide: `rf-start` collects the steps that were done, or one ticks the steps. Its place in this order is a proposal.
4. **Sweeps without small jumps:** one grid that follows the size that changes. [Why](#edges-on-the-grid-of-mom25d).

Put off on the same day: the windows and KiCad boards on Windows; a search for the size that gives a wanted band edge, which needs number 4; designs used last in `rf-start`; two runs side by side in the browser.

The published circuits are by L. Lascari, on <https://www.rfdude.com/pubs> and
<https://www.rfdude.com/downloads>.

## Translation between programs, a batch command and a window

The maintainer's first goal, with its own page: [plan](plan.md). Left open by the first real batch:

- **Solder mask:** `--allow mask` leaves it out, and says [what that does](solver-notes.md#a-solder-mask-on-the-copper). Sonnet and KiCad boards could hold it, and mom25d could solve it with smaller cells.
- **Tees of unequal lines** in Genesys layouts have an assumed shape, with a NOTE. Compare one with a DXF that Genesys exports.
- **Copper on two layers** and stripline.
- **Parts of Genesys that are not known**: more than two coupled lines (`MCN4`, `MCN10` and others; Qucs-S has no model for them) and curved lines (`MCURVE`). Ideal lines (`TLE`, `TLP`) are [done](translation-results.md#phase-5-what-came-out-so-far), without loss.
- **Placeholders for parts that are not known** are [built](translation-results.md#phase-5-what-came-out-so-far), from Genesys to KiCad, Qucs-S, circuitRF and LTspice. NPN transistors, DC voltage sources, ammeters and transformers are real parts. Next:
  diodes, other transistors, current sources, networks and coupled ideal lines of Genesys, each from a workspace that somebody made and may share; devices into Genesys, and boxes for the unknown parts of Qucs-S and circuitRF schematics.
- **LTspice:** its drawings are read since 2026-12-29. Not yet: coupled inductors as a transformer, jumpers, controlled sources, and p-channel transistors. The [library of microstrip parts](solver-notes.md#microstrip-parts-for-ltspice) could also make KiCad's schematics calculable in ngspice.
- **Losses of L and C:** `CAPQ` and `INDQ` have a Q. Here they are ideal. Qucs-S and circuitRF have such parts.
- **Coplanar, differential and common mode ports**, and layouts without a ground below: antennas and coplanar lines are refused. Sonnet could hold some.
- **circuitRF's ground pour, and a ground box we can choose.** A circuitRF layout (`.clay`) is plain JSON. Its ground pour is one polygon on layer 2 (the bottom copper), made by Draw Ground Pour: the copper's extent plus a margin, 1.27 mm (5 substrate heights) for the diplexer. Checked 2026-12-30: rfsolve's reader ignores it, so no check compares it. Left: write the pour from the box walls of `circuit.toml` for the solvers that take a finite ground; the metal lid is not in the 2D layout (circuitRF has it in its 3D solid model, not tried). Not yet: whether circuitRF's pour and the ground the solvers assume give the same result.
- **Schematics from a layout** are [made from its standard elements](../rfsolve/README.md#a-schematic-from-a-layout). What has no circuit model is a box to finish by hand (`--allow placeholders`). Left: slanted lines that end at a tee, a taper or a port, or that couple; real models for three or more coupled lines, two of unlike width, and parts and vias in a wide plate or a tee; the S-parameters of a field solver put into the box without hand work; and the same help in the other direction: a Qucs-S schematic with R, L, C or lines that cannot lie as drawn still gives no board at all.
- **circuitRF schematics made from a layout:** they are drawn close together since 2026-12-30 (`tidy.py`). Left: a title and board data on the sheet, a note that circuitRF adds open ends and steps itself, long sides of rings (`wilkinson`, the diplexer), and chains of coupled lines inside a larger circuit in one row (the diplexer).
- **Steps whose lines are not centred.** The Qucs-S schematic from a layout has an inductor for a common edge, at low frequency. Left, for us or anybody who wants it:
  its rise with frequency (from 1.112 to 6.0 mm it doubles up to 10 GHz; `microstrip.step_of_guides` knows it); the same in `rf_step` for LTspice, whose constants are fitted to centred steps; in circuitRF and KiCad, best by asking the author of circuitRF;
  steps between centred and in line, for which there is [another formula](outside-material.md#candidates-not-in-the-repository) to review; and coupled lines, where `from-qucs` only tells the value. Compare each with a field solver first.
- **The record of kind 9** in Genesys layouts, in some files with special vias, is not understood.

## The report of a run

[Built](../rfsolve/README.md#start-your-own-board-in-four-steps) on 2026-12-31. Left:

- a co-simulation with ports across the parts, for several settings: [in steps](parts.md#steps);
- where a solver moves copper edges to its own grid, drawn over the copper;
- the finer mesh as a check, in the same report.

## Reading Gerber, GDSII, STEP, FreeCAD and others

[Ways that work today, and the effort to build them in](other-formats.md), 2026-12-30: also STEP, SVG, PDF and other board programs, and FreeCAD models with named sizes: in is built (`rfsolve sweep`), and out (`rfsolve convert --to freecad`). True 3D models come later.

## Our own versions, updates and lasting file formats

Version, changelog, look for updates, the package and the rules for `.rfnet` and the settings files are built. [Left](releases.md#still-to-do).

## Newer versions of the solvers

[Built](updates.md) on 2026-12-31: results name their versions, and `rfsolve trial` compares a new release with the tested one. Left: openEMS, KiCad, Qucs-S and Qucs-RFlayout, which are written down but not tried.

## Palace, a 3D finite element solver for chips (not installed)

[Palace](https://github.com/awslabs/palace) (Apache-2.0, from AWS) is a 3D finite element solver for computational electromagnetics, the one that V. Mühlhaus uses with [gds2palace](related-repos.md) for chip layouts in GDSII. Checked on 2026-12-30 from its public repository and on the lab computers:

- **Needs:** CMake 3.27 or later, a C++20 compiler, an MPI distribution, and internet during the build (most dependencies download). GPU support is optional.
- **Here:** CMake 4.2.3 and GCC 15 with gfortran are present. There is no MPI: `mpicc` is GCC. No spack, conda, docker or CUDA, and no administrator rights to install MPI system-wide.
- **Route without root:** an MPI in a user folder, then Palace built from source. Not tried; a guess is one to a few hours per machine.
- **Unknown:** whether it would be useful for our work at all. Our layouts are boards, not chips, and no test of Palace on a board has been made. Before anything is installed, decide on one board from [`circuits/`](../circuits/) and what it would show that the solvers we have do not.

## Small repairs of the solver inputs

From the comparison of 2026-12-28 ([findings](solver-notes.md#traps)):

- EMerge 2.8.9 with its fine mesh, which is about `normal` for EMerge 3 now, stopped on four circuits: three times no mode is found at a port, once the memory of 48 GB is not enough. On circuits with stubs it is far from the others, and where the fine mesh runs it does not cure that: try the adaptive mesh.
- The roughness of the copper: the programs agree on the K-band diplexer with smooth copper, but rough copper of the same 1.9 µm moves its upper band edges by 0.14 to 0.19 GHz in mom25d and by 0.06 to 0.08 GHz in Hertzon 3D. Find out which is right, best with a measured line of known length. Check also whether the εr of the data sheet already contains a part of it.
- The thickness of the copper: [all solvers take a sheet here, and a solid in EMerge moves the edges of a filter with 0.128 mm gaps by 0.5 %](solver-notes.md#traps). What `rfsolve` would need, as an option for EMerge: the copper polygons, from 0.6 mm inside the ports, drawn up as solids on the sheet;
  fine cells only in the narrow gaps; and the loss on the surface of the solids (only perfect copper was tried). Two sheets in mom25d are not good enough for 35 µm. The K-band diplexer was not tried.

## Origin files: gaps

[Which formats have one](../circuits/README.md#origin-files-one-for-each-open-format), since 2026-12-31. The maintainer wants at least one, better two, for each open format, that can be checked and agree with themselves. Left: a second circuitRF schematic that its own editor saved; a GDSII file with a value from outside; and last LTspice, whose drawings the check does not read yet.

## Edges on the grid of mom25d

- **Small cells only where they are needed.** The thinnest slanted or curved copper sets the cells of the whole board, also of the 100 mm feed lines. On [`bandpass-9th-kicad`](../circuits/bandpass-9th-kicad/README.md) thin tracks in the ground areas make 478,000 unknowns (normal, 0.1 to 2 GHz); with cells of 1 mm it would be 56,000. Left: leave out copper that hardly matters, or a finer grid only at it. It changes results, so compare first.

Every run has [exact copper edges](solver-notes.md#traps) since 2026-12-29. Left: `rfsolve sweep` still makes a new grid for each value, so a line more or less can show as a small jump. Only studies with etching have a [following grid](../GLOSSARY.md#solvers). It needs the same edges in all cases, which a changed length gives and a new part does not.

## Parameter sweeps and tolerance analysis

Built, with its own page, which also says what is left: [plan](sweeps.md). First circuits: the [29 GHz filter](../circuits/filter-29ghz/README.md) and the
[K-band diplexer](../circuits/diplexer-kband/README.md), because their tolerances were studied before.

## K-band diplexer: what is left

The [circuit](../circuits/diplexer-kband/README.md) is imported from the maintainer's DXF and solved in its metal box. Open points:

- The two filters alone, as in the published plot.

## Writing Genesys workspaces

**It works.** A trial file, a filter with two folded stubs and 15 parts and equations, was put together by a program from part records of existing
workspaces. On 2026-12-28 the maintainer opened it in Genesys, solved it, added a graph and saved it. Genesys changed no value of ours, only its own numbers of the nets.

`rfsolve convert --to genesys` now [writes them](translation-results.md#phase-5-what-came-out-so-far). Next:

1. Done on 2026-12-29: four written examples opened, solved and saved in Genesys ([results](translation-results.md#phase-5-what-came-out-so-far)). Left: does Genesys make a right layout from them?
2. Nets that are joined by a name only: no workspace that has them was there to learn from. The writer uses them only when wires cannot do it, and says so.
3. Later, a layout from a KiCad board. Harder: its binary block has fields that are not understood. Importing a DXF in Genesys may do instead.

## Other circuits on the site

| Source | Usable part | Missing |
| --- | --- | --- |
| 4 to 8 GHz doubler | Wilkinson divider, delay line, tapped quarter-wave resonator; about 25 x 35 mm | dimensions; resistor and transistors in the solver |
| 12 GHz PIN switch | the lines that tune the diodes | dimensions; diode model |
| [Tuned UHF filter](../circuits/uhf-pin-filter/README.md), October 2024: in `circuits/` since 2026-12-31 | resonators with PIN diodes | its co-simulation is a script of its own; as an option of `rfsolve run` it would serve every board with parts |
| Resistive FET mixer, 12 GHz LO | the diplexer for 5 and 17 GHz; box of 15 x 15 mm | dimensions; FET model |
| Genesys user event, 2009 | 7.5 GHz pair of patches: effect of a feed that is not symmetrical | dimensions; radiation patterns in `rfsolve` |

Circuits with diodes or transistors need the layout solved with extra ports where the parts sit, then combined in Qucs-S. `rfsolve` cannot do
that yet.

## circuitRF layouts: what is left

`rfsolve` [reads them](../rfsolve/README.md#start-from-a-circuitrf-schematic-and-layout). Not yet:

- Parts inside cells of their own, and parts with more than two pads.
- R, L and C in circuitRF, Hertzon and Fieldforge: a port at each part, and the part added afterwards with circuit theory.
- The curve of circuitRF's own circuit models in the plot, as for Qucs-S.
- Tell the circuitRF project that KiCad 10 does not open the `.kicad_pcb` files of version 1.11.7: a byte-order mark at the start, `(net 0)` without a name, and
  footprint texts without a type.

## Translation as a part of other programs

Another program can [call the translator with a neutral netlist](rfnet.md). To make that easy to ship:

- **Windows:** [what works and what is not connected](install.md#5-windows). Next would be KiCad boards: its own Python in its program folder instead of `/usr/bin/python3`.
- **Genesys without numpy:** its reader keeps tables as arrays of numpy. Schematics alone could do without.
- Read KiCad schematics that somebody drew, so that they can come back too.
- **[RFdudeSmithChartV2](https://github.com/llascari/RFdudeSmithChartV2) uses the export from here:** a matching network made on the Smith chart goes to Genesys, KiCad, Qucs-S, circuitRF and LTspice, as a [neutral netlist](rfnet.md). It is a C++ program for Linux and Windows under the MIT licence, so it would call `rfsolve` as a separate program. It has an LTspice export of its own, which the maintainer has not tested much: compare it with ours.

## Sonnet projects: what is left

`rfsolve` [reads](../rfsolve/README.md#start-from-a-sonnet-project) and [writes](../rfsolve/README.md#to-sonnet) `.sonx`. Not yet:

- The old `.son` format. Sonnet itself can save it as `.sonx`. Before writing a reader, look at [PySon](https://github.com/PainterQubits/PySon).
- Components (R, L, C) in both directions, and edge vias to ground.
- Two signal layers and stripline: every solver input here has one layer, so this is a change of the whole program.
- Openings in the ground. The prepared board cannot hold them, so no solver gets them.
- [Tolerances in its own format](../rfsolve/README.md#a-sonnet-project-in-its-own-format): holes, the window, starting Sonnet on Windows (built, not tried), and etching of metal whose pieces meet in the middle of an edge.
- mom25d stops at `no mesh edges on the gap cut` when the lines of two folded stubs on 0.127 mm alumina get 0.0302 mm narrower (2027-01-01).
- The same for a Hertzon project: `vary` changes its variables, but makes no tolerance report.

## Curved lines in openEMS

They [work since 2026-12-30](solver-notes.md#traps), with mesh lines at even distances. Left: `fast` puts the notch of a round stub 15 % below EMerge's (no hole, 2026-12-30).

Inductors work too, with the full time step. Left: their loss, which openEMS leaves out.

## Measured data

The maintainer said on 2026-12-29 that no new measurements are to be expected soon: do not plan on them and do not ask the maintainer again. **Measured boards of others are very welcome,** with their files, the stackup and a licence that allows sharing. Some older boards of the maintainer could be tried. Two limits then:

- The calibration of the analyzer would be best effort. Compare magnitudes first, and phase only if the calibration planes are known.
- Nearly all have ENIG plating (nickel and gold). Nickel conducts badly and is magnetic, and the current crowds at the edges, where it is plated too. So they are no test for a model of loss or of rough copper; they can still
  test frequencies and shapes.

Until then the checks are published measurements, theory, and solvers with different methods.

## Small structures still to add

- Branch-line coupler: the simplest circuit with four ports. Sheen et al., 1990, have one with a measurement; the paper is needed for its sizes.

## The DXF scripts in py/

From the notes of October 2026. Writing `.sonx` directly, their first point, is done: `rfsolve to-sonnet`.

- Names instead of numbers in the Python code made from a DXF (stub length, width, gap), so that a layout can be varied.
- A fixed list of DXF layer names and the Sonnet metals they become.
