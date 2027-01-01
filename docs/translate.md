# Only translating: designs and simulation setups, without solving

`rfsolve` is known for its solvers, but its translator works alone. It takes a design from one program to another, with what is needed to simulate it there, and checks every file that it writes. No solver is installed or started.

## Install

```bash
uv tool install git+https://github.com/llascari/rfdude_circuit_toolkit      # 0.4 GB, no administrator rights
```

[Other ways, Windows, and when another program is needed](install.md): KiCad for KiCad boards, circuitRF to read its layouts, Hertzon for its files. Schematics need none.

Only schematics, and nothing to install? [`translate.py`](#to-bring-along-translatepy).

## Use

```bash
rfsolve convert my_design.wsg --to qucs,kicad-sch,ltspice      # one file, or a whole folder
rfsolve convert old_designs/ --to kicad,sonnet --out translated
rfsolve window                                                 # the same with the mouse
rfsolve formats                                                # what can be read and written here
```

Each file is read again and compared with its source, and with the netlist of the other program if that is installed. `overview.png` shows all designs, `report.md` says what changed. [All options and states](../rfsolve/README.md#translate-layouts-into-other-programs).

| From | Layout to | Schematic to |
| --- | --- | --- |
| KiCad board, DXF, Sonnet, circuitRF layout, Genesys layout, Qucs-S | KiCad, DXF, Sonnet, circuitRF, Hertzon, FreeCAD | a proposal, [made from its copper](../rfsolve/README.md#a-schematic-from-a-layout) |
| Schematics of Genesys, Qucs-S, circuitRF and [LTspice](../rfsolve/README.md#translate-layouts-into-other-programs); [neutral netlist](#from-another-program-the-neutral-netlist) | not from here: Genesys makes one from its schematic | Genesys, Qucs-S, circuitRF, KiCad, LTspice, neutral netlist |

KiCad schematics are written, but not read.

## What is set up for the simulation

| Written file | Ready in it | Then |
| --- | --- | --- |
| Qucs-S schematic | ports, substrate, S-parameter sweep; an operating point if there are diodes or transistors | Simulate |
| circuitRF schematic | ports, substrate, S-parameter sweep | Simulate |
| LTspice schematic | ports as sources, AC sweep, a plot of S11 and S21, a `.step` line for the whole matrix | Run |
| Genesys workspace | ports, substrate, equations, linear analysis | Calculate; Genesys can make the layout too |
| KiCad schematic | parts with the values for its simulator; each port is its resistor to ground | add a source and an analysis |
| Sonnet project | layers, ports, reference planes, metal loss, box, sweep | Run em |
| Hertzon project | layers, ports, box, sweep | Solve |
| circuitRF layout | layers, ports | set the sweep |
| FreeCAD model | copper, ports, vias, board, and a name for each width and length | `rfsolve sweep`, or go on drawing |
| KiCad board | layers, ports; the band is in `circuit.toml` beside it | `rfsolve run`, or go on drawing |
| DXF | only shapes. The report says what to type | |

## From another program: the neutral netlist

For a program that has no translator of its own, in any language: it writes one JSON file, `.rfnet`, calls `rfsolve convert`, and gets the files for all programs. The other way, `--to netlist` turns a schematic of Genesys, Qucs-S, circuitRF or LTspice into such a file, which is easy to read.

```bash
rfsolve convert match.rfnet --to genesys,qucs,circuitrf-sch,kicad-sch,ltspice --out made      # 2 seconds
```

**[Everything about the file](rfnet.md)**, for developers and coding agents: a first example, all parts with the order of their pins, values and units, how to write and read one, errors and versions.

### To bring along: `translate.py`

For schematics nothing needs to be installed. [`translate.py`](../rfsolve/translate.py) works with Python 3.11 or newer alone, and takes about a second for a small circuit:

```bash
python3 rfsolve/translate.py match.rfnet --to qucs,circuitrf-sch,kicad-sch,ltspice --out made
```

- **To ship:** the file `rfsolve/translate.py` and the folders `rfsolve/core` and `rfsolve/ltspice`, side by side. Less than 1 MB.
- **It reads and writes** the same schematics as `rfsolve convert`, and the files are the same. For Genesys, in and out, Python also needs the package `numpy`.
- **It has no** pictures, reports, job files or layouts.
- **Each file is checked** against its source. If KiCad, Qucs-S, circuitRF or LTspice is there, also with the program's own netlist. A file that is not right is not left behind.
- **For the calling program:** the files are in `made/<name>/<format>/`, the messages are plain text, and the [exit status](rfnet.md#write-one-from-your-program) says if everything was made. Files that are there already stay, unless you say `--force`.

**Good to know before building on it**

- **The file format lasts:** a newer `rfsolve` still reads old `.rfnet` files. [Versions, and entries of your own](rfnet.md#versions-and-entries-of-your-own).
- It is a program to call, not a library to link. `rfsolve` is under the GPL-3.0. A program under another licence can call it as a separate program; whether it may also be shipped in the same package is a question for the licence, not answered here.
- **Windows:** `translate.py` gives the same files with the Windows version of Python as on Linux; tried under Wine only. The state of the rest: [Windows](install.md#5-windows).
