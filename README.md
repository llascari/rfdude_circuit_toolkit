# rfdude_circuit_toolkit

RF circuits, their layouts, and the tools to make and check them.  Much of the value is in the translation between tools and automation.   Use at your own risk.

This is a very rapidly produced suite, meant to bridge the gap between different tools and make it easier for humans to do the meaningful work: RF and microwave circuit design.

**A main purpose is to make files for the commercial programs that many RF engineers already have:** [Sonnet, Genesys and LTspice](#files-for-sonnet-genesys-and-ltspice). Draw in an open tool, or bring an old design, and go on in the program that you trust. We can show that this works, but not what those programs then calculate: their licences limit what may be published, and [we read them cautiously](docs/commercial-programs.md). So the results in this repository come from open-source solvers, measurements and publications. That says nothing against the commercial programs.

**This is a starting point, not a finished product.** It works, and [much of it is checked](#what-you-can-rely-on), but it has rough edges and may never be polished. It is here so that people and their coding agents can take what is useful, the translators, the checked examples or the notes on what went wrong, and build better things with it. If something better grows out of it elsewhere, it has done its job.

*"A hot mess started by Lance Lascari // RFdude.com LLC"*, December 2026

Lance is not an EM or circuit expert by any means, but has been using Sonnet and other planar EM tools regularly since about 1998.


**Use it**

| Page | What it is |
| --- | --- |
| [`docs/example-reports.md`](docs/example-reports.md) | **Look first:** finished reports of real circuits, as PDF. Nothing to install. |
| [`docs/install.md`](docs/install.md) | **Install:** `rfsolve`, and where to get each program that it works with, how to connect it and how to use it. |
| [`demos/`](demos/README.md) | **See it work:** `demos/showcase.sh` runs all demos and makes one page with pictures; there is a script for each one too. |
| [`docs/guide.md`](docs/guide.md) | **User guide with pictures:** begin with `rf-start`, one window for everything. Then each job step by step, and its command. |
| [`docs/howto.md`](docs/howto.md) | **How do I …?** Questions and answers with one command each, also for KiCad, FreeCAD, KLayout and Inkscape. |
| [`rfsolve/README.md`](rfsolve/README.md) | **All options.** One command: a KiCad board, or a design from Qucs-S, circuitRF, DXF, Genesys or Sonnet, goes to six open-source electromagnetic solvers, and the results go into one plot. |
| [`docs/translate.md`](docs/translate.md) | Only translating designs between programs, without solving. |
| [`circuits/`](circuits/README.md) | Test circuits with their layout, and measured data where it exists. |
| [`docs/solver-notes.md`](docs/solver-notes.md) | What we learned about the solvers: accuracy, speed, traps. |
| [`docs/commercial-programs.md`](docs/commercial-programs.md) | Sonnet, Genesys, Momentum and LTspice: we make files for them, but show no results from them. Why, and what their licences say. |
| [`GLOSSARY.md`](GLOSSARY.md) | The words used here, and the ones that need a second word. |
| [`CHANGELOG.md`](CHANGELOG.md) | What is new, and when to solve or convert something again. |

**Connect a program, or work on this one**

| Page | What it is |
| --- | --- |
| [`docs/rfnet.md`](docs/rfnet.md) | **The neutral netlist:** hand a circuit from your program to `rfsolve`, or take one from it. |
| [`AGENTS.md`](AGENTS.md) | Rules for changes, for people and for coding agents, and where each kind of text goes. |
| [`docs/ideas.md`](docs/ideas.md) | What could come next, and what is known to be missing. |
| [`docs/plan.md`](docs/plan.md), [`docs/sweeps.md`](docs/sweeps.md) | The design of the translator, and of the tolerance analysis. |
| [`docs/releases.md`](docs/releases.md) | Versions, file formats that last, how a release is made. |
| [`docs/literature.md`](docs/literature.md), [`docs/related-repos.md`](docs/related-repos.md), [`docs/outside-material.md`](docs/outside-material.md) | Sources of the formulas; other public projects; what came from elsewhere, and its licence. |
| [`docs/snapshot-2026-12-27.md`](docs/snapshot-2026-12-27.md) | An early report: five solvers on nine circuits. |
| [`py/`](py/ai_assist/sonnet_sonx_notes.md) | DXF to Python and back (ezdxf), and notes on Sonnet's `.sonx` format. |

## What you can rely on

The newest release is [0.2.0](CHANGELOG.md). This is the state of each part:

| Part | State |
| --- | --- |
| Translating schematics and layouts | **Checked in use:** each file is read again and compared, and a wrong one is not kept or is marked. [What each format can hold](docs/translate.md) |
| Solver mom25d | **Checked** against other solvers, and against a measurement for one filter in this repository ([`lowpass-gerber`](circuits/lowpass-gerber/README.md)) and two outside it, [with known limits](docs/solver-notes.md) |
| The other solvers | They are projects of their own. Each has [cases where it is wrong](docs/solver-notes.md#traps); compare two |
| Tolerances (`study`) and sweeps | **Checked** on a few circuits, [an example](docs/sweeps.md#the-diplexer-as-an-example) |
| A schematic from a layout | **A proposal**, to be compared with a field solver. [How close it came](docs/translation-results.md#from-a-layout-to-a-schematic) |
| Microstrip parts for LTspice | **Best effort**, good for a first look, not for the design of a filter |
| Files for Genesys and Sonnet | Opened there in [a few trials](docs/translation-results.md#phase-5-what-came-out-so-far); the other files are checked by our own reader only |
| Windows and macOS | Translating by command is **tested** on GitHub's computers; the window is not, and the solvers are for Linux. [What works there](docs/install.md#5-windows) |
| File formats `.rfnet` and the settings files | Version 1, fixed since release 0.1.0: [later programs read it too](docs/releases.md#file-formats) |

## Only translating between programs

Solving is optional. `rfsolve convert` takes layouts and schematics between Genesys, KiCad, Qucs-S, circuitRF, Sonnet, DXF, Hertzon and LTspice, with ports, substrate and sweep set up for the simulation there, and checks every file that it writes:

```bash
uv tool install git+https://github.com/llascari/rfdude_circuit_toolkit   # without the solvers; other ways, also without the internet: docs/install.md
rfsolve convert old_designs/ --to kicad-sch,qucs,ltspice       # a whole folder
```

**[What goes where, and how another program can use it](docs/translate.md).**

## Files for Sonnet, Genesys and LTspice

These are excellent tools, and `rfsolve` is meant to work with them, not to replace them:

| Program | What `rfsolve` writes for it | What it reads back |
| --- | --- | --- |
| **Sonnet** | the layout as a project, `.sonx`, with ports, stackup, metal box and frequencies; for tolerances, one project for each case | projects, and your saved S-parameters |
| **Genesys** | the schematic as a workspace, `.wsg`, with substrate, equations and a linear analysis. Genesys itself makes the layout from the schematic, and with that Momentum can solve it | workspaces: layouts, schematics, equations and stored results |
| **LTspice** | the schematic, `.asc`, with microstrip parts of our own, for a first look | schematics |

```bash
rfsolve convert my_board.kicad_pcb --to sonnet --band 1:10
rfsolve convert my_schematic.sch --to genesys,ltspice
```

You solve with your own licence, and your results stay with you: `rfsolve` can plot them beside those of the open solvers on your computer. **You will find no such comparison here,** because the [licences of the vendors](docs/commercial-programs.md) limit what we may share.

## If you have Sonnet

A paid licence should be used for everything it can do. `rfsolve` brings designs into Sonnet and out of it, and never needs Sonnet itself for that. Where Sonnet is installed, it is a solver like the others:

```bash
rfsolve convert my_board.kicad_pcb --to sonnet --band 1:10     # a KiCad, DXF, Genesys, circuitRF or Qucs-S layout as a Sonnet project, .sonx
rfsolve convert my_filter.sonx --to kicad,dxf,circuitrf        # a Sonnet project for other programs
rfsolve run my_board.kicad_pcb --solvers mom25d,sonnet --band 1:10   # your Sonnet beside an open solver, in one plot
rfsolve sweep my_filter.sch --band 1:10 --vary L1=7:9:0.5mm --solver sonnet --solve   # other sizes; also tolerances, and a search with --goal
rfsolve from-sonnet my_filter.sonx                             # solve it with the open solvers; its saved .s2p comes into the same plot
```

It works on whole folders, and in the window (`rfsolve window`). It needs the `.sonx` kind of Sonnet 19.5 or later. Settings and limits:
[from Sonnet](rfsolve/README.md#start-from-a-sonnet-project), [to Sonnet](rfsolve/README.md#to-sonnet). **[A worked example with pictures](docs/sonnet-example.md).**

## Start

```bash
./rfsolve/install.sh                                      # once per computer; first see docs/install.md
demos/showcase.sh                                         # about 5 minutes: what it can do, with the solvers that are here
rfsolve run circuits/open-stub --solvers mom25d           # solve a first board: one stub, half a minute
rfsolve window                                            # translate layouts between programs, in a window
rfsolve new my_filter                                     # your own: a starter board to draw on in KiCad
```

The next steps are in the [guide](docs/guide.md).

## Problems and changes

Write an [issue](https://github.com/llascari/rfdude_circuit_toolkit/issues) with the output of `rfsolve --version`, the command, and what you expected. For a translation, the `report.md` in its output folder says the most.

**Issues can be read by others. Never attach a design that is not yours to share,** and look into `report.md` first: it names files and folders. A small made-up circuit that shows the same fault is the best help.

This is the work of one person and some coding agents, so an answer can take a while. Before you change something larger, ask in an issue; how is in [`CONTRIBUTING.md`](CONTRIBUTING.md). Security problems: [`SECURITY.md`](SECURITY.md).

## Licence

[GPL-3.0](LICENSE). It is about the program. **What `rfsolve` writes for you belongs to you:** boards, schematics, netlists, reports and pictures, also the symbols and the small model library that it puts into them. They do not come under the GPL, and you can use them in any product, open or closed.
The circuits in [`circuits/`](circuits/README.md) and the solvers have licences of their own, named beside them.
