# How do I …?

Short answers, each with a command and a link to the details. Windows, step by step: [user guide](guide.md). Words: [glossary](../GLOSSARY.md). What another program does well is not built in here: then the answer is its command.

**Begin here:** [one window for everything](guide.md#start-here-one-window-for-everything), or [the usual jobs by name](#the-usual-jobs-by-name) at the command line

**Get a design in:** [KiCad](#a-kicad-board) · [Gerber](#gerber-files) · [FreeCAD](#a-freecad-model-also-with-other-sizes) · [DXF, SVG, PDF](#a-drawing-dxf-svg-or-pdf) · [STEP, GDSII](#step-or-gdsii) · [Altium, Eagle and others](#a-board-of-altium-eagle-or-another-program) · [Sonnet, Genesys, Qucs-S, circuitRF, LTspice](#a-design-of-another-rf-program)

**Solve and understand:** [first look](#solve-a-board-for-the-first-time) · [which solver](#choose-a-solver) · [is it right?](#know-whether-a-result-is-right) · [solver or circuit model](#know-whether-a-circuit-simulator-is-enough) · [parts R, L, C](#solve-a-board-with-r-l-and-c) · [other values of parts](#try-other-values-of-the-parts) · [S-parameter file of a part](#use-the-s-parameter-file-of-a-part) · [many values, tolerances of parts](#try-many-values-of-a-part-or-find-what-its-tolerance-does) · [the copper as a block](#put-the-solved-copper-into-a-schematic) · [tolerances, yield](#see-what-tolerances-do) · [other sizes](#try-other-sizes) · [find a size for a band edge](#find-the-size-for-a-wanted-band-edge) · [follow a run, look through its cases](#follow-a-run-and-look-through-its-cases) · [long work on other computers](#give-long-work-to-other-computers) · [the whole job as a Python script](#the-whole-job-as-a-python-script) · [without translation](#know-which-designs-can-be-varied-in-their-own-format) · [compare with a measurement](#compare-with-a-measurement)

**Get something out:** [other RF programs](#take-a-design-to-another-rf-program) · [a Python script for EMerge](#experiment-with-emerge-in-python) · [Gerber, STEP, PDF, a picture](#make-gerber-step-pdf-or-a-picture-of-a-board) · [GDSII](other-formats.md#gdsii) · [a schematic from a layout](#make-a-schematic-from-a-layout)

**Trouble:** [short questions and answers](#short-questions-and-answers)

## The usual jobs by name

```bash
rf-solve my_filter.kicad_pcb 0.5:6        # or only rf-solve: it asks for the rest
rf-solve my_filter.kicad_pcb --window     # the same, filled in and started in a window
rf-start                                  # one window for all of them: choose a design, see it, click the job
rfsolve do                                # the list in the terminal, to choose from
```

| Command | Job | Starts |
| --- | --- | --- |
| `rf-look` | what is on a layout, and which copper is a [standard element](../GLOSSARY.md#board-and-materials). Solves nothing | `check` for a board or circuit folder, and `elements` |
| `rf-solve` | solve once, with the quick solver mom25d | `run` |
| `rf-compare` | solve with several solvers: `quick` (mom25d, circuitRF, Hertzon, as far as they are here), `all`, or names | `run` |
| `rf-translate` | into the files of other programs | `convert` |
| `rf-schematic` | a schematic from a layout | `convert` |
| `rf-tolerances` | what the limits of the board maker do | `study` |
| `rf-sizes` | try other values for named sizes | `sweep` |
| `rf-target` | [find the size that puts a band edge where you want it](#find-the-size-for-a-wanted-band-edge) | `sweep` |
| `rf-script` | [the whole job as a Python script](#the-whole-job-as-a-python-script). It is only written, not started | `script` |
| `rf-browse` | [follow a run, and look through its cases](#follow-a-run-and-look-through-its-cases) | `browse` |
| `rf-new` | a starter board | `new` |
| `rf-window` | translate with the mouse | `window` |
| `rf-start` | one window for all of these | the windows of the jobs |

- **It shows the full `rfsolve` command first**, to copy, change or learn.
- **The design comes first, then the rest, then any option of that `rfsolve` command:** `rf-solve my_filter.kicad_pcb 0.5:6 --fleet`. `rf-solve --help` names the words.
- **Any design can be named**, not only a board: [what happens to it](#solve-a-design-of-another-program-directly).
- **You always see the copper first.** The form draws it beside the fields as soon as a design is chosen, with the stackup and the impedance at the ports: exactly what the solvers will get. At the command line the picture is named before solving starts. `--show` opens it, and the report at the end.
- **In a script**, where nobody can answer, it stops and says what is missing.
- **`rf-compare` solves.** `rfsolve compare` is another thing: it writes the report again from results that exist.
- **`--window`** opens [the windows for translating, tolerances and sizes](guide.md) where there is one, and a small form for the other jobs. Under **More options** the form has a field for every option of its command. Formats are boxes to tick. Every window shows [the command that it runs](guide.md#every-window-shows-its-command), to copy. `--form` opens it for translating, tolerances and sizes too; in `rf-start` that is "All options …".

## Get a design in

### A KiCad board

```bash
rfsolve new my_filter --er 3.66 --height 0.508 --tand 0.0037      # or start with your own board
rfsolve check my_filter.kicad_pcb                                 # what the solvers will get, with a picture
```

Signal on F.Cu, ground on the next copper layer, one port footprint at each end. [Rules for a board](../rfsolve/README.md#rules-for-a-board).

### Gerber files

A whole set, with its drills as vias:

```bash
lp rfsolve/extra/gerber_to_dxf.py gerbers.zip filter.dxf          # finds top copper, ground and drills, and tells where the ground is open
```

One file, here from a circuit in this repository:

```bash
lp rfsolve/extra/gerber_to_dxf.py circuits/lowpass-gerber/source/P_NETWORK_7_LAYER1.gbr filter.dxf    # says the size, the area and the lower left corner
rfsolve from-dxf filter.dxf --er 4.45 --height 1.55 --tand 0.0188 --port 0.2,1.25 --port 67.519,1.25
rfsolve run filter.kicad_pcb --band 0.5:6.5 --solvers mom25d
```

This file is from another program, AWR, and the result can be compared with the [measured filter](../circuits/lowpass-gerber/README.md). You type what a Gerber file does not know: the material, and a point near each port. `lp` and the tool: [Gerber](other-formats.md#gerber).

### A FreeCAD model, also with other sizes

![Three sizes of one FreeCAD model, and their S21](images/howto-freecad.png)

```bash
freecadcmd rfsolve/extra/freecad_example.py --pass stub.FCStd     # a model to practise with
rfsolve sweep stub.FCStd --band 1:6 --vary ls=6,8,10mm            # solve it with other sizes, and make a report
rfsolve sweep stub.FCStd --window                                 # the same in a window
```

**Make such a model from a board:** `rfsolve convert my_filter.kicad_pcb --to freecad` gives every line a width and a length with a name ([which is which](other-formats.md#from-here-into-freecad)).

FreeCAD changes the sizes without its window. Each design is saved as a FreeCAD model and as a KiCad board, which any solver here takes. [The window, step by step](guide.md#other-sizes-of-a-freecad-model). How to draw such a model, and which names to avoid: [FreeCAD](other-formats.md#freecad).

### A drawing: DXF, SVG or PDF

```bash
rfsolve from-dxf drawing.dxf --er 3.66 --height 0.508 --tand 0.0037 --port 5,0 --port 25,0
inkscape drawing.svg --export-type=dxf --export-filename=drawing.dxf      # SVG and PDF first
```

Check one known length: a drawing is often not 1 to 1. In the window you [click the ports](guide.md#3-answer-what-a-dxf-does-not-say). Details: [DXF](../rfsolve/README.md#start-from-a-dxf-drawing), [SVG and PDF](other-formats.md#svg-and-pdf).

### STEP or GDSII

![The metal of a GDSII file with its two ports, and S21](images/howto-gds.png)

A GDSII file of somebody else, from the list of its layers to the result:

```bash
G=circuits/lowpass-gds/source/pcb_lowpass.gds
lp rfsolve/extra/gds_and_dxf.py $G                         # 1. its layers: 10/0 is the metal, and the small shapes on 201 and 202 are ports, with their middle
lp rfsolve/extra/gds_and_dxf.py $G 10/0 filter.dxf         # 2. one metal; it prints the next command
rfsolve from-dxf filter.dxf --er 3.38 --height 0.51 --tand 0.0022 --copper 0.017 --port 7.5,19.75 --port 57,19.75
rfsolve run filter.kicad_pcb --band 0.1:6 --solvers mom25d
```

- **You must know:** which layer is the metal, and the material. Here they came from [a small layer file](../circuits/lowpass-gds/README.md) beside the GDSII file.
- **Vias** come along if you name their layer too: `1/0+2/0`. **Texts** `P1`, `P2` in the file become ports without typing.

`lp`, limits, and the way back to GDSII: [GDSII](other-formats.md#gdsii). A similar tool reads [STEP](other-formats.md#step).

### A board of Altium, Eagle or another program

```bash
kicad-cli pcb import board.PcbDoc -o board.kicad_pcb --report-format text
```

KiCad 10 does it. Then add the ports in KiCad and look at the stackup. [What it reads](other-formats.md#other-board-programs-through-kicad-10). If it fails, ask for Gerber files.

### A design of another RF program

```bash
rfsolve convert my_design.sonx --to kicad                         # Sonnet; also .wsg, .clay, Qucs-S .sch, LTspice .asc
rfsolve formats                                                   # everything that is read and written here
```

[What goes where](translate.md#use), and more for [Sonnet](sonnet-example.md), [Genesys](../rfsolve/README.md#start-from-a-genesys-workspace), [Qucs-S](../rfsolve/README.md#start-from-a-qucs-s-schematic) and [circuitRF](../rfsolve/README.md#start-from-a-circuitrf-schematic-and-layout).

## Solve and understand

### Solve a board for the first time

```bash
rfsolve run circuits/open-stub --solvers mom25d                   # half a minute
```

![The plot that rfsolve run makes: the solver and the circuit model](images/howto-compare.png)

Open `report.pdf` in the results folder first ([what is in it](../rfsolve/README.md#start-your-own-board-in-four-steps)). Look at the copper before you believe a curve. [Finished ones to look at](example-reports.md). More numbers are in [`summary.txt`](../GLOSSARY.md#comparing-results).

### Solve a design of another program directly

```bash
rf-solve my_filter.sonx                                           # its own band is used
rf-tolerances my_filter.sonx er=0.05 --solve --browse             # stays a Sonnet project; your Sonnet solves it
rf-tolerances my_filter.sonx er=0.05 --solver mom25d              # now it needs a board, and gets one
```

`run`, `check` and `study` take these files too. **A design is converted only if the chosen solver cannot use it as it is**, and your file is never changed:

| Design | What becomes of it |
| --- | --- |
| Sonnet project, tolerances or sizes | nothing is converted: Sonnet solves changed copies of it |
| Sonnet project, another solver | a board with the same copper, ports, stackup, roughness and band. A metal box comes along, and is used with `--box`. A result of Sonnet beside it is in the plot |
| Sonnet project, Sonnet beside other solvers: `rf-compare my_filter.sonx --solvers mom25d,sonnet`, or tick both in **Compare** | Sonnet solves a copy of the project, with its own cells and box; the others get the board |
| circuitRF layout | a board with its ports, stackup, vias and roughness |
| DXF | a board with the same copper. Its stackup, and often its ports, are typed by you |
| Genesys with a layout | a board |
| A schematic of Genesys, circuitRF or LTspice, or a neutral netlist | it holds no layout. Qucs-RFlayout draws one from its sizes, and a line says so |

The board is read again and compared with your design. The lines `same`, `note` and `NOT EXACT` say what came of it, and what would be another circuit is refused. It is in `my_filter_sonx_results/board/`. If you change that board by hand, it is not replaced.

### Choose a solver

**For planar circuits** (lines, stubs, filters, patches on one layer) start with a planar solver, which meshes only the copper:

| When | Take |
| --- | --- |
| While you draw | mom25d: often under a minute |
| Before you order a board | a second planar one: Hertzon or circuitRF; Fieldforge for a circuit in a metal box |
| You have a licence | [Sonnet](../README.md#if-you-have-sonnet), a commercial planar solver, for a circuit in a metal box or with a box far away: `--solvers sonnet`, also beside others. `rfsolve` writes its project, starts your Sonnet and reads the result. We show no results of it: [why](commercial-programs.md) |
| A second opinion by another method, or something that is not planar | a 3D solver: openEMS, EMerge, or Hertzon's 3D solver, which refines its mesh where the field needs it |

**3D is seldom the first choice for a planar circuit.** It meshes the board and the air too, so it needs minutes to hours and many gigabytes, and is often still less exact: the edges of a filter with stubs or narrow gaps can come out a few percent off in frequency. Do not call a planar result wrong because of that alone.

[How they compare](solver-notes.md#how-they-compare), [what each cannot do](solver-notes.md#traps), [how to install one](install.md#3-the-solvers).

### Know whether a result is right

1. The copper in the picture is what you drew.
2. The column `power` in `summary.txt` is not above 1.02.
3. `--quality fine` changes little.
4. A solver of another kind agrees, or a measurement does. Solvers of the same kind can be wrong together: none of those tried here calculates [copper as thick as it is](solver-notes.md#traps).

### Know whether a circuit simulator is enough

```bash
rfsolve elements my_filter.kicad_pcb
```

![A coupled-line filter with each element in its colour](images/elements_filter_29ghz.png)

Lines, steps, tees and coupled lines have circuit models. What has none gets a number in the picture and is work for a field solver. [More](../rfsolve/README.md#can-a-circuit-simulator-do-it)

### Solve a board with R, L and C

Draw the parts in KiCad with their values. mom25d, EMerge, openEMS and [Sonnet](parts.md#with-sonnet) take them, the others are skipped; `--no-parts` solves the copper alone. [Rules](../rfsolve/README.md#rules-for-a-board), [example](../circuits/lc-lowpass/README.md).

### Try other values of the parts

```bash
rf-solve my_filter.kicad_pcb                                    # solves the copper, and keeps it
rf-solve my_filter.kicad_pcb --part C1=4.7pF                    # at once
rf-solve my_filter.kicad_pcb --part C1=open --part L2=short
```

The board file is not changed. The report has a table of the parts, with the values on the board beside yours. The copper is solved again when it changes, or the band, the points or the quality. Each run replaces the result of the one before: `--out <folder>` keeps both.

**To tune by hand:** `rf-browse my_filter.kicad_pcb` after the run. Type a value, a file, `open` or `short`, or step through the E24 values with the arrow keys, and the curves follow. [Picture](guide.md#try-values-of-the-parts). [All about parts](parts.md).

### Use the S-parameter file of a part

```bash
rf-solve my_filter.kicad_pcb --part C1=c_maker.s2p              # for this run
```

For every run of the board: give C1 a field `S-parameters` in KiCad with the name of the file. The file takes the place of the value; the copper still comes from the field solver. For parts with two pads, with mom25d. Take the file of the part in series, for your whole band.
[Step by step, and what is left out](parts.md#a-makers-file-in-four-steps).

### Try many values of a part, or find what its tolerance does

```bash
rf-sizes my_filter.kicad_pcb 0.1:4 C1=3.3,3.9,4.7pF             # or C1=a.s2p,b.s2p
rf-tolerances my_filter.kicad_pcb 0.1:4 'C*=5%' 'L*=2%'
```

mom25d solves the copper once for all cases. [More](parts.md#many-values-and-tolerances).

### Put the solved copper into a schematic

```bash
rf-solve my_filter.kicad_pcb --sheet                            # my_filter_results/block/, for Qucs-S and circuitRF
```

One block with N ports for the copper, and every part connected to it: to debug, to tune by hand, or to add a diode with its bias in circuitRF. The usual schematic with circuit models lies beside it. Later runs renew only the copper. [More](parts.md#the-copper-as-a-block-in-a-schematic).

### See what tolerances do

```bash
rfsolve study --window
```

![Curves of a filter at the limits of the board maker](images/window-study-2-curves.png)

[In the window](guide.md#tolerances-and-yield), [as a command](../rfsolve/README.md#what-tolerances-do).

### Try other sizes

| Your design is | Way |
| --- | --- |
| a Qucs-S schematic with named sizes | [`rfsolve sweep`](guide.md#other-sizes-of-a-schematic) |
| a Hertzon project with variables | [`rfsolve vary`](../rfsolve/README.md#with-hertzon) |
| a FreeCAD model with named sizes | [`rfsolve sweep`](#a-freecad-model-also-with-other-sizes) |
| a Sonnet project with variables | [`rfsolve sweep`](../rfsolve/README.md#a-sonnet-project-in-its-own-format), on the project itself |
| a KiCad board | change it by hand; height and εr go with [`rfsolve study`](../rfsolve/README.md#what-tolerances-do) |

### Find the size for a wanted band edge

```bash
rf-target my_filter.sch 7:13 Ls=7:9mm "S21 -20 dB centre = 11.9"       # one named size, and the range it may have
rf-target my_filter.kicad_pcb 0.1:4 C1=3:12pF "S21 -3 dB falling = 1.1"     # one R, L or C of a board
rf-target my_filter.sch 7:13 Ls=7:9mm Ws=0.7:1.6mm "S21 -3 dB centre = 10.5" "S21 -3 dB width = 3.3"     # several together
```

- **It solves** the design as it is and both ends of the range, and then a few values between them, until the edge is within 0.1 % of the goal (a width within 1 %). With parts the copper is solved once, so each further value takes no time.
- **The goal:** the S-parameter, how many dB below its best value (S11: below 0 dB), then `rising`, `falling`, `centre` or `width`, and the frequency in GHz. Without the word it takes the edge that is nearest to the goal now.
- **The report** is that of a sweep, with the answer on top, every value that was tried, and a saved design for each. It also says how far smaller cells move the edge.
- **Not possible?** If the goal lies outside what the range can do, it says between which frequencies the edge moves, and ends with an error.
- **Check the answer** with `--quality fine` or [another solver](#know-whether-a-result-is-right): the search finds the right size for the solver, not for the board maker.
- **Several sizes and goals:** give each size its range, with the size as drawn inside it, and each goal its own quotes. In the window and in `sweep.toml`, put `;` between the goals. Take at least as many sizes as goals.
  Each size alone is solved at both ends of its range. From that it predicts the combination that meets all goals, solves it, and corrects the prediction with the result, at most 12 times.
  If the goals cannot be met together, the report shows the nearest combination, how far each goal is off in MHz, and what it can tell about the reason: a size at the end of its range, an edge that leaves the solved band, fewer sizes than goals, or sizes that move the goals in the same way. It then ends with an error.
- A FreeCAD model and a Sonnet project are taken the same way.
- **With Sonnet:** `rf-target my_filter.sonx stub=12:18mm "S21 -10 centre = 2.7" --solve` searches a variable or dimension parameter of your project; a schematic or FreeCAD model takes `--solver sonnet --solve`. You are asked once, and then your Sonnet solves every step. Without Sonnet on the computer, it writes the next project, and the same command goes on when its result is there.
  Sonnet fills whole cells, so dimension parameters go by whole cells. If the goal lies between two steps, make the cells smaller.

### Follow a run, and look through its cases

```bash
rf-browse my_filter.sch                # the design, or its results folder *_study, *_sweep or *_results
rf-sizes my_filter.sch --browse        # starts the sweep and opens the browser with it
```

![A sweep that is running: two cases are chosen, with their copper and curves beside the nominal one](images/window-browse.png)

- **State:** running, stopped, failed or finished, how many cases are solved, which one is being solved and since when, and about how long it still takes. Each case has its own state. A new result appears by itself.
- **Look at cases:** click one, or several with Ctrl, to see the copper and curves beside the nominal ones. **Choose all** draws every case. Tick which curves you want: S11, S21 and so on, one or several. Each case has its colour, each S-parameter its kind of line. More than three cases go from light to dark blue in the order of the table, and the curve under the mouse is drawn thicker and named. Click a column to sort. A filter leaves the cases whose value lies in a range. A result with more power out than in is marked as not physical.
- **Try other values of the parts:** beside the curves, for a board with R, L and C that mom25d solved. [Guide](guide.md#try-values-of-the-parts).
- **Solver log:** what the solver says, while it says it. It follows the case that is being solved; click another case to read that one.
- **Report now** makes a report on the cases that are solved so far, marked as made on a part. The run goes on. The full report is made at the end by itself, and the browser changes to it.
- **Stop the run …** asks first. "Stop after this case" loses nothing. "Stop now" needs a tick and a second click, and gives up only the case that is being solved. Enter, Escape and closing the question all keep the run. Closing the browser does not stop anything. The same command later goes on where it stopped.
- **Solve in Sonnet** is there when cases wait for Sonnet and it is on this computer. It uses [your own licence](../rfsolve/README.md#a-sonnet-project-in-its-own-format). Progress, log and stop are as for the other solvers.
- **Use this one** saves a case of a sweep as a new design in a new folder. Nothing is written over. A case of a tolerance study cannot be used so: it is a board as it may come from the maker, not a design.

Without a window: `rfsolve browse my_filter.sch --list` prints the table, `--report` makes the report on what is there. A run on other computers (`--fleet`) cannot be stopped here; its cases appear when they come back. Ctrl+C in a terminal stops a run at once, without a question.

### The whole job as a Python script

```bash
rf-script my_filter.kicad_pcb 0.1:4 look,solve,translate,tolerances --to qucs,circuitrf-sch --tolerance height=5% --tolerance 'C*=5%'
python my_filter_job.py --show          # only show its commands
python my_filter_job.py                 # all steps, one after another
```

To learn the commands, and to repeat a job with changes. Steps: `look`, `solve`, `compare`, `translate`, `tolerances`, `sizes` (with `--vary`). With the mouse: **Script** in `rf-start`, where you tick the steps, or **Python script …** beside the command in the windows, for the job of that window. [Guide](guide.md#the-job-as-a-python-script).

- The names that you may want to change are at the top: design, band, solvers, formats, tolerances, values.
- Each step is one `rfsolve` command, and a line that reads its results: band edges from the Touchstone file, the table of all cases from `results.csv`. At the end is an example of a loop of your own.
- It needs Python 3.9 or later and the command `rfsolve`, nothing else. Files are named from the folder of the script, so the folder can move.
- All results go to `my_filter_job_results/`. Solved cases of tolerances and sizes stay for the next time. An error ends the script; a format or solver that cannot take the design does not.
- A script that is there is not written over, because it may hold your changes: `--force` does it, `--out` gives another name.

For a model of the board itself in Python: [a script for EMerge](#experiment-with-emerge-in-python).

### Give long work to other computers

Optional, and only after the [setup](install.md#6-use-other-computers-too). This is what we use our own spare computers for:

| Job | Command | What runs side by side |
| --- | --- | --- |
| Compare solvers on one board | `rfsolve run my_filter.kicad_pcb --band 0.5:6 --fleet` | the solvers |
| [Tolerances and yield](../rfsolve/README.md#what-tolerances-do) | `rfsolve study my_filter.kicad_pcb --band 0.5:6 --tolerance height=0.05mm --tolerance er=0.1 --fleet` | the cases |
| [Other sizes](#try-other-sizes) of a schematic or FreeCAD model | `rfsolve sweep circuits/shorted-stubs --vary Ls=8.0,8.3mm --fleet` | the sizes |
| Variables of a [Hertzon project](../rfsolve/README.md#with-hertzon) | `rfsolve vary my_filter.hzn --design MoM --vary h=1.5,1.7 --fleet` | the values |
| Solve the [example circuits](../circuits/README.md#origin-files-one-for-each-open-format) against outside values | `rfsolve examples --solve --fleet` | the circuits |
| Many boards, each with several meshes | `fleet sweep`, below | every combination |
| The tests of this project | `fleet sweep`, below | the test files |
| Every night: [new solver releases](updates.md#try-new-releases), a [private copy](updates.md#a-private-copy-for-the-day-when-something-is-gone) of what the installer fetches | `fleet nightly`, below | nothing, it is for the time when nobody waits |

The last three start the command `fleet` itself, in a copy of this repository. **It sends the last commit, not your open changes:** commit your boards first.

**Many boards and meshes.** Is a result still the same with a finer mesh?

```bash
fleet sweep my-meshes --needs rfsolve --threads 4 --memory 8G \
  --vary board=open-stub,line-50ohm --vary quality=normal,fine \
  -- 'rfsolve/rfsolve run circuits/{board} --solvers mom25d --quality {quality} --out "$FLEET_OUT"'
```

Each case has its own folder below `~/.local/state/fleet/sweeps/my-meshes/`, and `index.csv` there lists them. The same command again does only what is missing. For a script of your own, for example an experiment with the settings of a solver, put its command after the `--`.

**The tests**, one file for each job:

```bash
fleet sweep tests-$(git rev-parse --short HEAD) --needs rfsolve --threads 4 --memory 8G --minutes 30 \
  --vary file=$(cd rfsolve/tests && ls test_*.py | paste -sd,) \
  -- '$HOME/.local/share/rfsolve/main/bin/python -m unittest discover -s rfsolve/tests -p {file}'
```

**Every night:** the jobs are in `~/.config/fleet/nightly.toml`, and [a timer](https://github.com/llascari/spare-computer-fleet/blob/main/docs/reference.md#every-night) starts them. `fleet status` shows in the morning what passed.

```toml
[jobs.solver-releases]                     # solves test circuits with each new release; fails until somebody has looked
folder = "~/git/rfdude_circuit_toolkit"    # your copy of this repository
on = "lab-a"
command = "rfsolve/rfsolve trial"
minutes = 480

[jobs.mirror]
folder = "~/git/rfdude_circuit_toolkit"
on = "lab-b"
command = "rfsolve/extra/mirror.sh ~/mirror"
minutes = 240
```

**Not worth sending:** one quick solution, because mom25d needs only seconds for a small board; and programs with a licence for one computer, such as Sonnet. One solver on one board gets no faster, it only leaves your own computer free.

### Know which designs can be varied in their own format

"Own format" means that the file itself gets other values, and nothing is translated.

| Design | Tolerances: `rfsolve study` | Named sizes |
| --- | --- | --- |
| KiCad board, circuit folder | on the prepared board, for every solver | by hand |
| Sonnet project `.sonx` | **own format**: copies of the project, solved by your Sonnet | **own format**: `rfsolve sweep` |
| Hertzon project `.hzn` | its variables with `rfsolve vary`, one value at a time; no tolerance report | **own format**: `rfsolve vary` |
| Qucs-S schematic, FreeCAD model | on the board that is drawn from it | **own format**: `rfsolve sweep` changes the names; a board is drawn for each case |
| circuitRF layout | on a board drawn from it, by itself | no |
| Genesys, DXF, GDSII | make a board first: `rfsolve convert … --to kicad` | schematics through Qucs-S |

### Compare with a measurement

```bash
rfsolve compare my_filter.kicad_pcb --reference measured.s2p      # after rfsolve run
```

[Which planes, and what a fair comparison is](../rfsolve/README.md#compare-with-a-measurement).

## Get something out

### Take a design to another RF program

```bash
rfsolve convert my_filter.kicad_pcb --to sonnet,circuitrf,dxf --band 1:10
```

![The window for translating, with its results](images/window-translate-2-done.png)

Each file is read again and compared. [Formats](translate.md#use), [the window](guide.md#translate-designs).

### Experiment with EMerge in Python

```bash
rfsolve convert my_filter.kicad_pcb --band 0.5:6 --to emerge      # a circuit folder has its band already
pip install emerge                                                # in an environment of its own; Python 3.10 to 3.13
python converted/my_filter/emerge/my_filter_emerge.py --show      # look at the model
python converted/my_filter/emerge/my_filter_emerge.py             # solve it: a table, and a Touchstone file
```

One Python file with comments that draws, meshes and solves your board with [EMerge](https://github.com/FennisRobert/EMerge), a free 3D field solver. It does not need `rfsolve`. The board stands at the top as plain numbers: layers, corners of the copper, ports, vias, mesh, metal. Change them, or add what `rfsolve` does not do.
It needs EMerge 3. Boards with R, L or C are refused, roughness and a metal box are left out. The board ends a little further out or in than in `rfsolve run --solvers emerge`, so small differences between the two are normal: at most \|dS\| 0.008 on [`shorted-stubs`](../circuits/shorted-stubs/README.md) and 0.002 on [`patch-gerber`](../circuits/patch-gerber/README.md) (EMerge 3.1.0, 2026-12-31).

### Make Gerber, STEP, PDF or a picture of a board

KiCad does these without its window:

```bash
kicad-cli pcb drc board.kicad_pcb -o drc.txt                                 # check it first
kicad-cli pcb export gerbers board.kicad_pcb -o gerber/
kicad-cli pcb export drill board.kicad_pcb -o gerber/
kicad-cli pcb export step board.kicad_pcb -o board.step --include-tracks --include-pads --include-zones
kicad-cli pcb export pdf board.kicad_pcb -o board.pdf --layers F.Cu,Edge.Cuts --mode-single
kicad-cli pcb render board.kicad_pcb -o board.png --rotate "-35,0,20"
```

![A board drawn by kicad-cli pcb render](images/howto-board.png)

The STEP file is also a way into FreeCAD, for a housing. Its shapes have fixed sizes; [a model with named sizes](other-formats.md#from-here-into-freecad) comes from `rfsolve convert --to freecad`.

### Make a schematic from a layout

```bash
rfsolve convert my_filter.kicad_pcb --to qucs,circuitrf-sch,ltspice --band 1:10
```

A proposal, to be compared with a field solver. [What it can hold](../rfsolve/README.md#a-schematic-from-a-layout).

## Short questions and answers

| Question | Answer |
| --- | --- |
| Why was a solver "skipped"? | The board has something that it cannot solve, and the line says what: parts or vias. The others go on. |
| Can I install it on a computer without the internet? | Yes: [one download, or a USB drive with the solvers too](install.md#without-the-internet) |
| Two solvers disagree. Which one is right? | Often neither quite. Read [the traps](solver-notes.md#traps) first, then use a finer mesh and a third solver. |
| mom25d says "too large for a quick solve". | The board has much copper edge, or a band that starts low and so needs long feed lines. With `--mesh grid` the thinnest slanted or curved copper sets the cells of the whole board too. Try `--quality fast` or a higher start of the band. `--large` begins it all the same: many minutes to hours, and tens of GB. |
| The result is too good, like a bare line. | Look at the copper in the picture, and whether [parts touch](../rfsolve/README.md#rules-for-a-board). Until 2026-12-30 mom25d also [lost stubs with a round end](solver-notes.md#traps): solve such a board again. |
| `from-dxf` cannot find my port. | The message names the nearest edge. Ports are in mm, whatever the unit of the drawing. |
| Is the width at a port wrong? | It probably sits on a connector pad. [Cut the pad off](other-formats.md#gerber). |
| Where are my vias? | A DXF has none, and so has everything that came through DXF. Add them in KiCad. |
| FreeCAD says "Failed to parse expression". | A size has the name of a unit, such as `l` or `h`. [Take another name](other-formats.md#freecad). |
| FreeCAD "cannot read" a file that is there. | As a snap it sees only your home folder, without hidden folders. |
| Can I solve a connector, a waveguide or a housing? | [Not with `rfsolve`](other-formats.md#step): it is for planar boards. |
| Do I need Sonnet or Genesys? | No. If you have them, `rfsolve` [writes and reads their files](translate.md#use). |
| It takes too long. | `--quality fast`, a narrower `--band`, mom25d alone, or [other computers](#give-long-work-to-other-computers) with `--fleet`. |
| "Application Stopped. Device memory is nearly full" | A solver reached [its memory limit](../rfsolve/README.md#start-your-own-board-in-four-steps) and was stopped. The rest of the computer is not in danger. Take mom25d, a narrower `--band` or `--quality fast`; `--memory` changes the limit. |
| Must I solve old boards again after an update? | [CHANGELOG](../CHANGELOG.md) says which. |
| Something is not installed, or a window does not open. | [Install](install.md#if-something-does-not-work), [guide](guide.md#if-something-does-not-work). |

The pictures `howto-*.png` are made by [`make_howto_pictures.py`](images/make_howto_pictures.py).
