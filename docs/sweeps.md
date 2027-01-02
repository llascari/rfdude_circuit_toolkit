# Plan: parameter sweeps and tolerance analysis

**Status:** `rfsolve study` does the tolerance analysis for board thickness, εr, etching, loss tangent, copper thickness and holes, at the limits or on random boards ([how to use it](../rfsolve/README.md#what-tolerances-do)).
`rfsolve vary` does parameter sweeps of a [Hertzon project](../rfsolve/README.md#with-hertzon). It has a window.
`rfsolve sweep` does [parameter sweeps](../rfsolve/README.md#sweep-the-sizes-of-a-schematic) of named sizes in a Qucs-S schematic, in the same window.

- **Parameter sweep:** change a dimension or a material on purpose, to tune a design or to see what matters.
- **Tolerance analysis:** let everything vary as the board maker's limits allow, to see whether the design still meets its numbers.

## One program with two modes

The maintainer asked on 2026-12-29 for two tools with a window. Agreed: **one engine and one new window with two modes**, Tolerance and Parameters. Both are built. Both make many cases, solve them, collect them and report.
They differ only in how cases are chosen and in what the report says. The window for translating stays as it is.

```
 what varies ──► cases ──► changed geometry ──► solve ──► collect ──► report
 (study.toml)    (list)    + a picture of each   (here, lab)           (Markdown, PDF, CSV)
```

- **The command comes first, the window on top.** The window writes a `study.toml` and starts the same command. So a study can be repeated, run on the lab computers and stand in Git.
- **A checkbox for each parameter** switches it on or off, to see one alone.
- **Before solving, the window shows** the number of cases, the estimated time (from one solved nominal case) and the changed copper over the nominal one.
- **It can be stopped and continued.** Cases that are solved stay. A new report needs no new solve.
- **Solvers:** mom25d for the whole study, a second one for the nominal and the worst cases. For Sonnet it can write one project per case, to be solved by the user with their own licence; [the results stay with the user](commercial-programs.md).

## Tolerance mode: what varies

| Order | Parameter | How a case is made | Kind |
| --- | --- | --- | --- |
| 1 | board thickness, εr (also tan δ, copper thickness, cover height) | a number in the prepared board | one value per board |
| 2 | etching | every copper edge moves in or out by the same distance; port widths follow, the ports stay where they are | one value per board |
| 2 | hole registration | all holes shift together against the copper, in x and y (later also a rotation) | one shift per board |
| 2 | random drill error | each hole shifts on its own | one shift per hole |
| 2 | via diameter | all holes larger or smaller | one value per board |

- **The fastest choice is always the default** (decided 2026-12-29), for first iterations and for centring a design: extremes and nominal for everything that is one value per board.
  For registration that is all holes together at +x, −x, +y and −y: four cases. Diagonals only with `--corners`. Random values, with a distribution and a number of trials that the user selects, are a choice for every parameter.
  Only the random drill error always needs them, so it is off unless asked for.
- **Holes need random cases.** Ten holes have 20 independent shifts, far too many for all corners.
- **A shifted hole can leave its pad.** The tool must say so, and not add copper in silence. In the prepared board a via has a position and a drill, and some solvers draw a pad of their own around it: that pad has to stay with the copper, not move with the hole.
- **Vias work in all solvers but Fieldforge.** The test circuit for holes is [`shorted-stubs`](../circuits/shorted-stubs/README.md).

## Parameter mode: what varies

An outline has no parameters, so the names must come from somewhere:

| Source | State |
| --- | --- |
| A schematic with names and formulas (Qucs-S, Genesys, circuitRF, neutral netlist) | works now: `rfsolve sweep`, from Qucs-S. Others are translated to Qucs-S first. Example: [`shorted-stubs`](../circuits/shorted-stubs/README.md) |
| R, L and C of a KiCad board | works now: `rfsolve sweep` on the board, [the copper is solved once](parts.md#many-values-and-tolerances). Tolerances of parts too |
| Variables of a Hertzon project | works now: `rfsolve vary` |
| Variables and dimension parameters of a Sonnet project | works now: `rfsolve sweep`, [on copies of the project](../rfsolve/README.md#a-sonnet-project-in-its-own-format) |
| Board values: height, εr | as in the tolerance mode, for every layout |
| A DXF or a hand-drawn board: mark edges in the window, give them a name, and move them | later. The most useful one for finished layouts, and the most work |

Then choose start, stop and step for each name, or a list. `--goal` [searches the value of one size](howto.md#find-the-size-for-a-wanted-band-edge) for a wanted band edge. Later: several sizes at once, until the limits are met.

## The report

[`circuits/diplexer-kband/study.toml`](../circuits/diplexer-kband/study.toml) is an example of the settings.

**The report**, for both modes:

- what varied, with limits, solver, versions and the number of cases; which cases failed
- one plot with all curves behind the nominal one, or the band that they cover
- pictures of the geometry: nominal and changed copper and holes on top of each other, enlarged where they differ, with the true sizes written beside
- the limits of the design: met or not, by how much, and the worst case

Only for tolerances: a bar chart of what matters most, and the share of boards that meet the limits. Only for parameters: each result (band edge, loss, match) over the value that was changed.

The raw Touchstone files stay in the results folder.

## Steps

1. Done: engine, thickness, εr, etching, first report.
2. Done for the diplexer, [see below](#the-diplexer-as-an-example).
3. Done: [the window](../rfsolve/README.md#what-tolerances-do), with the tolerance mode.
4. Done: **holes**, registration, diameter and each on its own, and random boards. The **yield without a solver** is done too: [how it works](../rfsolve/README.md#yield-without-a-solver), [how well](#yield-without-a-solver).
5. Done: **parameter mode** from named sizes in a schematic, as a command and in the window.
6. Moving edges of a finished layout, then tuning.

## The diplexer as an example

The diplexer in its box, solved with mom25d. Another program was asked too, but [its results are not shown](commercial-programs.md). Shift of the centre of the low band (−3 dB) at the lower and the upper limit:

| Parameter | mom25d, normal mesh | mom25d, fine mesh |
| --- | --- | --- |
| thickness ±0.0127 mm | −25 / +24 MHz | −18 / +18 MHz |
| εr ±0.05 | +139 / −137 MHz | +139 / −136 MHz |
| *not real etching:* line width ±0.025 mm, copper changed as in the equations of the design | +375 / −393 MHz | +383 / −385 MHz |
| line width ±0.025 mm, every edge moved the same | +223 / −211 MHz | +234 / −221 MHz |

**The equations of the design are not an etching model** (the maintainer, 2026-12-29: that part of the example was probably never finished). Use the last row for tolerances. The [equations of the design](../circuits/diplexer-kband/source/equations.txt) shorten each quarter-wave section by 0.025 mm, so each resonator by 0.050 mm.
An etched edge moves by 0.0125 mm, so a resonator loses 0.025 mm. The equations therefore make the shift of the centre about 1.7 times as large (fine mesh). They also push the outer resonators along: with narrower lines, one end of the outermost even grows by 0.025 mm. `rfsolve study` moves every edge the same, and a test holds it to that.

**Etching was repaired later on 2026-12-29.** Its grid [moved copper edges by more than etching does](solver-notes.md#traps). The last row above has the new values; before it was +197 / −202 MHz (normal) and +259 / −261 MHz (fine). Normal and fine mesh now agree within 5 % on it, so the normal mesh is enough for the shift of this band. Thickness and εr were not touched by this. The row for the equations of the design has the old grid.

**The high band needs the fine mesh** for its place: with the normal one the mesh check alone moves its −3 dB edges by 100 to 220 MHz, with the fine one by 16 to 24 MHz. Its etching shifts at the limits differ by up to 84 of 582 MHz between the two.

## Yield without a solver

Checked on 2026-12-29 with mom25d: 20 random boards solved, and exactly those estimated from the limits. The target, set before: no band edge off by more than a fifth of the spread (largest minus smallest solved value).

| Circuit | Varies | Largest miss of a band edge | Part of its spread | Target |
| --- | --- | --- | --- | --- |
| [`shorted-stubs`](../circuits/shorted-stubs/README.md), normal mesh | holes ±0.075 mm in x and y, diameter ±0.05 mm | 3 MHz | at most 4 % | met by all 4 edges |
| [`diplexer-kband`](../circuits/diplexer-kband/README.md), fine mesh, [following grid](../GLOSSARY.md#solvers) | thickness, εr, etching | 55 MHz | 1 to 19.0 % | met by all 8 edges |

- **One edge failed at first:** the falling −3 dB edge of the high band, 54 of 266 MHz (20.1 %). The reason was [mom25d's etching](solver-notes.md#traps), not the adding up. After the repair the same 20 boards give 30 of 308 MHz (10 %). Closest to the target is now the falling −20 dB edge, 55 of 289 MHz.
- **What is no edge does worse:** the best loss of both circuits hardly moves (0.01 to 0.17 dB) and is missed by 42 to 89 % of that; the −20 dB width of the stubs, which changes by 11 MHz, by 26 %. The report leaves such results out.
- **With made-up limits** on the diplexer (before the repair): 66 to 84 % of the boards meet the three limits that can be estimated. Of the 20 solved boards, 17 meet all four. The range is wide because 29 MHz of doubt matter there.
- Not checked: `uniform`, a parameter with a strongly bent curve, other solvers.

## Etching in industry

- [Epec](https://blog.epectec.com/impacts-of-manufacturing-tolerance-on-filter-performance-and-yields): typically ±0.001 inch of line width per ounce of copper, and edge-coupled filters are much more sensitive.
- [Microwaves & RF](https://www.mwrf.com/components/addressing-size-and-tolerance-challenges-mmwave-filters): a 26 GHz filter with thickness, etching and Dk at their limits, eight combinations. That is `--corners`.

Slanted (trapezoidal) edges are not modelled.

## Traps to expect

- **Mesh noise.** Every case gets a new mesh, and the result moves a little even if the circuit does not. Measure this first, with a shift of the
  whole circuit or a slightly different cell size. A sensitivity smaller than that is not a result.
- **The fast mesh is not a shortcut.** In the box it put the high band of the diplexer at −7.6 dB instead of −1.0 dB.
- **One solver for the sweep, a second for a few corners.** The sweep shows differences, so a constant error of a solver matters little. A second
  method at the nominal case and the two worst corners shows whether the shifts are real.
- **Corners are pessimistic.** All limits at once is rare on real boards; random cases show how rare.

## To decide with the maintainer

- **Which numbers matter for a filter:** decided: the band edges at levels that the user selects, −3 and −20 dB if nothing is said. Limits of the design are optional.
- The first own design to run it on.

Decided: random values follow a bell curve with the limits at 3 sigma, cut off there, or an equal chance inside the limits; the user selects. No roughness from edge plating, and no other source of parameters than named sizes in a schematic for now.
