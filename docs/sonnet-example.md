# From Sonnet and back: a worked example

For people who have Sonnet and want to use a design in other programs, or bring one in. Every command here was run on 2027-01-01, and none of them needs Sonnet. `rfsolve` [installs](../rfsolve/README.md) on Linux.

The design is the [coupled-line filter](../circuits/coupled-line-filter/README.md), a band-pass for 5.8 GHz. Its Sonnet project is in this repository. Copy it to try it:

```bash
mkdir try && cd try
cp ../circuits/coupled-line-filter/native/sonnet.sonx my_filter.sonx
```

## 1. Look into the project

```
$ rfsolve from-sonnet my_filter.sonx --list
my_filter: 5 pieces of copper, 2 ports, 0 vias, box 50.1299 x 17.5615 mm, open top
  board: 0.508 mm of er 3.66, tan d 0.0037, copper 35 um, roughness 0 um
  band: 5 to 6.6 GHz
  NOTE: the lines from the walls to the reference planes are left out: left 5.004 mm, right 5.004 mm
  NOTE: the top is open in Sonnet (free space) and has side walls 50.1299 x 17.5615 mm. The board is open on all sides
```

This writes nothing. The notes say what will be different in the other programs. Sonnet takes the lines up to the reference planes out of its results, so they are no part of the circuit.

## 2. Take it to other programs

```bash
rfsolve convert my_filter.sonx --to kicad,dxf,circuitrf
```

Each written file is read again and compared with the project. The picture shows both, and any difference in red:

![The Sonnet project and the three files made from it, with no difference between them](images/sonnet-convert.png)

- The KiCad board and the circuitRF layout have the copper, the ports and the layers of the board.
- A DXF holds only shapes. The report says what to type in the other program: `0.508 mm of er 3.66, tan d 0.0037; copper 0.035 mm`.
- A whole folder of projects goes in one command: `rfsolve convert old_projects/ --to kicad,dxf`. `rfsolve window` does the same with the mouse.

## 3. Solve it with the open solvers

```bash
rfsolve from-sonnet my_filter.sonx                              # makes the folder my_filter_sonnet/
rfsolve run my_filter_sonnet --solvers mom25d,circuitrf,hertzon
```

![S21 and S11 of the filter from three open solvers, over 5 to 6.6 GHz](images/sonnet-solved.png)

The three give nearly the same filter: the upper band edge, where \|S21\| is −3 dB, lies at 5.89 to 5.91 GHz, and −20 dB at 6.11 to 6.14 GHz. The lower left plot shows how far each is from mom25d. On a desktop computer mom25d took 18 s, Hertzon 12 s and circuitRF 131 s. `--solvers mom25d` alone gives a first look.

All three are planar solvers of the same kind. For another method add `openems`, which takes hours on this filter because of its narrow gap ([what it gave](../circuits/coupled-line-filter/README.md)).

That they agree does not make them right on every circuit: [how the solvers compare](solver-notes.md#how-they-compare).

**To compare with your own Sonnet result,** let Sonnet save it as `my_filter.s2p` beside the project before `from-sonnet`. It becomes one more curve in this plot. Compare two grids in Sonnet first: a difference smaller than the change between them means nothing. Before you publish a comparison, [look at your licence](commercial-programs.md).

**To see what tolerances do to the project itself,** nothing has to be translated: [`rfsolve study my_filter.sonx`](../rfsolve/README.md#a-sonnet-project-in-its-own-format).

## 4. Bring a design into Sonnet

This is the same filter from its KiCad board. A DXF, a Genesys layout, a circuitRF layout or a Qucs-S schematic works in the same way with `rfsolve convert … --to sonnet`.

```
$ rfsolve to-sonnet ../circuits/coupled-line-filter --cells 20 --out filter.sonx
... box 50.1299 x 17.5615 mm, open top 10.16 mm above the board, 1162 x 409 cells of 0.04314 x 0.04294 mm,
    23.6 across the narrow lines; copper moved up to 0.012 mm to the grid
```

Open `filter.sonx` in Sonnet and run it. The layers, ports, reference planes, metal loss, box and sweep are set.

**Look at how far the copper moved.** Sonnet's cells are a fixed grid, and copper goes to the nearest line. The narrow gap of this filter is 0.128 mm, so 0.012 mm matters. The usual setting (`--cells 8`) moves it by 0.035 mm: too much here. More cells mean less movement and a longer run.

## What does not go over yet

R, L and C from a Sonnet project (the way to Sonnet [works](parts.md#with-sonnet)), edge vias, openings in the ground, two layers of lines and stripline. `rfsolve` says so and does not leave them out in silence. Old `.son` files: open them in Sonnet and save as `.sonx`. All limits: [from Sonnet](../rfsolve/README.md#start-from-a-sonnet-project), [to Sonnet](../rfsolve/README.md#to-sonnet).
