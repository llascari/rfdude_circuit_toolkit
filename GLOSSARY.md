# rfdude_circuit_toolkit glossary

The words this repository uses with a special meaning, and the ones that can mean several things. This is the only list: other documents link
here. The [glossary skill](.github/skills/glossary/SKILL.md) says how to keep it up to date. RF words that mean here what a textbook says are left out.

**Use** gives the wording for new text, plots and messages. Commands, options, file fields and column names keep their names.

Words about sample rates, captures, baseband boards and modems belong to other projects of the maintainer, which are not public.

## Words that need a second word

Never use these alone if the reader could take them for something else.

| Word | It can mean | Use |
| --- | --- | --- |
| **reference** | Data to compare with (`--reference`), the plane where a result holds, or the name of a part in KiCad (P1). | **reference data**, **reference plane**, **footprint reference** |
| **baseline** | The solver that the others are compared with. It is not the truth, and it is not the reference data. | **baseline solver** ([comparing](#comparing-results)) |
| **box** | The metal housing that belongs to a circuit, the one that Fieldforge puts around every board because its method needs one, or the drawing of a part that is not known. | **metal box** (`--box`), **Fieldforge's own box**, **placeholder** |
| **open** | A board with free space above it, a line that ends without a connection, or software with public source. | **open board**, **open end** or **open stub**, **open-source** |
| **cover** | The metal lid of the metal box, or the distance from the board to it (the field `cover`). | **metal cover**, **cover height** |
| **height** | From the ground to the lines, or from the board to the metal cover. | **board height**, **cover height** |
| **board** | The KiCad file, the material, or the circuit that was made. | **board file**, **laminate**, **made board** |
| **edge** | The side of a copper shape, where the current crowds, or a frequency where a band starts or ends. | **copper edge**, **band edge** |
| **−3 dB point** | Where \|S21\| crosses −3 dB, or where it is 3 dB below its best value. A filter with 1 dB of loss has two different answers. | **−3 dB**, **−3 dB from the best** ([comparing](#comparing-results)) |
| **sweep** | Many frequencies of one board, many boards, or a list of jobs for the lab computers (`fleet sweep`). | **frequency sweep**, **parameter sweep**, **fleet job list** |
| **points** | Frequencies that a solver really solved, or frequencies in its file. | **solved points**, **output points** |
| **adaptive** | The mesh is refined until the result settles, or the solved points are chosen until the curve settles. | **adaptive mesh**, **adaptive frequency sweep** |
| **converged** | A finer mesh no longer changes the result; the curve through the solved points no longer changes; a time domain run has lost its energy; or the voltages of an operating point no longer change. | **mesh-converged**, **sweep converged**, **energy decayed**, **DC solution converged**. "The solver finished" is none of these. |
| **normal**, **fast**, **fine** | The setting `--quality`. Each solver translates it into its own mesh, so two solvers at "normal" are not equally accurate. | **`--quality fine`**, and the solver |
| **roughness** | RMS height (Sq, Rq) or peak to valley (Rz) of the copper surface. Rz is several times larger. | **RMS roughness**, **Rz** ([materials](#board-and-materials)) |
| **loss** | What is missing at the other port, which includes reflection, or what turns into heat. | **insertion loss**; **conductor loss**, **dielectric loss** |
| **error**, **difference** | Distance from a known truth, or distance between two results. | **error** only against a measurement or an exact solution; else **difference** |
| **model** | The equations for microstrip parts in Qucs-S, the geometry that a field solver gets, or the SPICE parameters of a diode or transistor. | **circuit model**, **solved board**, **device parameters** |
| **simulated** | Computed by circuit models, or by a field solver. | **circuit model result**, **solver result**. Both are never "measured". |
| **cell** | One piece of a mesh, or in circuitRF one design with its schematic and layout. | **mesh cell**, **circuitRF cell** |
| **circuitRF** | The solver, or the program whose layouts `rfsolve` reads. | **the circuitRF solver**, **a circuitRF layout** |
| **project** | A Hertzon file, a KiCad project, or this repository. | **Hertzon project** (`.hzn`), **KiCad project**, **repository** |
| **check** | `rfsolve check` draws what the solvers will get; `install.sh --check` tests the installation; a comparison with something independent. | The command's name, or **compared with** |
| **source** | The file that a design is translated from, or a part that gives voltage, current or power. | **source file**, **DC source**, **signal source** |
| **substrate** | The dielectric of a board, or the silicon under a transistor. | **laminate** or **stackup**, **transistor substrate** |
| **native** | A file that the named program saved itself. Files that `rfsolve` wrote for it are not native, even if the program opens them. | **native file** ([why](docs/plan.md#core-examples)) |
| **master file** | The file that people edit for one view of an example: its board (layout) or its schematic. The solvers read the board named in `circuit.toml`. | **source of truth**, **truth file** ([where](circuits/README.md#where-the-truth-of-each-example-is)) |
| **origin file** | The file that a board here was made from, saved by another program or drawn by a person, never written by `rfsolve`. `[truth]` in `circuit.toml` names it, with the values that somebody else measured, published or calculated. A board has one or none. | **source file**, **original** ([where](circuits/README.md#origin-files-one-for-each-open-format)) |
| **example** | One of the four circuits that every reader is tested with, any circuit in `circuits/`, or a workspace that comes with Genesys. | **core example**, **test circuit**, **Genesys example** (never in this repository) |

## Solvers

**Open-source**, started by `rfsolve run`:

| Word in commands | Shown as | Method | Around the board |
| --- | --- | --- | --- |
| `mom25d` | mom25d | planar | open, or the metal box |
| `circuitrf` | circuitRF | planar | open |
| `fieldforge` | Fieldforge | planar | always a box: its own, or the metal box |
| `hertzon` | Hertzon, planar | planar | open |
| `hertzon-fem` | Hertzon, 3D | 3D finite elements, adaptive mesh | open, or the metal box |
| `emerge` | EMerge | 3D finite elements, fixed mesh | open |
| `openems` | openEMS | 3D time domain | open |

**Commercial**, usable if you have your own licence. `rfsolve` starts only Sonnet, and only [when you ask for it](rfsolve/README.md#a-sonnet-project-in-its-own-format). It writes their files, reads their files, and shows results that they saved beside the others:

| Program | Its solver | Around the board | With `rfsolve` |
| --- | --- | --- | --- |
| **Sonnet** ([Sonnet Software](https://www.sonnetsoftware.com)) | `em`: planar, on a grid of cells | always a metal box; its top may be open | layouts [in](rfsolve/README.md#start-from-a-sonnet-project) and [out](rfsolve/README.md#to-sonnet); `study --solver sonnet` writes a project for each case. [What its licence means for results](docs/commercial-programs.md) |
| **Genesys** (Keysight) | **Momentum**: planar; and a linear circuit simulator | open, or a metal box | [workspaces in](rfsolve/README.md#start-from-a-genesys-workspace) with layouts, schematics and stored results; schematics out |

**Circuit simulators** calculate a schematic with circuit models, not the fields of a layout: Qucs-S (with its simulator Qucsator-RF), circuitRF, the linear simulator of Genesys, and LTspice, which is free but not open-source. circuitRF and Genesys have both kinds, so say which one: **circuitRF's circuit models** or **its field solver**, **Genesys linear** or **Momentum**.


- **Field solver**: computes the fields of the drawn copper. The circuit models of Qucs-S are not one.
- **Planar solver** (also "2.5D"): solves only the currents on the copper; the layers and the ground go on for ever. Its method is the method of moments (MoM).
- **3D solver**: fills the whole space with a mesh.
- **Independent solvers**: different methods, or at least different code. `hertzon-fem` and `emerge` use the same engine with different meshes, so they
  confirm the mesh, not the method. Two planar solvers share the assumptions of the method.
- **Mesh cell**: one piece of a mesh. A **grid** is a mesh of equal rectangles, as in Fieldforge: a line can only be whole cells wide.
- **Triangle mesh** of mom25d: triangles whose sides lie on the copper edges, also slanted and round ones, small at the edges and large inside. The usual one since 2027-01-01.
  `--mesh grid` takes its rectangular grid, which draws such edges as a staircase. [What each is good at](docs/solver-notes.md#triangles-or-the-grid-in-mom25d).
- **Moved mesh**: the triangle mesh of the nominal board, moved with the copper, in each case of a study or sweep. So no case has a triangle more or less. A case whose copper is too different gets its own triangles, and the report names it.
- **Following grid**: with `--mesh grid`, the grid of mom25d in a study with etching. Every straight copper edge lies on a grid line, the lines are those of the nominal board, moved with the copper, and every cell that is copper there stays copper.
- **Edge cells**: narrow cells along a copper edge. The **edge correction** in openEMS is something else: the copper is drawn slightly narrower, because a
  line in a coarse mesh acts wider than it is.
- **Box resonance**: a frequency where a closed box rings by itself. Real for the metal box, an artefact in Fieldforge's own box.

## Board and materials

- **Nodal model**: a circuit model of a piece of layout with numbered connections, such as `MLIN`, `MSTEP` or `MTEE`, so that a circuit simulator can join it to others. The pieces where a line changes (step, tee, bend, gap, open end) are the
  **standard discontinuities**. A model has assumptions: `MSTEP` is a step between two *centred* lines.
- **Standard element**: a piece of copper whose shape has a nodal model: a line, slanted line, bend, tee, cross, taper or the pad of a via, and between lines a step, open end, gap or pair of coupled lines. `rfsolve elements` finds them. It says that a model *exists*, not that it is accurate there.
- **Slanted line**: copper of one width that leads from one line along x or y to another at an angle or as an arc. Its circuit model is a straight line as long as its middle.
- **Joint**: where a line ends at a bend, tee, cross, step, taper or open end. **Too close**: the end of a line nearer than 3 board heights to another line that it does not belong to. They couple, and no nodal model has that.
- **Board height** (h): thickness of the dielectric from the ground to the lines.
- **εr, tan δ**: the values in the board file. **Effective permittivity** (`eps_eff`) is what the wave on the line sees, air included, and is lower.
- **RMS roughness**: `roughness` in `circuit.toml`, in µm, on the side of the dielectric, as copper foil data sheets give it. mom25d gets it
  unchanged ([why](docs/solver-notes.md#roughness-of-the-copper)).
- **Electrodeposited foil, rolled foil**: two ways to make copper foil. Rolled is much smoother.
- **Smooth copper**: roughness 0. It still has the resistance of copper. **Lossless** means a perfect conductor.
- **Metal box**: walls and cover from `[box]` in `circuit.toml`. `--box` solves the circuit in it.

## File formats

Designs of other programs that `rfsolve convert` reads or writes. `rfsolve formats` says what each can hold, and what is missing on your computer:

| Format | File | Word in commands | What is in it |
| --- | --- | --- | --- |
| **KiCad board** | `.kicad_pcb` | `kicad` | layout, ports and stackup. Box, roughness and band are in the `circuit.toml` beside it |
| **DXF** | `.dxf` | `dxf` | outlines only; the stackup is typed in. Our own files also have ports and vias, on layers of their own |
| **Sonnet project** | `.sonx` | `sonnet` | layout, box, ports and frequencies, as XML; Sonnet 19.5 and later. The older `.son` is plain text and is not read |
| **Genesys workspace** | `.wsg`, before about 2014 `.wsx` | `genesys` | all of a project in one file: schematics, layouts, equations and stored results. We write schematics, not layouts. The much older `.wsp` is not read |
| **circuitRF layout** | `.clay` | `circuitrf` | the drawn copper of a circuitRF cell |
| **circuitRF schematic** | `.csch` | `circuitrf-sch` | the schematic of a cell |
| **Hertzon project** | `.hzn` | `hertzon` | layout with ports and frequencies. Written, not read |
| **EMerge script** | `.py`, named `…_emerge.py` | `emerge` | a Python program that draws, meshes and solves a layout with EMerge. Written, not read. [How to use it](docs/howto.md#experiment-with-emerge-in-python) |
| **FreeCAD model** | `.FCStd` | `freecad` | layout as solid bodies; each line has a width and a length with a name. Written by `convert`, read by `rfsolve sweep` |
| **Qucs-S schematic** | `.sch` | `qucs` | schematic; a layout can be made of it |
| **KiCad schematic** | `.kicad_sch` | `kicad-sch` | schematic with our microstrip symbols. Written, not read |
| **LTspice schematic** | `.asc` | `ltspice` | schematic; microstrip parts come as a library beside it |
| **Neutral netlist** | `.rfnet` | `netlist` | parts, nets and values in SI units, as JSON, for programs that `rfsolve` has no reader or writer for. [What is in it](docs/rfnet.md) |

Files that are no designs:

| File | What it is |
| --- | --- |
| **Touchstone** (`.s1p`, `.s2p`, ... `.sNp`) | S-parameters at a list of frequencies, for N ports: every solver result, and most measurements |
| `circuit.toml`, `study.toml`, `sweep.toml`, job files of `convert` | our own [settings files](docs/releases.md#file-formats): a circuit, a tolerance study, sizes to try, a translation |
| `board.json` | the **prepared board**, [below](#ports-and-results) |
| `.csv` | tables of a study, a parameter sweep or a translation, for a spreadsheet |

## Ports and results

- A **circuitRF workspace** is the folder that holds the cells and the technology (the
  stackup). A **generated cell** is copper that circuitRF computes from the parameters of one part, such as W and L of a line.
- **Reference planes of a Sonnet project**: distances from the walls, one for each side. They mean the same as ours below.
- **Microstrip symbol**: a KiCad symbol for drawn copper, such as a line or a tee, from the library `RF_Microstrip`. It has nets and sizes but is no part: not on the board, not bought.
- **Ideal line**: a line in a schematic given by its impedance and its delay, not by its copper: an angle in degrees at a frequency, or a length with the effective permittivity. It has no width, no board and, here, no loss. Two **ideal coupled lines** have these values for the **even mode** (both lines driven alike) and the **odd mode** (driven against each other).
- **Placeholder**: a box in a written schematic for a part that `rfsolve` does not know, such as a transistor of a kind that it has no equations for. It has the pins, nets, model name and values of the source, but no model to calculate with, and every simulation stops at it.
- **Device**: a diode, bipolar or **field effect transistor** (junction FET or MOSFET), DC source or ammeter in a schematic, with its **device parameters**, such as Is and Bf. A **usual value** is what SPICE takes for a parameter that the file does not state; the sheet names it.
- **Design inside a part**: a part whose model is another design of the same Genesys workspace, for example a transistor with the inductances of its package. It is drawn as what it holds, with the name of the part in front (`Q1_LB`).
- **Ideal transformer**: two windings with a **turns ratio** N to 1, primary to secondary, and nothing else: no loss, no inductance. 50 ohm at the secondary looks like 50 N² ohm at the primary.
- **Lead inductance**: that of the wires between a transistor and its pins. Genesys has it inside the transistor, our schematics as inductors (`Lb_Q1`). **Substrate diode** (`Dsub_Q1`): drawn for the capacitance from the collector to the transistor substrate, which is on ground.
- **Operating point**: the direct voltages and currents of a circuit with diodes or transistors. Its S-parameters are those of small signals around this point, so a missing DC source changes them.
- **Port**: a footprint P1, P2, ... with one pad at the end of a line. Every solver has its own way to drive it. In a schematic it is a numbered pin with an impedance to ground; it gives no direct voltage.
- **Port across a part**: a port between the two pads of a part, in place of the part. A board that is solved once with them can take any values of the parts afterwards, in a circuit simulator or in `rfsolve run --part` with mom25d. That is a **co-simulation**.
- **Block sheet**: a schematic with the solved copper as one block with N ports, and every part connected to it ([example](docs/parts.md#the-copper-as-a-block-in-a-schematic)). Its **row at 0 Hz** is not from the solver, but from what touches what.
- **Part from a file**: a part with two pads whose [S-parameter file](docs/parts.md) stands in the place of its value. In a `.s2p` file the part is measured **in series**, between two lines, or **in shunt**, from the line to ground; only the first is used here. Its **way to ground**, the small capacitance from each side to the ground of the maker's board, is left out.
- **Reference plane**: the centre of the port's pad. All results are moved there, and are in 50 ohm.
- **Port line**: line that a solver adds between the pad and its own port, for example to the wall of the box. It is removed from the result.
- **Stored result**: one that a program saved in its own file, such as Genesys in a workspace. It can be **out of date**: older than the last change of the design.
- **Result**: one Touchstone file per solver, with a `.json` file of the same name for time, computer and warnings. A **results folder** (`*_results/`) holds those of one
  run and is not in Git. **Kept results** are copies by date in the shared artifact folder ([`rfsolve keep`](rfsolve/README.md#keep-results)).
- **Layout record** (`Layout`): one layout in memory between two file formats: copper, stackup, ports, vias, parts, box, band. A **format table** says what each file format can hold of it.
  **Lost** means left out with a message, **approximated** a little different, **refused** not written because it would be another circuit.
- **Schematic record** (`Schematic`): the same for a drawn schematic: parts with their pins, nets and sizes, wires, formulas, one board, band. **Laid out anew**: written with named nets in place of wires, because the drawing in the source does not show its connections.
- **Recipe**: one of the [usual jobs by name](docs/howto.md#the-usual-jobs-by-name), such as `rf-solve`: it asks for what is missing and starts an ordinary `rfsolve` command. Not a job file, which stores the answers of one translation.
- **Conversion job file** (`.toml`): inputs, formats and answers for `rfsolve convert`. An **answer** is what a file does not say itself, such as the stackup of a DXF.
- **Recognized schematic**: a schematic that was made from the copper of a layout, from its [standard elements](#board-and-materials). A **proposal**: it can be another circuit than the designer meant, so compare it with a field solver.
- **Read back**: a file that we wrote is read again and compared with its source. It finds faults of the writer, not of the reader: both sides come through our own readers.
- **Prepared board** (`board.json`): the board as every solver gets it. The same file for all is what makes a comparison fair.
- **Measured**: with an instrument, on a made board. **Published**: read from a paper or a plot, measured or not; say which.

## Comparing results

- **\|dS\|** (also written \|ΔS\|): \|S − S_baseline\|, the size of the difference of two complex S-parameters. **Linear, without a unit; not dB and not percent.** 0 is the same, 1 is as large as the whole incident wave, 2 is the most that two passive results can differ.
  - **Computed** at each frequency that the solver solved and the baseline covers, with the baseline interpolated there (cubic spline). At each frequency only the S-parameter that differs most counts. `|dS| med` and `|dS| max` are the median and the largest of these values over the band.
  - **It counts phase as well as magnitude**, so it has no fixed value in dB. 0.25 can be \|S21\| of 0.75 instead of 1 (−2.5 dB instead of 0 dB), or the right magnitude with a phase that is 14° off. On a steep edge a small shift in frequency makes it large.
  - Between two versions of one solver the older one takes the place of the baseline; the text says so.
- **Frequency error**, in %: 100 · (f / f_other − 1), where f is the frequency at which a curve passes a named level in dB, or is lowest. Plus: too high. **"The solvers agree within … %"** is the same between the highest and the lowest solver.
- **Baseline solver**: named by `--baseline`, else the one with the smallest median difference from all others. It can change when a solver is added, so
  a table names it.
- **−3 dB, −20 dB** (`-3dB GHz`, `-20dB GHz` in `summary.txt`): the first frequency where \|S21\| falls through that level. For a band-pass filter that is the upper side.
- **−3 dB from the best, −20 dB, as "a to b"**: the first and last frequency above the level. "..." means the band ends first.
- **Best S21**: the largest \|S21\| in the band, in dB. It includes reflection, so it is the smallest insertion loss, not the heat.
- **Power** (column `power`): the largest sum of \|S\|² that comes out for one driven port. Linear: 1 is all of the incident power. Above 1 a result is not physical; well below 1, power is lost or
  radiated.
- **Ref pass, ref stop**: median difference in magnitude, in dB, from the reference data, in and outside its passband. Magnitude only, because connectors
  shift the phase.

## Many cases

- **Case**: one combination of values. **Nominal case**: the values of the design.
- **Parameter sweep**: dimensions, materials or the values of parts are changed on purpose, to tune a design or to see what matters. [`rfsolve sweep`](rfsolve/README.md#sweep-the-sizes-of-a-schematic) does it for named sizes of a schematic and for R, L and C of a board, [`rfsolve vary`](rfsolve/README.md#with-hertzon) for a Hertzon project.
- **Goal** (of a sweep): a band edge, or the centre or width between two, and the frequency where it shall be. `rfsolve sweep --goal` searches the value of one size that puts it there. Not the same as the **limits** of a design, which are met or not met over a band.
- **Tolerance analysis**: everything varies within what the board maker allows, to see whether the design still meets its numbers.
- **Named size**: a name in an equation of a schematic, such as `W1=1 mm`, that lines use in place of a number.
- **Study**: one tolerance analysis, with all that it needs in a `study.toml`: [`rfsolve study`](rfsolve/README.md#what-tolerances-do).
- **Registration error**: all holes of a board are shifted together against the copper. A **random drill error** (`scatter`) shifts each hole on its own.
- **In its own format** (a study or sweep): each case is a copy of the original project with only the chosen values changed, not a project made anew from the prepared board. [Which programs](docs/howto.md#know-which-designs-can-be-varied-in-their-own-format).
- **Report on a part**: a report on the cases that are solved so far, made while a run works or after it was stopped. It says how many cases are missing. The report at the end of a run is the full one.
- **Random board**: a case on which everything that varies has a random value inside its limits.
- **Corner**: a case with every value at one of its limits.
- **Yield**: the share of boards that meet all limits of the design. An **estimated yield** comes from a fit to a few solved cases, a **solved** one from counting solved random boards. Say which.
- **Etching**: how much wider or narrower a made line is than the drawn one. Here always the change of the **width**, + for wider: each edge moves half of it, each gap changes the opposite way, and the ports stay. Say so when a number is per side.

## Computers

- **Lab computers**: `lab-a`, `lab-b` and so on. Their real names stay out of this repository. **Workers** are the ones that nobody works on.
- **Fleet**: all of them, and the [`fleet`](https://github.com/llascari/spare-computer-fleet) command that gives them work: a small separate program, public since 2026-12-31. Nothing here needs it.
