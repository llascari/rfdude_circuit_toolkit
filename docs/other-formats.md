# Bringing in other formats: Gerber, GDSII, STEP, FreeCAD, SVG, PDF and other board programs

`rfsolve` [reads](../rfsolve/README.md#translate-layouts-into-other-programs) KiCad, DXF, Sonnet, circuitRF, Genesys and Qucs-S. This page is the way for everything else: another program does the first step, and `rfsolve` goes on from its DXF or KiCad board. The second half estimates what it would take to [build it in](#building-it-in).

## The way for each format

| From | First step | Then | Tried |
| --- | --- | --- | --- |
| **Gerber** | [`gerber_to_dxf.py`](../rfsolve/extra/gerber_to_dxf.py), one file or a whole set with drills | `from-dxf` | 2026-12-30 |
| **GDSII**, OASIS, CIF; GDSII also out | [`gds_and_dxf.py`](../rfsolve/extra/gds_and_dxf.py), with [KLayout](https://www.klayout.de/) | `from-dxf` | 2026-12-30, GDSII |
| **STEP**, IGES, BREP | [`step_to_dxf.py`](../rfsolve/extra/step_to_dxf.py) | `from-dxf` | 2026-12-30, STEP |
| **FreeCAD**, also with other sizes | [`rfsolve sweep`](#freecad) calls it | nothing | 2026-12-30 |
| **SVG, PDF** (drawn as shapes, not a scan) | Inkscape | `from-dxf` | 2026-12-30 |
| **Altium, Eagle, PADS, CADSTAR, P-CAD, SolidWorks PCB, Fabmaster** | `kicad-cli pcb import` of KiCad 10 | the KiCad board | no file was here to try |
| Allegro, EasyEDA, gEDA | KiCad's window, File > Import | the KiCad board | no |
| ODB++, IPC-2581 | none here: `kicad-cli` 10.0.9 writes both and refused to read them. Ask for Gerber | | refused, 2026-12-30 |
| DWG | save it as DXF in the program that made it | `from-dxf` | no |
| ADS, Microwave Office, HFSS, CST | export DXF, GDSII or Gerber (planar), or STEP (3D) there | as above | no |
| STL, OBJ, 3MF, glTF | not worth it: only triangles, no edges. Ask for STEP | | |

**Not brought along by any of them:** the ports, and nearly always εr and tan δ. From DXF, vias are missing too. You type the stackup and the ports; vias are added in KiCad.

## Once: a Python environment for the tools

They need libraries that `rfsolve` itself does not. Take the lines you need:

```bash
python3 -m venv ~/.local/share/layout-tools
~/.local/share/layout-tools/bin/pip install shapely ezdxf gerbonara==1.6.3      # Gerber
~/.local/share/layout-tools/bin/pip install shapely ezdxf gmsh==5.0.0           # STEP
~/.local/share/layout-tools/bin/pip install shapely ezdxf klayout==0.30.14      # GDSII
alias lp=~/.local/share/layout-tools/bin/python
```

Run the commands below in the folder `rfsolve/extra/`, or give the whole path of the tool.

## Gerber

```bash
lp gerber_to_dxf.py gerbers.zip board.dxf                     # a whole set, as a .zip or a folder
rfsolve from-dxf board.dxf --er 3.66 --height 0.508 --tand 0.0037 --port 10.26,-18.88 --port 32.92,-18.88
```

The tool finds the top copper, the ground below it and the drills, and says which files it took. Holes on the top copper become **vias**; holes that are not plated are left out. If it cannot tell the files apart, it lists them, and you name them: `lp gerber_to_dxf.py board-F_Cu.gtl board.dxf board.drl`.

- **How it tells:** first what a file says of itself (`%TF.FileFunction,Copper,L1,Top*%`), then the usual names: `.gtl`, `.top`, `.cmp` and `F_Cu` for the top, `.gbl`, `.bot`, `.sol` and `B_Cu` for the bottom, `.g1` or `In1_Cu` for inner layers.
- **Heed the line "LOOK":** it names places where the top copper has no ground below. `rfsolve` draws a full ground there. An opening beside a line is not named: look at the ground layer too.
- **The ground is the next copper below the top,** also on a board with four layers. The height to type is that of the first dielectric only.
- The tool prints the size and lower left corner, which helps to find the ports.
- **Round line ends:** a stroke with a round tip is longer by half its width at each end. Cut it straight at the port in KiCad. Such an end is also no [standard element](../GLOSSARY.md#board-and-materials).
- **Look at the width that `from-dxf` tells for each port.** Pads are copper too, also those of connectors. In the try with `shorted-stubs` it said "on an edge of 0.500 mm" where the line is 1.112 mm wide: the port sat on the end of a pad, 0.25 mm too far out.
  Cut the pad off in KiCad and place the port at the end of the line. The round pads of the vias are the two places there that are no standard element.

## GDSII

```bash
lp gds_and_dxf.py chip.gds                       # the cells, the layers with their area, and the texts
lp gds_and_dxf.py chip.gds 5/0 chip.dxf          # layer 5, datatype 0: all cells inside cells, arrays and paths, as one piece of metal. It prints the next command:
lp gds_and_dxf.py board.gds 1/0+2/0 board.dxf    # the same with the vias of layer 2, datatype 0
rfsolve from-dxf chip.dxf --er 3.66 --height 0.508 --tand 0.0037 --port 0,0 --port 24,0
```

**And back,** for a mask house or a chip layout program:

```bash
rfsolve convert circuits/shorted-stubs --to dxf --out out
lp gds_and_dxf.py out/shorted-stubs/dxf/shorted_stubs.dxf stubs.gds      # copper on 1/0, vias on 2/0, names of the ports on 3/0; in steps of 1 nm
```

- **Layers have only numbers.** Which one is the metal, the designer must say; the areas in the list help.
- **Texts `P1`, `P2` …** become the ports in the printed command. Other texts are only listed.
- **Vias:** name their layer too, `1/0+2/0`. Each shape becomes a round via of the same area, so a square one gets a little wider or narrower. Those that are not on the metal are left out, and a long shape gets a warning.
- `rfsolve` has one layer of lines over a ground. A chip with more metals, air bridges or thin-film resistors does not fit; take one metal at a time and know what is missing.
- **KLayout's own DXF** (File, Save As) works too, with `--unit um --layer L5D0`. Its ports are still typed in mm. Until 2026-12-30 `from-dxf` left out metal that was drawn as a path there, with only a line "NOT used: … POLYLINE" to tell.
- OASIS and CIF go the same way, not tried.

## STEP

```bash
lp step_to_dxf.py board.step                         # lists the flat faces and their height
lp step_to_dxf.py board.step 0.543 board.dxf         # the top of the copper
rfsolve from-dxf board.dxf --er 3.66 --height 0.508 --tand 0.0037 --port ...
```

- The list tells the thickness of the board and of the copper: here ground at −0.035 to 0 mm, board to 0.508 mm, copper to 0.543 mm.
- **Many STEP files of boards have no copper,** only the green plate and the parts. In KiCad, `kicad-cli pcb export step` needs `--include-tracks --include-pads --include-zones`.
- A drilled hole is really open there: via holes are missing copper. Fill them in KiCad.
- A true 3D part (a connector, a waveguide, a housing) is nothing for `rfsolve`, whose solvers get planar boards. [EMerge](https://github.com/FennisRobert/EMerge) and openEMS alone can do that.

## FreeCAD

A model with named sizes can be solved with other sizes, without opening FreeCAD's window:

![Three sizes of one FreeCAD model, and their S21](images/howto-freecad.png)

```bash
rfsolve sweep stub.FCStd --band 1:6 --vary ls=6,8,10mm --vary pad=3,5mm
rfsolve sweep stub.FCStd --window
```

FreeCAD must be installed; `rfsolve` finds `freecadcmd`, `FreeCADCmd`, the snap's `freecad.cmd`, or the newest `FreeCAD*.AppImage` in the `PATH`, `~/bin` or `~/Applications`. Name any other in `RFSOLVE_FREECAD`, with its options if it needs some, such as `flatpak run --command=...`. `rfsolve` works in a folder `rfsolve-freecad-…` in your home folder and removes it at the end.
What the model holds is used first, and the options fill in the rest:

| | In the model | Otherwise |
| --- | --- | --- |
| Copper | a part or group with the label `Copper` | `--part LABEL` |
| Ports | points with the labels `P1`, `P2` … at the ends of the lines. Give their place by a formula, so they move with the line | `--port X,Y` in mm, once for each: fixed places |
| Height of the board | a size `height`, or a body `Substrate`, `Board` or `Dielectric` | `--height`, mm |
| εr, loss tangent | sizes `er` and `tand`, plain numbers | `--er`, `--tand` |
| Thickness of the copper | that of the copper body | `--copper`, usually 0.035 mm |

**By hand,** one DXF file at a time, for another program or to look at it:

```bash
freecadcmd freecad_example.py --pass stub.FCStd                                   # a model to practise with, the one in the picture
freecadcmd freecad_to_dxf.py --pass stub.FCStd                                    # the named sizes, and each body with its height
freecadcmd freecad_to_dxf.py --pass stub.FCStd Copper stub.dxf                    # the top of what has the label "Copper"
freecadcmd freecad_to_dxf.py --pass stub.FCStd Copper stub2.dxf ls=10 w=1.5       # the same with other sizes; the model is not changed
rfsolve from-dxf stub2.dxf --er 3.66 --height 0.508 --tand 0.0037 --port 0,0 --port 20,0
```

This needs only FreeCAD, not the Python environment above. FreeCAD prints its own lines and progress in between; the result is the line "mm2 of copper".

- **Draw it so:** all signal copper in one part or group with the label `Copper`, lying across z. A flat face at the greatest height counts, so all copper needs the same height.
- **Named sizes** are a VarSet (FreeCAD 1.0 and later), aliases in a spreadsheet, and dimensions with a name in a sketch. A size with a formula follows the others and is not in the list.
- **Not every name works in a formula.** FreeCAD reads `l`, `h`, `m`, `g` or `s` as units (litre, hour, metre): `Sizes.l` gives "Failed to parse expression". Take `len` or `l1`.
- **By hand, `from-dxf` knows nothing of the model.** If a size changes the thickness of the board, change `--height` too. If it moves the end of a line, change `--port` too. The sweep does both.
- **As an AppImage** the command is `./FreeCAD_26.3-Linux-x86_64.AppImage freecadcmd`, in place of `freecadcmd` above.
- **As a snap** the command is `freecad.cmd`, and it sees only your home folder without the hidden folders. Copy the tool and the model to such a place.
- **Vias** are bodies with the labels `V1`, `V2` …, best cylinders, from the ground to the copper.
- Ground and other bodies below the top are not read. Openings in the ground are lost, as with Gerber.

### From here into FreeCAD

**With named sizes,** to try other sizes or to go on drawing:

```bash
rfsolve convert my_filter.kicad_pcb --to freecad --out out             # also from DXF, Sonnet, Genesys, circuitRF; so Gerber and GDSII too, through DXF
rfsolve sweep out/my_filter/freecad/my_filter.FCStd --band 1:6 --vary len3=16,17,18mm
```

- **The names:** `w1` … for widths (lines of equal width share one), `len1` … for lengths, `gap1` … between lines side by side, `drill1` … for vias, and `height`, `cu`, `er`, `tand`. `convert` lists them with their values.
  Which line is `len3`? In FreeCAD click on `Sizes`: the help text of each size gives its place. `rfsolve sweep … --window` lists them too.
- **A length** goes from the middle of one line that it joins to the middle of the other, or to the open end.
- **Lines stay joined, rings stay closed.** A ring needs one length less than it has lines: the last one follows, and has no name.
- **Some copper keeps its size:** mitred corners, pads, tapers, slanted lines and other shapes. They move with their line, but do not grow with its width. `convert` tells how many there are. Look at the drawing after a change of width there.
- **Lines that only lie beside each other** keep their gap. Along their length each stays where it is, so a longer one can run into its neighbour's end.
- FreeCAD opens each model again, and its copper, ports, vias and board are compared with the source. Not taken: parts (R, L, C), a box, more than one dielectric under the copper.

**Without names,** as solid bodies for a housing or a picture, through STEP:

```bash
kicad-cli pcb export step board.kicad_pcb -o board.step --include-tracks --include-pads --include-zones
```

## SVG and PDF

```bash
inkscape drawing.svg --export-type=dxf --export-filename=drawing.dxf
rfsolve from-dxf drawing.dxf --unit mm --er 3.66 --height 0.508 --tand 0.0037 --port ...
```

- The scale is what the drawing was printed with. **Check one known length:** a data sheet is seldom 1 to 1. The size came out right for a KiCad plot in mm.
- Text and frames become outlines too. Delete them first, or choose the layer.
- PDF goes the same way. A scan has no shapes: draw over it in KiCad.

## Other board programs, through KiCad 10

```bash
kicad-cli pcb import board.PcbDoc -o board.kicad_pcb --report-format text
rfsolve elements board.kicad_pcb
```

It recognizes the format by itself; `--format` helps if not. Then add the ports in KiCad ([rules for a board](../rfsolve/README.md#rules-for-a-board)) and look at its stackup: εr may be a default value.

## Always check

1. Look at the picture of `rfsolve elements`. It also says what is no standard element.
2. Compare a known width and length.
3. Compare the copper area, if the source program tells it.

## What was tried

On 2026-12-30, with KiCad 10.0.9. `shorted-stubs` and `wilkinson` from here went out of KiCad and back in, five circuits for the first two rows. The board is what it should be.

| Way | Copper, came back / board | The difference |
| --- | --- | --- |
| Gerber, gerbonara 1.6.3 | 43.891 / 43.638 mm², 53.182 / 52.807 mm² | half of each port pad, 0.125 mm² each, which KiCad plots |
| Gerber sets of KiCad 10: `shorted-stubs` (`.zip`, 2 vias), `filter-29ghz`, `lowpass-measured` | files, ground and vias right. `shorted-stubs` solved from the set, mom25d `normal`: −3 dB at 8.399 and 11.658 GHz, from the KiCad board 8.363 and 11.616 GHz, 0.4 % lower | probably the pads of the ports, which are copper in the file: the port sits on 0.5 mm instead of 1.1 mm |
| Gerber sets of others: one of Altium, one of a script (4 vias) | files and vias right; in the first, 5.4 mm² of the top copper have no ground below, and it says so | |
| A set of AWR, two boards in one folder, files called `LAYER1` | refused, with the list of the files: they must be named | |
| GDSII, written and read with gdstk 1.0.3 | within 0.004 mm² | rounding |
| GDSII through KLayout 0.30.14, `coupled-line-filter` | `rfsolve elements` finds the same 9 lines, 4 steps and 4 coupled pairs as in the board | |
| `gds_and_dxf.py`: a made-up file with a mirrored array of a cell with a path | 41.0850 mm², exact | |
| `gds_and_dxf.py`, from DXF to GDSII and back: `shorted-stubs`, `branch-line` (a ring), `lowpass-gerber` | 43.6374, 141.7474 and 368.8564 mm², the same both ways; `rfsolve elements` still finds 8 lines and 4 tees in the ring | |
| `gds_and_dxf.py` with vias, there and back: `shorted-stubs` | both vias, 0.299 of 0.300 mm wide. mom25d `fast`: −3 dB at 8.351 GHz, from the KiCad board 8.350 GHz | the round hole is a polygon in GDSII |
| the same, a made-up file | four square vias in an array right; one without metal left out; a slot of 0.8 x 0.2 mm comes with a warning | |
| `gds_and_dxf.py`: seven public files of others, of one low-pass board and of chip parts in IHP's SG13G2 process | all read, layers and sizes right; ports there are small boxes on layers from 201 up, and the list gives their middle. Only the board was taken further: `rfsolve elements` finds a model for all of its copper | |
| STEP, gmsh 5.0.0 | 43.543 / 43.638 mm², 52.807 / 52.807 mm² | the open via holes |
| SVG and PDF, Inkscape | 43.84 and 43.86 / 43.638 mm² | mostly the port pads |

| FreeCAD 1.1.4, three models made by script: boxes with a VarSet, a stub with a round pad and a hole, a padded sketch | 50.2400, 43.1069, 67.1940, 13.2183 and 22.2173 mm²: as calculated by hand, to all digits, also after changing the sizes | |
| `convert --to freecad`: all 23 circuits here, FreeCAD 26.3 | copper within 1 µm. `shorted-stubs` solved from the model, mom25d `fast`, 5 to 15 GHz: \|dS\| at most 0.003 from the KiCad board | |
| the same, each size 10 % larger, one at a time | in 21 circuits all copper stays in one piece each, also the ring of `branch-line`. In `filter-29ghz` a longer line runs into the next one. `diplexer-kband` comes apart at its mitred corners if its widths or two of its gaps change | |
| KiCad to FreeCAD by STEP, `shorted-stubs` | the heights and the outline of the board are right | areas not compared |

A made-up Gerber file with a stroke with round ends, an area, a round piece erased from it and a pad in the hole gave 108.428 mm², in mm and in inch; exact is 108.429. Gerber files of other programs, tried on 2026-12-30: one from AWR (Microwave Office), one from Altium and one from a script, all three from public projects; [the first](../circuits/lowpass-gerber/README.md) and [the last](../circuits/patch-gerber/README.md) are circuits here now. `gerber_to_dxf.py` read each top layer at once, also without attributes,
and the first and the last went on through `from-dxf` to mom25d.

**Not tried:** a FreeCAD model that somebody drew by hand, FreeCAD as a Flatpak, on Windows or a Mac, versions other than 1.1.4 (snap) and 26.3 (AppImage), the layout files of other board programs, slots.

# Building it in

Wished for on 2026-12-30, with the effort. The maintainer added that a described way may be enough: the first half of this page. Only FreeCAD is built, in and out. FreeCAD was added to the list on the same day.

**Recommendation:** use the ways above first, and build only what is used often. The candidates are GDSII and Gerber, in one command and in the window, where the ports can be clicked.

Working time of a coding agent, judged from similar work here (the lines at 45 degrees of 2026-12-30, with tests, notes and solver checks: about 40 minutes). These are estimates, not promises. "Files" is what the maintainer must find.

| Format | With | What it needs | Agent | Files | Worth it |
| --- | --- | --- | --- | --- | --- |
| **GDSII and OASIS in** | [gdstk](https://github.com/heitzmann/gdstk), BSL-1.0, 1 MB | list of layers, cells inside cells, ports from texts `P1`, `P2`, vias from a layer | 30 to 45 min | 1 | only if used often: the [script](#gdsii) does it in two steps |
| **GDSII out** | gdstk | copper, vias, port names | 10 to 15 min | | the [script](#gdsii) does it |
| **Gerber set in** | [gerbonara](https://gitlab.com/gerbolyze/gerbonara), Apache-2.0, 5 MB | folder or `.zip`, which file is which layer, drills as vias, openings in the ground named | 60 to 90 min | 2 to 3 | only if used often: the [script](#gerber) does it in two steps |
| Cleaning Gerber copper | shapely, here already | round ends, areas filled with strokes, corners a few µm apart | 45 to 90 min, least certain | the same | with it |
| **Other board programs** | KiCad 10, here already | call `kicad-cli pcb import`, pass on its report, ask for ports | 20 to 30 min | 1 for each format | yes, cheap |
| STEP and IGES | gmsh; 5.0.0 is AGPL-3.0-or-later, so only as a separate program that the user installs | choose the height, vias from round holes, stackup from the heights | 30 to 45 min | 2 | only if asked for |
| SVG and PDF | Inkscape | ask for the scale | 15 to 20 min | 1 | no: the way above does it |
| IPC-2581 | none tried; the file is XML | copper, stackup, nets; the only one here made to hold the stackup too | 90 min or more | 2 | later |
| ODB++ | [emcad](https://pypi.org/project/emcad/), MIT, not tried | the same | 60 min or more | 2 | later; Gerber usually comes with it |
| **FreeCAD in, with named sizes, as a sweep** | FreeCAD, LGPL-2.0-or-later, as a separate program | [built](#freecad) on 2026-12-30. Left: openings in the ground | done | 1, a model drawn by hand | |
| **FreeCAD out, with named sizes** | the same | [built](#from-here-into-freecad) on 2026-12-30: `convert --to freecad`. Left: mitred corners that follow the width, more than one dielectric | done | | |
| True 3D models | EMerge, openEMS | another kind of program: 3D ports, materials for each body, other solver inputs | days, not hours | | not now; to be looked at again later |

**First the common part:** all of these need the question "which layer, which stackup, where are the ports", which DXF has already in the window. The first format settles it, the next ones are cheaper. Each library would be an extra with a fixed version, so nothing changes for people who do not need it.

**Looked at and not chosen:** the KLayout module (GPL-3.0-or-later, 97 MB; it did not open a Gerber file by itself), PyGerber (MIT, a possible second reader), OdbDesign (AGPL-3.0), and the export of KiCad's Gerber viewer, which its [manual](https://docs.kicad.org/9.0/en/gerbview/gerbview.html) calls limited: pads become vias, erased areas are lost.

**True 3D, later:** the maintainer decided on 2026-12-30 to do the planar ways first and to come back to this. Look first at [FreeCAD-OpenEMS-Export](https://github.com/LubomirJagos/FreeCAD-OpenEMS-Export), which writes openEMS models from FreeCAD.
It was not tried here, nor its licence looked at.

**Private data:** a FreeCAD file can hold the name of its author, and Gerber, STEP and IPC-2581 files carry project names, dates and net names. Look before one goes into Git.

**To decide with the maintainer:** which of these to build, and which own files may serve as tests.
