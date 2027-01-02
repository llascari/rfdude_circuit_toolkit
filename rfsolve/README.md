# rfsolve: one microstrip layout, several electromagnetic solvers

Draw a planar RF circuit in **KiCad**, or start from a **Qucs-S schematic**, a **circuitRF layout**, a **DXF drawing**, a **Genesys workspace** or a **Sonnet project**. One command solves it with up to six
independent open-source solvers and puts the results in one plot, with measured data if you have it. Where independent
methods agree, you can believe them. Where they do not, the plot shows it before you order a board.

| Solver | Method | Typical time (examples) |
| --- | --- | --- |
| [openEMS](https://www.openems.de) | 3D time domain (FDTD), open space | 8 to 15 min |
| [EMerge](https://github.com/FennisRobert/EMerge) | 3D finite elements, open space; a second opinion for planar circuits | 3 to 15 min |
| [mom25d](https://github.com/erdarnel/mom25d) | planar method of moments, open space | 0.5 to 2 min |
| [Fieldforge](https://github.com/0xSufi/fieldforge) | planar method of moments in a metal box, like Sonnet | 9 to 25 min |
| [circuitRF](https://github.com/potatobeanradio/circuitRF) | planar method of moments, open space | 10 s to over an hour |
| [Hertzon](https://github.com/c8501024/Hertzon), planar | planar method of moments, open space | 5 to 20 s |
| Hertzon, 3D (`--solvers hertzon-fem`) | EMerge with an adaptive mesh, open space or metal box | 4 min to over an hour; only on request |
| Sonnet (`--solvers sonnet`) | planar, on a grid of cells in a metal box; commercial, for whoever has it | only on request, with [your own licence](#a-sonnet-project-in-its-own-format); never part of `all` |

**Sonnet and Genesys (Momentum)** are commercial solvers, and [making files for the commercial programs](../README.md#files-for-sonnet-genesys-and-ltspice) is a main purpose of `rfsolve`. With your own licence they are part of the comparison on your computer: it brings designs [to Sonnet](#to-sonnet) and takes the stored results of [Sonnet](#start-from-a-sonnet-project) and [Genesys](#start-from-a-genesys-workspace) into the same plot.

**Nothing to remember:** [`rf-solve`, `rf-translate` and nine more](../docs/howto.md#the-usual-jobs-by-name) do the usual jobs by name and ask for what is missing. The rest of this page is about the full commands.

## Start: your own board in four steps

```bash
rfsolve new my_filter                 # my_filter.kicad_pcb: a 50 ohm line with two ports, ground and stackup
kicad my_filter.kicad_pcb             # draw: change the line, add copper on F.Cu, save
rfsolve check my_filter.kicad_pcb     # one second: what the solvers will get, with a picture
rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d      # half a minute; the results are in my_filter_results/
```

Your material: `rfsolve new my_filter --er 3.66 --height 0.508 --tand 0.0037`. Later, change it in KiCad under
*Board Setup > Physical Stackup*. Without `--solvers`, all solvers that are installed run, one after another, and that can take hours. `--fleet` sends them to other
computers of yours, [once you have set that up](../docs/install.md#6-use-other-computers-too).

**A solver cannot take the whole computer.** On Linux with systemd it gets at most 80 % of the memory that is free when it starts, then it is stopped alone, and `rfsolve` says so. The desktop may show
"Application Stopped" at that moment. `--memory 16G` sets another limit, `--minutes 30` a time limit, `--threads 4` leaves processors for your own work (openEMS takes [only 4 by itself](../docs/solver-notes.md#openems-threads), because more hardly help it). They hold here and with `--fleet`, for `run`, `study`, `sweep` and `vary` (there the processors are `--cores`).

The results are in `my_filter_results/`:

| File | What is in it |
| --- | --- |
| `report.pdf`, `report.md` | **read this first:** the values of others that `circuit.toml` names, where each curve passes 3 and 20 dB below its best value and how far the solvers are apart, the curves, the schematic, the copper and the stackup that the solvers got, their versions, mesh, time and memory, and which one failed and why |
| `summary.txt` | more numbers ([its columns](../GLOSSARY.md#comparing-results)) |
| `compare.png` | the curves, the difference between them, and the copper |
| `mom25d.s2p` and so on | one Touchstone file for each solver, for Qucs-S, scikit-rf and other tools |

- **The PDF** needs nothing more: `rfsolve` draws a plain one itself. If a program `report-pdf` (Markdown in, PDF out) is in the `PATH`, that one is used, except in a Git repository that does not ignore the results folder: then there is only the Markdown file.
- **The schematic** is the one beside the board with the same name, from Qucs-S, circuitRF or KiCad, drawn by that program itself, without a window. A circuit folder can name others: `report_schematic` in `circuit.toml`. A sheet with more than 40 parts gets a close-up too.
- `rfsolve compare my_filter.kicad_pcb` writes all this again from results that are there.

## Can a circuit simulator do it?

```bash
rfsolve elements my_filter.kicad_pcb        # or a layout of Sonnet, Genesys, circuitRF, a DXF with --height
```

It needs no solver and looks only at the shapes. Each piece of copper that is a [standard element](../GLOSSARY.md#board-and-materials) (line, step, tee, bend, coupled lines and so on) gets its colour; what no circuit model describes gets a number, and is left to a field solver:

![The 29 GHz filter: all copper is standard, but at two places the end of a resonator is close to the wide line](../docs/images/elements_filter_29ghz.png)

- **All copper has an element, and still two numbers:** the end of a resonator is only 0.25 mm from the corner of the wide line. They couple, and no model of a step or an open end knows that. A short taper or spacer there would avoid it.
- A line shorter than the board height between two joints is named too: their models do not know that they act on each other.
- Lines and joints must run along x or y. Between two such lines, a line at 45 degrees or an arc of the same width is an element too, a [slanted line](../GLOSSARY.md#board-and-materials). Other slanted or round copper has none.
- It says that a model exists, not that it is accurate, and it changes nothing. For the schematic itself: [`rfsolve convert my_filter.kicad_pcb --to qucs`](#a-schematic-from-a-layout).

## Start: from a Qucs-S schematic

Draw a circuit from microstrip parts (line, step, tee, open end, via) with one substrate, and a power source (`Pac`) at each
port, numbered 1, 2, 3 ... Save it as `my_filter.sch`, then:

```bash
rfsolve run my_filter.sch --band 0.5:6 --solvers mom25d
```

This makes `my_filter.kicad_pcb` and solves it. The plot also shows the result of the schematic's own circuit models. You can
then edit the board in KiCad and run the same command again: it uses your edited board (`--redraw` makes it again from
the schematic, and your edits are lost).

**Steps at coupled lines:** where a wider line meets a coupled one, the board gets both with a common edge at the gap, not centred, so that no corner comes into the gap. A NOTE says so. It stays centred, with a NOTE, where both ends hang together or other lines would touch.

Sizes may be in mm, um, cm, mil or in. Every line on the board is compared with its size in the schematic.
Anything else that is connected to the lines, such as a resistor, is **refused**: without it the board would be another circuit. What stands apart, such as a second circuit that shows a
measurement, is left out with a NOTE.

## Start: from a circuitRF schematic and layout

[circuitRF](https://github.com/potatobeanradio/circuitRF) draws the layout from a schematic and keeps the two in step
([its manual](https://potatobeanradio.github.io/circuitRF/reference/layout-editor.html), "Schematic ⇄ layout"). Put a numbered Port part at each end, run
*Update Layout from Schematic*, save, then name the cell folder or its `.clay` file:

```bash
rfsolve check my_workspace/my_filter                       # what the solvers will get
rfsolve run my_workspace/my_filter --band 0.5:6            # results in my_filter_results/ of the folder you are in
rfsolve from-circuitrf my_workspace/my_filter              # my_filter.kicad_pcb, to go on in KiCad
```

Copper, ports, vias to ground, R, L and C and the stackup come from the layout and its schematic, so there is nothing else to type. `run` and `check` read the layout again every time: a change
in circuitRF is in the next run, and an edit of the board inside `my_filter_results/` is lost. The workspace is only read.

- One signal layer over its ground plane, as for every board here. Copper on a layer between them is refused.
- Parts: Resistor, Inductor and Capacitor with a Footprint. Values may be variables or simple formulas (`2*C0 + 1pF`). A part with another value, more pads,
  or inside a cell of its own is left out, with a warning.
- The ground is solid. A warning says so if you drew openings in it.
- circuitRF does not keep its generated copper in Git. After a clone, or with another version of circuitRF, a part can come out a little wider and no longer
  meet its neighbours. Then `run` [stops](#rules-for-a-board). Update the layout from the schematic in circuitRF.

## Start: from a DXF drawing

```bash
rfsolve from-dxf my_filter.dxf --er 3.6 --height 0.254 --tand 0.0015 --port 11.5,3.75 --port 16.7,0.25
rfsolve check my_filter.kicad_pcb
```

Every closed outline and every line with a width becomes copper, also inside blocks. Loose lines and arcs are joined to outlines, as KiCad writes them; there, an outline inside another one is a
hole. A DXF knows no vias: circles inside the copper get a NOTE, and vias are to be added in KiCad. A board that comes from KiCad has the pads of its ports in the DXF, half of each beyond the end of the line.
**Gerber, GDSII, STEP, FreeCAD, SVG, PDF, or a board of Altium, Eagle and others:** [one step more](../docs/other-formats.md), then it goes on here or with a KiCad board.

`--port X,Y` is a point near the end of a line, in mm of the drawing: the port goes to the middle of the nearest
edge, and the first one is P1. The unit comes from the drawing; `--unit` replaces it. If the drawing has none, it must be given. `--layer` picks one layer.

## Start: from a Genesys workspace

```bash
rfsolve from-genesys my_filter.wsg --list      # what is in it; writes nothing
rfsolve from-genesys my_filter.wsg             # all of it, in my_filter_genesys/
rfsolve run my_filter_genesys/<design> --box   # solve a design in its box, beside the stored Genesys result
```

| In the folder | What it is |
| --- | --- |
| `<design>/` | the layout as a KiCad board, its box and roughness in `circuit.toml`, and its stored Momentum result as Touchstone |
| `<design>/<design>.sch` | the schematic for Qucs-S, drawn as in Genesys. Names and formulas stay, so a length can be tuned there. `rfsolve run` shows it as one more curve |
| `<design>/<design>.kicad_sch` | the schematic for KiCad, with microstrip symbols; it opens with the board as one project |
| `circuitrf/` | a circuitRF workspace with a cell for each design: schematic with names and formulas, and the board as its technology |
| `results/` | every stored S-parameter result, one Touchstone file for each case of a sweep |
| `equations.txt`, `parts.txt` | the equations; the parts with their nets, formulas and values |
| `check/` | plots: the schematics against the linear result of Genesys |
| `summary.txt` | what was found, how well it agrees, and a NOTE for everything that was not understood |

- Genesys is not needed. The workspace must be the XML kind (seen: Genesys 2020); it is only read.
- **Is it the same circuit?** Each complete schematic is calculated in Qucs-S and circuitRF and compared with the newest linear result that Genesys stored for the design.
  The summary says "agrees", "similar" or "DOES NOT AGREE", with likely reasons, and `check/<design>.png` shows the curves. An old stored result or ideal parts at some GHz can
  spoil it without any mistake; "agrees" says nothing about the board. A design without a linear result has no check.
- **A design without a layout** gets its schematics too, with the sizes and the substrate that the schematic names, and no board. The same goes for a single part that is
  missing in the layout; a NOTE says so. A part whose size cannot be worked out is left out. A design without ports, such as a sketch, is not drawn.
- `--by-type` makes a folder for each kind of file: `kicad`, `qucs`, `circuitrf`, `touchstone`, `numpy` (with `--arrays`) and `text`.
- Drawn shapes: lines, tapers, coupled pairs, tees, crosses, 90 degree bends and vias to ground. Copper drawn as a polygon by hand is refused for now. One copper layer over its ground. A layout with coplanar, differential or common mode ports is refused, as is one drawn on a slot layer.
- Library resistors, inductors and capacitors are on the board with their value. The workspace has no footprints: the pads come from the sizes that the model
  names, or are squares, and a NOTE says so. Diodes, transistors, and their pads are missing on the board.
- An `if` in the equations is followed for the values that the workspace has now. The schematics get the result as a number, so a switch setting cannot be tuned there.
- The schematics have lines, coupled pairs, tees, crosses, bends (mitred or square, as `OPTION` says), steps, open ends, tapers, vias, ideal lines (single and coupled), and ideal R, L and C. A PIN diode with the parameters Lp, Rpack, Rpin
  and Cp is drawn as those four parts. Transistors and supplies are left out, with a text at their place in Qucs-S and KiCad. The netlist that each program makes is compared with
  Genesys, and each size with the layout; the summary says what differs or is left out. Circuit models know no box, cover or coupling between parts.
- **circuitRF** can go on from there: `circuitrf sparam <file>.csch -o out.s2p` calculates it, `circuitrf new layout circuitrf/<design> --from-schematic` draws the layout.
- **KiCad** has no microstrip symbols, so `rfsolve` has a small library, [`RF_Microstrip`](kicad/RF_Microstrip.kicad_sym): line, taper, coupled pair, tee, cross, bend, step, via, port, and the ideal lines, single and coupled.
  They have pins and nets and are checked by KiCad, but KiCad does not calculate with them. They are not on the board and not in the list of parts; R, L and C are.
  A change of W or L there changes nothing on the board.
- A change in the Qucs-S schematic does not change the board. `--redraw` replaces the board with one drawn from the schematic; it stops at a name whose value is not known. For other values of a name, use [`rfsolve sweep`](#sweep-the-sizes-of-a-schematic).
- A layout can hold an old copy of its substrate. The board gets the values that the substrate has now, and a NOTE says so.
- **Units:** each value is read in the unit that its own field has, so m, mm and mil can be mixed. The summary shows them. Where a field names
  no unit, it is derived from the rest of the file. Only if that fails, which is rare, or a size is odd, a NOTE or WARNING says so and the value gets a constant, for example `scale_mm`: change it in the schematics, or read again with `--scale scale_mm=2.54e-5` ([details](../docs/genesys-format.md#units)).
- Workspaces and these folders are ignored by Git, because they hold whole designs. `--arrays` adds every number of the results as NumPy files.

How the file is built, and how sure that is: [Genesys format](../docs/genesys-format.md).

## Start: from a Sonnet project

[A worked example with pictures](../docs/sonnet-example.md), in and out.

```bash
rfsolve from-sonnet my_filter.sonx --list      # what is in it, and what would be lost; writes nothing
rfsolve from-sonnet my_filter.sonx             # my_filter_sonnet/: KiCad board, band, roughness and box
rfsolve run my_filter_sonnet --box             # solve it in its box (without --box if its top is open)
```

A file `my_filter.s2p` beside the project is taken along and shown in the plot as the stored result of Sonnet.

- The project must be the XML kind, `.sonx`, of Sonnet 19.5 or later. Open an old `.son` in Sonnet and save it as `.sonx`. Sonnet is not needed to read a `.sonx`.
- One signal layer over a solid ground, dielectrics in between, air on top. Two signal layers, stripline, ports at vias and gap ports are refused, with the reason.
- **Read the NOTE and WARNING lines.** Components, dielectric bricks and edge vias are left out; openings in the ground are closed; every metal becomes copper.
- Lines from the walls to the reference planes are left out, because Sonnet takes them out of its results too. A port without a reference plane stays at the wall.
- Variables get the value that they have in the project. One that depends on the frequency gets its value in the middle of the band.

## Translate layouts into other programs

**Only translating, without the solvers?** [The short way](../docs/translate.md): install, use, what is set up for the simulation, and how another program can call it.

```bash
rfsolve convert ../circuits/diplexer-kband --to dxf,sonnet,circuitrf      # one design: converted/diplexer-kband/dxf/diplexer.dxf, ...
rfsolve convert old_designs/ --to kicad,sonnet --out translated           # everything in a folder that can be read
rfsolve convert old.dxf --to sonnet --er 3.6 --height 0.254 --tand 0.0015 --port 11.5,3.75 --port 16.7,0.25 --band 1:10 --save old.toml
rfsolve convert old.toml                                                  # the same again, from the job file
rfsolve formats                                                           # what can be read and written, and what each can hold
```

It reads KiCad boards and circuit folders, DXF, Sonnet, circuitRF layouts, Genesys workspaces (every layout in them) and Qucs-S schematics, and writes `kicad`, `dxf`, `sonnet`, `circuitrf`, `hertzon`, `emerge` ([a Python script to experiment with](../docs/howto.md#experiment-with-emerge-in-python)) and `freecad` ([a model with named sizes](../docs/other-formats.md#from-here-into-freecad)).

On this page: [results and states](#what-you-get-and-the-states), [job file](#the-job-file), [window](#in-a-window), [schematics](#schematics), [parts with a SPICE model](#diodes-transistors-and-dc-sources), [LTspice](#ltspice), [Genesys](#a-written-genesys-workspace), [a schematic from a layout](#a-schematic-from-a-layout).

### What you get, and the states

In the output folder:

- `overview.png`: a small picture of every design, with its state. Look at this first. `--show` opens it.
- `picture.png` for each design: the source, what is in each written file, and below it the difference in red.
- `report.md` for people, `report.csv` for scripts: the state of every file, and each message once, with how often it came.

Every written file is read again and compared with its source: copper, ports, vias, parts, stackup, roughness and box, as far as its format holds them. The states:

| State | Meaning |
| --- | --- |
| ok | the same |
| ok, with losses | something is a little different (**approximated**, with the size) or left out (**lost**, such as the metal box in a DXF) |
| waiting for an answer | the file does not say something, such as the stackup or the unit of a DXF, or the band. `report.md` has the lines for the job file; the picture has a scale in mm, to read the places of ports |
| refused | the file cannot be read, or without its vias, parts or solder mask it would be another circuit. `--allow vias,parts,mask` leaves them out ([what a mask does](../docs/solver-notes.md#a-solder-mask-on-the-copper)), `--allow placeholders` draws a box for each part that is not known, and for each place of a layout that has [no circuit model](#a-schematic-from-a-layout) |
| kept, not renewed | you changed the written file. It is kept; `--force` writes it again |
| WRONG, failed | the written file is not the same as the source, or the program had an error. Please [report it](../README.md#problems-and-changes) |

### The job file

A job file (`--save`) keeps the inputs and the answers. Paths count from its own folder, and a length needs its unit:

```toml
inputs = ["genesys/*.wsg", "dxf"]            # files, folders, or patterns; ** goes into folders

[convert]
to  = ["kicad", "sonnet"]
out = "converted"

[[answer]]
files  = "dxf/filter*.dxf"                   # without this line: for all files
er     = 3.6
height = "10 mil"
tand   = 0.0015
port   = ["11.5,3.75", "16.7,0.25"]          # points near the ends of the lines, in mm of the drawing
band   = "1:10"                              # GHz
```

**The same command again** makes only what is missing or out of date. One bad file does not stop the others; each input has a time limit (`--minutes`, default 5).

A DXF has layers `COPPER`, `VIAS` and `PORTS`: `rfsolve` finds ports and vias there again, other programs see only drawings. `kicad` is a circuit folder, with band, roughness and box in `circuit.toml`.
The commands `to-sonnet` and `to-hertzon` have more settings.

### In a window

```bash
rfsolve window                     # or from the menu of the desktop: rfsolve: translate layouts
```

Add files or a folder, tick the formats, press **Translate**. **[Guide with pictures](../docs/guide.md#translate-designs).** The window only runs `rfsolve convert`. Its job is `job.toml` in the output folder, which works without the window too.

### Schematics

Schematics of Genesys, Qucs-S (`.sch`), circuitRF (`.csch`, or the cell folder) and LTspice (`.asc`), and [neutral netlists](../docs/rfnet.md) (`.rfnet`), go to `genesys`, `qucs`, `circuitrf-sch`, `kicad-sch`, `ltspice` and `netlist`, with names and formulas:

```
rfsolve convert old_designs/ --to qucs,circuitrf-sch,genesys --out translated
```

They can have microstrip parts, [ideal lines](../GLOSSARY.md#ports-and-results), R, L, C, vias and ports. An ideal line keeps what was typed, an angle at a frequency or a length with its effective permittivity; Qucs-S
has only a length in air, so it gets that, as a formula if there are names. Two coupled ones have an even and an odd impedance; circuitRF states their length as angles at 1 GHz, and takes no even impedance below the odd one. One with loss is left out by name, because the programs mean different things by it. A schematic with another part, such as a curved line, is refused; `--allow parts` writes it without the part and names it.

From Genesys, `--allow placeholders` draws a box in its place in KiCad, Qucs-S, circuitRF and LTspice, with the right pins and nets, and its model and values as text. A box has no model: such a sheet is complete as a drawing and a netlist, but every simulation stops with `placeholder_without_a_model`.
In Qucs-S a box is a file `Placeholder_….sch` beside the schematic, in circuitRF a cell `Placeholder_…`: put a model inside, and the circuit can be calculated. Equal parts share one. Qucs-S and circuitRF calculate steps and tees
[differently](../docs/solver-notes.md#circuit-models-of-steps-and-tees), so their results differ although the circuit is the same.
`--list` shows what it would do.

### Diodes, transistors and DC sources

NPN transistors, DC voltage sources and ammeters go from Genesys to KiCad, Qucs-S, circuitRF and LTspice as real parts with their SPICE parameters, ready to simulate (in KiCad each port is its resistor to ground there).

- The lead inductances of a transistor become inductors, and its substrate capacitance a diode to ground, beside the drawing and joined by net names. The other programs have no such parameters.
- What else the file says is text on the sheet: values that the program cannot hold, values that the file does not state, the part number, and the level and frequency of a source.
- **A direct voltage in a port** is drawn as a DC source of its own (`V_P1`) in series with the port, because a port here gives none. For a pulse source it is the voltage before the pulse. Without diodes or transistors it changes nothing and is left out.
- **A part that is itself a design of the workspace**, such as a transistor model from a library, is drawn as what it holds: below the schematic, joined by net names, with its name in front (`Q1_LB`). So is a network of R, L and C in series (`SRX`). Ideal transformers (`TRF`) are real parts, and one with a centre tap (`TRFCT`) is two of them. What is not known inside stays a box. If it cannot be drawn, the box says why.
- Qucs takes one capacitance of a transistor at the wrong voltage; the conversion [names the transistors concerned](../docs/solver-notes.md#traps).
- **Other devices of Genesys** (diodes, field effect and PNP transistors, current sources, crystals) are boxes. From LTspice, diodes, bipolar transistors and n-channel field effect transistors are read; with an oxide (`Tox`) the programs calculate the gate capacitance of a MOSFET [differently](../docs/solver-notes.md#field-effect-transistors-in-several-programs).
- A transistor with a value that cannot be worked out is an unknown part. Its box says why. Nothing of this goes into Genesys yet.

### LTspice

LTspice (`--to ltspice`) has no microstrip parts, so they come with the schematic: keep the `.asc`, the symbols (`rf_….asy`) and `rf_microstrip.lib` in one folder. Open the `.asc` and press Run: it plots S11 and S21 in dB.

- Each port is a source `Vport1`, `Vport2`, … with its impedance. The parameter `drive` says which one sends. For the whole matrix use the `.step` line that stands on the sheet.
- The board is one line, `.param board_er=… board_h=…`. Lines have the speed and loss of the middle of the band at all frequencies: change `board_f0` for another one. [How good the parts are](../docs/solver-notes.md#microstrip-parts-for-ltspice).
- **It is meant for circuits of R, L, C, diodes, transistors and sources.** The microstrip parts are best effort: good enough to look at a simple circuit, not to design a filter. One example filter has its band edge 0.6 GHz too low at 9 GHz. For microstrip use Qucs-S, circuitRF or a field solver.
- If LTspice is installed (under Wine on Linux), each file is compared with LTspice's own netlist, without a window and without touching your LTspice settings. The variable `LTSPICE` names a program at another place.

**From LTspice:** R, L, C, ideal lines (`tline`), diodes, transistors and sources of any `.asc`, with `.param` and `.model`. LTspice has no ports, so they are taken from what is there, and a NOTE says what was taken:

- **Port 1** is the one source with an AC value. Its impedance is its `Rser`, or a resistor in series behind it. **Port 2** is the load: a resistor to ground called `Rload`, `RL`, `Rout` or `Ro`, or on a net called `out`. A `.net` line goes before both.
- A model that is not in the file is looked up in the LTspice library of the Wine folder that `rfsolve` uses, if there is one.
- Other parts, coupled inductors (`K1 L1 L2 1`), and resistance inside an L or C above 1 mohm are named, and the file is refused without `--allow parts` or `--allow placeholders`. Only the first value of `PULSE` or `SINE` counts.

### A written Genesys workspace

It (`.wsg`) has the schematic, the substrate, the equations and a linear analysis, all in m, ohm, H, F and Hz. Genesys makes the layout from it. It cannot be asked without its window, so
only our own reader checks each file. Four trial files were opened, solved and saved in Genesys on 2026-12-29 without a change ([results](../docs/translation-results.md#phase-5-what-came-out-so-far)).

### A schematic from a layout

A board, DXF, Sonnet project or layout without a schematic gives one too, made from the [standard elements](#can-a-circuit-simulator-do-it) in its copper:

```
rfsolve convert my_board.kicad_pcb --to qucs,circuitrf-sch
```

It is a proposal, because a layout does not say what was meant: look at `schematic.png`, and compare it with a field solver ([how close it came](../docs/translation-results.md#from-a-layout-to-a-schematic)). The drawing lies as the board does.

- **It knows** lines, wide plates, slanted lines and arcs, steps, tapers, tees, crosses, square and mitred bends, vias, pairs of coupled lines, and gaps.
- **R, L and C** end where the copper of their pads ends: at the end of a line, or on the side of one. The schematic has only their value. The field solvers add the inductance of the package, so expect
  a difference with small parts at high frequency ([an example](../circuits/lc-lowpass/README.md)). One that is turned by 45 degrees is refused.
- **A gap** becomes three capacitors, `Gap1`, `Gap1a` and `Gap1b`, with the values of its [formula](../docs/literature.md). They are not real components, and a board cannot be made from such a schematic again.
- **Left out with a note:** a coupling that no model has, such as an open end beside a wide line, or two coupled lines of unlike width that are at least one board height apart.
- **What no circuit model has** is refused, with the place, unless you add `--allow placeholders`. Then everything else is drawn, and each such place is a box, `Open1`, `Open2` ..., with a named
  net for each line that goes into it, and as text what is there and where. The file is "ok, with losses", never "ok". You finish it: put a model or the S-parameters of a field solver in place of the
  box. Such places are three or more coupled lines, two of unlike width that are closer, a bend or cross between unlike widths, a via or part in a joint or plate, and copper of another shape.
  Try it: `rfsolve convert circuits/patch-inset --to qucs --allow placeholders`.
- **Several lines that end at one edge**, such as two thin lines at the corners of a wide stub, get such a box too. `--allow joints` takes the edge as one point instead, so the circuit can be simulated at once.
  It is a rough guess: [how rough](../docs/solver-notes.md#circuit-models-of-steps-and-tees). Try it: `rfsolve convert circuits/lowpass-gds --to qucs --allow joints`.
- **A slanted line**, at 45 degrees or as an arc, becomes a line as long as its middle, drawn along x or y ([how good that is](../docs/solver-notes.md#circuit-models-of-steps-and-tees)). It must have one width, with a line along x or y at both ends, and no port, part or via on it.
  Closer than one board height to other copper it stays a box; up to three board heights a note says that they couple.
- **circuitRF is asked only** if there is copper that is no standard element, such as a line that comes to its port at 45 degrees, and only if it is installed.

Where a step has one edge in line, not both lines centred, the Qucs-S schematic gets a small inductor beside it, `…_common_edge`: `MSTEP` knows only centred steps.
Its value is [Wadell's](../docs/literature.md#a-correction-to-wad91) at low frequency, and `from-qucs` leaves it out of the board. [How it decides](../docs/translation-results.md#from-a-layout-to-a-schematic).

## To Sonnet

```bash
rfsolve to-sonnet my_filter.kicad_pcb --band 0.5:6       # my_filter.sonx: walls far away, open top
rfsolve to-sonnet ../circuits/diplexer-kband --box       # in the metal box of the circuit
```

It takes what `run` takes: a KiCad board, a circuit folder or a circuitRF layout. `rfsolve` writes the project; you solve it in Sonnet. The settings:

- Cells fit the copper, 8 or more across the narrow lines (`--cells`). The command says how far copper had to move to the grid: look at it.
- Edge mesh and the ABS frequency sweep (Sonnet's adaptive one) are on. Metal is thin copper with its thickness and roughness; `--thick` makes two sheets.
- The ground and a metal lid are real copper too, never lossless.
- Ports are at the walls, with reference planes at the pads. Two ports on one side must end at the same distance from the wall, because Sonnet has one plane for each side.
  A pad very close to the wall gets no plane, and a NOTE says so: Sonnet refuses it.
- R, L and C become [components of Sonnet](../docs/parts.md#with-sonnet); `--no-parts` leaves them out. A part with a package or a file of its maker has a `.s2p` beside the project, which belongs to it.

## With Hertzon

[Hertzon](https://github.com/c8501024/Hertzon) is a free program with a window for planar and 3D models. `rfsolve` works with it in three ways:

```bash
rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d,hertzon        # as one more solver, without its window
rfsolve to-hertzon my_filter.kicad_pcb --band 0.5:6                          # my_filter.hzn: open it, change it, look at fields
rfsolve vary my_filter.hzn --design MoM --vary h=0.48:0.54:0.01 --fleet      # many cases on other computers
```

- The project has two designs of the same board: `MoM` (planar, seconds) and `FEM` (3D). The board height `h` is a variable.
- `vary` takes **any** Hertzon project, also one that you drew there, and any of its variables. Repeat `--vary` for every combination. Results are in
  `my_filter_vary_results/`: `vary.png`, `vary.csv` with the band edges of each case, and one Touchstone file per case.
- Outlines are plain numbers in the project, as in KiCad. To vary a line width, draw that line in Hertzon with a variable.

## What tolerances do

```bash
rfsolve study ../circuits/diplexer-kband                                     # its study.toml holds the limits
rfsolve study my_filter.kicad_pcb --band 4:8 --tolerance height=0.018mm --tolerance er=0.02 --tolerance etch=0.025mm
rfsolve study ../circuits/diplexer-kband --only er                           # switch the others off
rfsolve study ../circuits/diplexer-kband --list                              # only draw what changes, solve nothing
```

It solves the nominal board and each parameter at both limits, and writes a report with the curves, a picture of the changed copper and the sensitivities: how far each band edge moves, in all and per unit.

- **Parameters:** `height`, `er`, `etch`, `tand`, `copper`, for [holes](#holes-and-random-boards) `shift`, `drill`, `scatter`, and [R, L and C](../docs/parts.md#many-values-and-tolerances) of the board by their names: `C1=5%`, or `C*=5%` for all. In a `study.toml`, `on = false` switches one off. `etch` is the change of the line width: each edge moves half of it, gaps change the opposite way, and the ports stay where they are.
- **Which edges:** `--levels 3,10,20` follows the edges that many dB below the best nominal value, at the same height in dB in every case.
- **Mesh check:** the nominal board is solved once more with cells 7 % smaller. A shift that is not clearly larger than that is marked and is not a result. It changes the cells of the nominal board only.
- **The mesh of mom25d:** all cases have the triangles of the nominal board. Where the copper, a hole or a part moves, the triangles [move with it](../GLOSSARY.md#solvers), for new ones in each case [look like an effect](../docs/solver-notes.md#triangles-or-the-grid-in-mom25d). A case whose copper became too different gets its own; the report names it, and there only shifts clearly larger than that of the mesh check count.
- **`--corners`** adds all limits at the same time, in every combination. Without it the report adds the shifts up.
- Solved cases stay: the same command goes on where it stopped. [`rfsolve browse`](../docs/howto.md#follow-a-run-and-look-through-its-cases) follows a run, shows the log of the solver, and can report on a part or stop it. `--fleet` uses [other computers](../docs/howto.md#give-long-work-to-other-computers).
- **With Sonnet:** `--solver sonnet` writes one project per case into `<board>_study/sonnet/`, all with the same cells, walls and reference planes. Solve them with your own licence, so that
  `nominal.s3p` stands beside `nominal.sonx` and so on. The same command again then makes the report. Or let `rfsolve` [start your Sonnet](#a-sonnet-project-in-its-own-format): `--solve`.
  Solved projects can be copied into `sonnet/` of a new folder, with their times (`cp -p`): if they are the same projects, they are not to be solved again.
- **A Sonnet project stays a Sonnet project:** [its own section](#a-sonnet-project-in-its-own-format).

- **Each report is kept**, in a folder of its own with the time in its name: `<board>_study/report_yyyymmddhhmmss/`. It holds the report (also as PDF), its pictures, `results.csv` and the settings.

**In a window:** `rfsolve study --window`, or with a circuit folder behind it. **[Guide with pictures](../docs/guide.md#tolerances-and-yield).** The window only runs `rfsolve study`. Lab computers and limits of the design are for the command and its `study.toml`.

### Holes and random boards

```bash
rfsolve study ../circuits/shorted-stubs --tolerance shift=0.075mm --tolerance drill=0.05mm        # extremes and nominal: 7 cases and the mesh check
rfsolve study ../circuits/shorted-stubs --tolerance scatter=0.05mm --random 30                    # each hole on its own, 30 boards
```

- **`shift`**, the registration: all holes together against the copper, at +x, −x, +y and −y. Diagonals only with `--corners`. **`drill`**: all holes larger or smaller.
- **`scatter`**: every hole somewhere else. It has no extremes, so it needs random boards: 10, if `--random` does not say otherwise.
- **`--random N`** works with every parameter: N boards on which all that varies has a random value, and the report gives the spread. `--distribution normal` puts the limits at 3 sigma, `uniform` makes every value inside them as likely.
  The boards are the same each time; `--seed` gives others. Without it there are only the limits, which is faster.
- **[Yield](#yield-without-a-solver)** is estimated in every report, from the limits alone.
- The pad stays with the copper and the hole moves. The report says so when a hole breaks out of its copper; one that misses it is refused.
- Not for Fieldforge and Hertzon, which have no vias here. Sonnet draws holes in whole cells, so small moves can be lost.

### Yield without a solver

Every report estimates 10,000 random boards from the cases that are solved anyway, in seconds: how far each band edge spreads, and which share of the boards meets the limits of the design. Limits are written in the `study.toml`:

```toml
[[limits]]
path = "S21"
from = 9.72        # GHz
to = 11.0
below = -20        # dB, absolute. Or above = ...
```

- **How:** for each result and parameter a curve through lower limit, nominal and upper limit; a board is the nominal one plus the sum of these shifts. It is an estimate from a fit to one solver.
- **Check it with `--random 20`:** exactly the solved boards are estimated too. A result that misses one of them by more than a fifth of their spread is not shown. The share is then a range: every edge moved to the bad and to the good side by the largest miss.
  [How well it does](../docs/sweeps.md#yield-without-a-solver).
- **A limit is followed by the band edges at its level.** Without one clear edge on each side the report says that it cannot be estimated. A ripple that appears only on some boards is not seen.
- **`scatter` is left out**, because it has no limits to fit. The report says so.
- In the window: the page "Yield".

## Sweep the sizes of a schematic

```bash
rfsolve sweep ../circuits/shorted-stubs                                       # its sweep.toml holds the values
rfsolve sweep my_filter.sch --band 4:8 --vary W1=0.8:1.2:0.1mm --vary L1=9,9.5,10mm
rfsolve sweep my_filter.sch --band 4:8 --vary W1=0.8:1.2:0.1mm --list         # only draw the boards, solve nothing
```

Other values for the **names** in a Qucs-S schematic. Put the sizes in an equation (`W1=1 mm`, `L2=2*L1`) and write the names at the lines. Each case is drawn from the schematic again and solved.
The report shows the changed copper, the curves, and each band edge over the value, with its slope at the nominal one.

- **Every design is saved** with its report, in `designs/<design>/`, and linked in the table "Designs": the schematic with its values, the KiCad board and the result. To go on with one, open it, or solve it with other solvers: `rfsolve run designs/Ls-8.4`.
- **Values:** `start:stop:step` or a list, with a unit. A name that depends on another one follows it.
- **One name at a time** is usual, which is the fastest. `--grid` solves every combination.
- **Search a value:** `--vary L1=7:9mm --goal "S21 -3 dB falling = 5.6"` solves until that band edge is there. Several `--vary` and several `--goal` are searched together. [How](../docs/howto.md#find-the-size-for-a-wanted-band-edge).
- Repeated runs, `--only`, `--levels`, `--quality`, the mesh check, `--fleet` and the dated reports work as for [tolerances](#what-tolerances-do). Settings are in a `sweep.toml` beside the `circuit.toml`, or `--settings`.
- **Only the schematic counts.** What was changed by hand on the KiCad board is not in the cases. Moving a finished layout is [later work](../docs/sweeps.md#steps).
- **R, L and C of a board:** `rfsolve sweep my_filter.kicad_pcb --band 0.1:4 --vary C1=3.3,3.9,4.7pF`. The copper stays, so no schematic is needed. [More](../docs/parts.md#many-values-and-tolerances).
- **A FreeCAD model** with named sizes works the same way: `rfsolve sweep stub.FCStd --band 1:6 --vary ls=6,8,10mm`. FreeCAD redraws it for each case. [What the model must hold](../docs/other-formats.md#freecad).
- Schematics of other programs: translate them first with [`rfsolve convert --to qucs`](#translate-layouts-into-other-programs).

**In a window:** `rfsolve sweep --window`. It is the window for tolerances with its second mode, **Sizes and parts**. **[Guide with pictures](../docs/guide.md#other-sizes-of-a-schematic).**

### A Sonnet project in its own format

```bash
rfsolve study my_filter.sonx --tolerance height=5% --tolerance er=0.05 --tolerance etch=0.05mm
rfsolve sweep my_filter.sonx --vary W1=0.8:1.2:0.1mm                      # a variable or dimension parameter of the project
rfsolve study my_filter.sonx --tolerance er=0.05 --solve --browse         # your Sonnet solves the copies now, and the browser follows it
```

**Nothing is translated.** Each case is a copy of your project in which only the chosen values differ. Box, cells, mesh, ports and reference planes stay as you set them, and so does everything that `rfsolve` does not know. The original is not changed.

- **Beside other solvers:** `rfsolve run my_filter.sonx --solvers mom25d,sonnet`, or tick both in **Solve** or **Compare**. Sonnet solves a copy of the project, the others the board made from it. `--quality fine` halves your cells, as a check.
  Sonnet gets a new project from the board, and a note says why, if an option changes the board (`--part`, `--ports`, `--close-gaps`) or the band goes beyond that of the project. To have that always, solve the board: `rfsolve run my_filter_sonx_results/board/my_filter/kicad --solvers sonnet`.
- **Your Sonnet solves, on this computer and with your licence, and only when you ask for it:** with `--solve`, with a yes at the question in a terminal, or with the button **Solve in Sonnet** in the form and in [the browser](../docs/howto.md#follow-a-run-and-look-through-its-cases). One case after the other; the report comes by itself. Its command `em` must be in the `PATH`, or `SONNET_DIR` must name its folder.
- **Search a value:** `--vary W1=0.8:1.2mm --goal "S21 -3 dB falling = 5.6"`, also [several together](../docs/howto.md#find-the-size-for-a-wanted-band-edge). A dimension parameter goes by whole cells.
- **Without that,** nothing is started. Solve the copies where Sonnet is: `sonnet/run_all.sh` does all, or open each in Sonnet. Each result, `.s2p` or with your number of ports, belongs beside its copy. Then the first command again makes the report.
- **Tolerances:** `height`, `er`, `tand`, `copper`, `etch`, and every variable of the project, as `--tolerance W1=0.02mm`. `height`, `er` and `tand` are those of the dielectric between the ports and the next metal; the command prints which level that is. A length needs its unit.
- **Dimension parameters:** the copy gets the new value, and Sonnet moves the metal itself.
- **`etch`** moves every edge of the metal at the ports. It is refused, with the reason, if that metal has dimension parameters (give those a tolerance), or if its pieces do not allow it without new corners.
- **Cells:** Sonnet fills whole cells. If an edge moves by a part of a cell, the change can be lost or look too large. A WARNING says so: use smaller cells in the original, or a change that is a multiple of them.
- **Mesh check:** one more copy has cells half as large. It takes several times as long and more memory; `--no-mesh-check` leaves it out.
- **Two things are changed in every copy if they are needed**, and a NOTE says so: a Touchstone output is added if the project has none, and a parameter sweep of its own is switched off.
- **Not yet:** holes (`shift`, `drill`, `scatter`), and the window. For holes make a board first: [`rfsolve from-sonnet`](#start-from-a-sonnet-project).

Tried with em 19.54 on Linux on 2027-01-01, also with the button. Nobody has tried it on Windows. `run_all.sh` is for Linux. The [results stay with you](../docs/commercial-programs.md).

## In a metal box

Above about 20 GHz the housing is part of the circuit. A [stored circuit](../circuits/README.md) can have one in its `circuit.toml`:

```toml
roughness = 1.9                      # um, RMS, of the copper foil; mom25d and hertzon-fem use it

[box]
walls     = [0.9, 4.75, 22.9, 8.75]  # mm on the KiCad board: x0, y0, x1, y1
cover     = 1.5                      # mm of air above the board
reference = "my_old_result.csv"      # may be left out
```

`rfsolve run <circuit> --box` then solves it closed, with mom25d and Fieldforge; add `--solvers mom25d,hertzon-fem` for a check in 3D. mom25d lengthens the port lines to the walls; results are at the pads. Fieldforge and hertzon-fem are
skipped if a wall is closer behind a port than [half the board height](../docs/solver-notes.md#traps). Fieldforge
needs a box around every board: without `--box` it makes its own ([which box](../GLOSSARY.md#words-that-need-a-second-word)).

## Rules for a board

- **Ports** are footprints P1, P2, ... with one pad at the end of a line. Copy one from the starter board, or add the
  library `kicad/Ports.pretty` in KiCad. The reference plane is the centre of the pad. Results are in 50 ohm.
- The line at a port must run along x or y, straight for some line widths.
- Signal copper on **F.Cu** over a ground plane on the next copper layer. Tracks, pads and filled zones all count.
  Fill the zones (key B) before you save.
- Vias to ground work, but not in Fieldforge. Fieldforge also needs ports of equal width.
- Resistors, inductors and capacitors on the board: mom25d (seconds), EMerge and openEMS take them; the other solvers are skipped. `--no-parts` solves the copper alone,
  with all solvers. R and C get the inductance of their package in series (0402: 0.25 nH), L and C a loss (0.1 Ω, 0.03 Ω), the same in all three; only openEMS solves L without loss.
  `--part C1=4.7pF` takes another value than the board has; `open`, `short`, another unit (`C1=10ohm`) and an S-parameter file (`C1=c_maker.s2p`) work too; a field `S-parameters` on the part in KiCad names a file for every run. [All about parts](../docs/parts.md). mom25d solves the copper once, with a [port across each part](../GLOSSARY.md#ports-and-results), keeps it
  in the results folder (`copper.sNp`, the ports are named in its first line) and adds the parts afterwards, so that another value takes no time. A part with two pads and no value is left open, with a warning.
- **A part or port that is not connected** stops `run` and `study` before anything is solved, with the place and the width of the gap. Best correct the layout. Otherwise:
  - `--close-gaps 0.05` adds copper across such gaps up to 0.05 mm, only in the copy that is solved. The report lists each one. Nothing else moves, so the line gets longer by the gap.
  - `--allow-gaps` solves the board as drawn, open. In a `study.toml` both stand under `[study]`: `close_gaps = 0.05`, `allow_gaps = true`.
  - **What counts:** a pad of an R, L or C, or of a port, without any copper but its own; and one net in several pieces, if the board has two or more signal nets. A gap between two lines without nets never stops
    a run, because it may be a coupled line. **It gives a warning, "Is this meant to touch?",** if it is at most 0.05 mm (and a fifth of the board height) across the end of a line. `--close-gaps` does not close it.
  - It is never closed across the part itself, to another net, where two lines are equally possible, or between two corners that only meet diagonally.
  - `check`, `convert`, `to-sonnet` and `to-hertzon` only warn.

## Compare with a measurement

```bash
rfsolve run my_filter.kicad_pcb --band 0.5:6 --fleet --reference my_filter_measured.s2p
rfsolve run <folder>/stub-measured --fleet       # a circuit knows its band and its measurement; the measured ones are not in the repository
```

Only the magnitude is compared with a measurement, because its connectors shift the phase.

How the solvers did on two measured filters: [solver notes](../docs/solver-notes.md). Your own circuit can be stored the same way:
[test circuits](../circuits/README.md).

## Exit status, for scripts

| Status | Meaning |
| --- | --- |
| 0 | everything that was asked for was made. There can still be NOTE and WARNING lines: read them |
| 1 | refused, or not everything was made: a solver or a case failed, or a part of a workspace was not translated. What was made stays, and the last lines name what is missing |
| 2 | the command was typed wrong |

A solver that cannot take a board, for example one with vias or with R, L and C, is skipped with the reason. That is no failure.

## Keep results

Results are not in Git. When a run is worth keeping:

```bash
rfsolve keep                                              # every circuit of this repository
rfsolve keep my_filter_results --circuit my_filter --note "etched 25 um narrower"
```

This copies plots, tables, Touchstone files and the solved board to `rfdude_circuit_toolkit/results/<date>/<circuit>/` in the artifact folder that your computers
share: `~/Dropbox/Git_artifacts_storage`, or the folder in `RFSOLVE_ARTIFACTS`. `SOURCE.txt` names the commit at the time of keeping. Kept folders are never changed, and
the same results are not copied twice. The solvers themselves always work in local folders.

## Install

**[Step by step, with every other program: where to get it, how to connect it, how to use it](../docs/install.md).** From a copy of the repository:

```bash
./install.sh --convert  # only to translate layouts, with the window: 0.6 GB, about a minute
./install.sh            # also the solvers: about 3.4 GB in ~/.local/share
./install.sh --yes      # the same, and update an older circuitRF or Hertzon without asking
./install.sh --check    # test the parts
```

Linux, no administrator rights, safe to repeat. `--convert` needs Python 3.11 or newer with Tk, and git; it says what to install if one is missing. KiCad boards need KiCad 10, circuitRF layouts need circuitRF to
be read, and Hertzon files need Hertzon. Without them only that format is off.

**The solvers** need [some programs first](../docs/install.md#3-the-solvers).
Every result names the versions that made it. A new installation gets the versions that were tested last; newer ones that are here stay. `rfsolve versions` shows the tested, the installed and the newest;
`rfsolve trial` solves test circuits with a new release and with the one that is here, and [compares them](../docs/updates.md). `--fleet` is optional: it needs the separate command [`fleet`](https://github.com/llascari/spare-computer-fleet), which gives work to other Linux computers of yours over SSH. [How to set it up](../docs/install.md#6-use-other-computers-too).

Some solver front ends had errors that `rfsolve` corrects; they are listed in the [solver notes](../docs/solver-notes.md).

## Licences

The runners of openEMS and EMerge come from
[RFsim](https://github.com/NBalciunas/kicad-rfsim) (MIT). `install.sh` downloads every solver from its own project, under its own licence.
