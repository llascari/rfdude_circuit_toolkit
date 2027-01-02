# User guide: the windows and the command line

What to start for which job, with pictures. A short answer to one question: [How do I …?](howto.md) Every window only runs a command of `rfsolve`, so both give the same files. Details of each command: [`rfsolve/README.md`](../rfsolve/README.md). Words: [`GLOSSARY.md`](../GLOSSARY.md).

## Start here: one window for everything

```bash
rf-start                       # also in the menu of the desktop: "rfsolve: start"
```

![The start window with a design, its copper and the jobs](images/window-start.png)

1. **Choose a design:** a file of KiCad, Sonnet, Genesys, Qucs-S, circuitRF or LTspice, a DXF, or a [circuit folder](../circuits/README.md). To practise, take `circuits/shorted-stubs`. The pictures on this page are made with it and with the examples. **Last used** lists the ten designs that you last clicked a job for. The list stays on this computer, and **Forget all** in it clears it.
2. **Look at it.** The copper appears on the right, with the stackup and the impedance at each port below it: exactly what the solvers will get. Nothing is solved yet.
3. **Click a job.** It opens in a window of its own, with the design filled in. A grey job cannot take this kind of file.

| Job | What you get | More |
| --- | --- | --- |
| Look | ports, stackup, and which copper is a [standard element](../GLOSSARY.md#board-and-materials) | |
| Solve, Compare | S-parameters from one solver, or from several in one plot | [Solve a design](#solve-a-design) |
| Translate, Schematic | files for other programs | [Translate designs](#translate-designs) |
| Tolerances | what the limits of the board maker do, and the yield | [Tolerances and yield](#tolerances-and-yield) |
| Sizes | other sizes of a schematic, a FreeCAD model or a Sonnet project | [of a schematic](#other-sizes-of-a-schematic), [of a FreeCAD model](#other-sizes-of-a-freecad-model) |
| Target | the size that puts a band edge where you want it | [How](howto.md#find-the-size-for-a-wanted-band-edge) |
| Browse | the cases of a run, while it works and afterwards | [Look through the cases](#look-through-the-cases-of-a-run) |
| New | a starter board for KiCad | [Solve a board](#solve-a-board) |

**All options …** opens a form with a field for every option, where the usual window leaves some out.

### Every window shows its command

Below its fields each window shows **the command** that it runs, and it changes with every tick and number. Press **Copy**, and paste it into a terminal: it does the same. That is the easy way to learn the command line, to repeat a job later, or to put it into a script. Settings that no option can say are in a file, and then the command names that file, which Start writes.

## Solve a design

![The form for solving, after a run: the command, what it said, and the curves](images/window-form-solve.png)

1. **Tick the solvers.** **Solve** begins with the quick mom25d, **Compare** with all quick ones on this computer. Hold the mouse over a name to see how long it takes and what it cannot solve. Grey: not on this computer; `fleet` in **More options** frees those that other computers may have. The band is asked for only if the design has none.
2. Press **Start**. **What it says** shows the messages, **Solver log** what the solver itself writes while it works.
3. **The result** shows the curves when it is done. **Open the result** opens the report, **Open its folder** all files. **More options** holds every option of the command.

**With Sonnet, if you have it:** it is one more box. Here a Sonnet project is solved by Sonnet and by mom25d. Sonnet solves a copy of your project with its own cells and box; mom25d gets the board that is made from it. [More](../rfsolve/README.md#a-sonnet-project-in-its-own-format).

![The form for comparing: a box for each solver, with mom25d and Sonnet ticked for a Sonnet project](images/window-form-compare.png)

[Which solver](howto.md#choose-a-solver), and [is the result right?](howto.md#know-whether-a-result-is-right) What becomes of a [design of another program](howto.md#solve-a-design-of-another-program-directly).

## Look through the cases of a run

![A sweep that is running: two cases with S11 and S21, beside the nominal one](images/window-browse.png)

The browser opens with **Browse** in the start window, with **Browse the cases** in the window for tolerances and sizes, or as `rf-browse`. It shows a run while it works: its state, the time left, the log of the solver.

- **Choose cases** in the table: one, several with Ctrl, or **Choose all**.
- **Tick the curves:** S11, S21 and so on, in any combination. The colour says which case, the kind of line which S-parameter. The curve under the mouse is named.
- **Report now** reports on what is solved so far. **Stop the run …** asks first.
- **Parts of the board** have a table beside the curves: [below](#try-values-of-the-parts).

[All that it can do](howto.md#follow-a-run-and-look-through-its-cases).

## Which window or command?

| I want to … | Window | Command |
| --- | --- | --- |
| do any of these with the mouse | `rf-start` | |
| solve a board, or compare solvers | `rf-solve --window`, `rf-compare --window` | [`rfsolve run`](#solve-a-board) |
| take designs from one program to another | `rf-window` | [`rfsolve convert`](#translate-designs) |
| know what the tolerances of the board maker do, and the yield | `rf-tolerances --window` | [`rfsolve study`](#tolerances-and-yield) |
| try other sizes of a Qucs-S schematic or a FreeCAD model | `rf-sizes --window` | [`rfsolve sweep`](#other-sizes-of-a-schematic) |
| find the size, or sizes, that put band edges where I want them | `rf-target --window` | [`rfsolve sweep --goal`](howto.md#find-the-size-for-a-wanted-band-edge) |
| get the whole job as a Python script | `rf-script` | [`rfsolve script`](howto.md#the-whole-job-as-a-python-script) |
| look through the cases of a run | `rf-browse` | [`rfsolve browse`](howto.md#follow-a-run-and-look-through-its-cases) |
| draw a new board | KiCad | [`rfsolve new`](#solve-a-board) |

Tolerances and sizes are two modes of one window; two buttons at the top left change between them. The [demos](../demos/README.md) show each command before they run it.

## The job as a Python script

![The form for a script: the steps are ticked, and the command that makes it](images/window-script.png)

**Script** in the start window asks for the steps, and only for what they need. **Start** writes the script beside the design and runs nothing. Open it in an editor: what you may want to change is at the top, and each step says what it does.

The other windows have **Python script …** beside their command: the same for that one job, with what you set in the window. [What is in it, and how to run it](howto.md#the-whole-job-as-a-python-script).

## Translate designs

```bash
rfsolve window                      # empty
rfsolve window old_designs/         # with a folder, or with files
```

### 1. Choose the designs and the formats

![The empty window for translating](images/window-translate-1-empty.png)

1. **Add files…** or **Add folder…**. A folder is searched with everything below it.
2. Tick the formats. The upper line is for layouts, the lower one for schematics. A grey format needs a program that is not on this computer. Hold the mouse over a format to see what it cannot hold.
3. Look at the output folder. Each design gets its own folder in it.
4. Press **Translate**.

**Leave out, where a format cannot hold them** decides what happens to a design with vias, parts (R, L, C) or a solder mask. Not ticked, the file is refused, because without them it would be another circuit. **or placeholders** writes the design with an empty box in each place that you must finish: an unknown part of a schematic, or a shape of a layout that has [no circuit model](../rfsolve/README.md#a-schematic-from-a-layout).

**One design only?** **All options …** beside Translate in the start window opens the form. Its formats are boxes to tick too:

![The form for translating: a box for each format, and the command that they make](images/window-form-translate.png)

### 2. Look at the result

![The examples after translating, one of them selected](images/window-translate-2-done.png)

Every file is read again and compared with its source. Select a line to see its picture: the source, each written file, and below it the difference in red. The text says what is exact and what was lost.

What each state means exactly: [the list](../rfsolve/README.md#what-you-get-and-the-states).

| State | What to do |
| --- | --- |
| ok | nothing |
| ok, losses | the copper is the same; read what the format could not hold |
| answer? | fill in the fields at the left, see below |
| refused | read the reason: the file cannot be read, or without the part that is named it would be another circuit |
| kept | you changed that file by hand, so it was not written again |
| WRONG, failed | do not use the file, and please [report it](../README.md#problems-and-changes) |
| not in it | the design has nothing for this format |

A design that has a layout and a schematic opens to two lines. With many formats the table is wider than the window: move it with the bar below it.

### 3. Answer what a DXF does not say

![A DXF whose first port was clicked](images/window-translate-3-ports.png)

A DXF has only copper. Type the substrate; every length needs its unit, such as `5 mil` or `0.127 mm`. For the ports press **Pick the ports in the picture** and click the end of each line, P1 first. Then press **Translate** again. Several selected files get the same answer.

### Good to know

- **Stop** keeps what is finished. **Translate** goes on from there.
- A file that you changed by hand is kept. **Write all again…** replaces it, after a question.
- **Open report** shows the state of every file, **Open overview** a small picture of every design.
- `job.toml` in the output folder holds everything you typed. `rfsolve convert job.toml` does it again without the window. **Save job…** writes it to another place.

**The same as a command:**

```bash
rfsolve convert old_designs/ --to kicad,sonnet --out translated
rfsolve convert old.dxf --to sonnet --er 9.9 --height 5mil --tand 0.002 --port 2.58,-2.84 --port 8.39,-2.84 --band 5:20
```

## Tolerances and yield

```bash
rfsolve study --window                            # empty
rfsolve study circuits/shorted-stubs --window     # with a circuit folder or a KiCad board
```

### 1. Say what varies

![What changes on the board, before anything is solved](images/window-study-1-changes.png)

1. **Open circuit folder…** or **Open board or schematic…**. A `study.toml` in the folder fills in the window.
2. Tick what varies, and type how much, plus and minus: `0.025 mm`, `5%`, or for the dielectric constant a number. Use the limits of your board maker.
3. Look at **What changes**: the copper, a hole and the board from the side, at both limits. Nothing is solved yet. After a change press **Show changes**.
4. Look at the number of cases below the settings. Each one is a solve.
5. Press **Start**.

| Setting | Usual | Change it when |
| --- | --- | --- |
| Mesh | normal | `fine` for narrow gaps and above 20 GHz |
| Follow the edges at, dB | 3, 20 | your limits are at other levels |
| Random boards | 0 | you want to check the yield estimate: 20 |
| In the metal box of the circuit | as in the folder | the housing matters. Only for a circuit with a `[box]` |
| Also all limits at the same time | off | you want the worst case. With three parameters 8 more cases |
| Mesh check | on | leave it on: it shows which shifts mean nothing |

### 2. Read the results

![Curves at the limits](images/window-study-2-curves.png)

**Curves:** one picture for each parameter, nominal in black, the two limits in colour. Look first whether the curves only move or also change their shape.

![Sensitivity of each band edge](images/window-study-3-sensitivity.png)

**Sensitivity:** how far each band edge moves for each parameter. The longest bar, at the top, is the tolerance to discuss with the board maker. The grey range is what another mesh does: a bar that is not clearly longer is no result.

![Estimated spread of the band edges](images/window-study-4-yield.png)

**Yield:** 10,000 boards, estimated from the solved cases in seconds. It shows how far each band edge spreads. The share of good boards needs the limits of the design, which stand in the `study.toml` ([how](../rfsolve/README.md#yield-without-a-solver)). [How well the estimate does](sweeps.md#yield-without-a-solver).

### Good to know

- **Line width, holes and sizes with mom25d:** one mesh for all cases, which [moves with the copper](../GLOSSARY.md#solvers).
- **Stop …** asks first, keeps the solved cases, and **Start** goes on from there. **Browse the cases** shows the run [while it works, with the log of the solver](howto.md#follow-a-run-and-look-through-its-cases). Earlier settings show their earlier results again.
- **Open report** opens the PDF, or the Markdown file if there is none. Every run has a folder of its own with the time in its name; nothing is replaced.
- With **Solver: sonnet**, Start writes Sonnet projects, and the browser opens with the cases that wait. If Sonnet is on this computer, **Solve in Sonnet** there solves them with your licence and makes the report. Else solve them where it is, then press Start again.
- **Save settings…** writes a `study.toml`. Lab computers and limits of the design are only for the command.

**The same as a command:**

```bash
rfsolve study circuits/shorted-stubs --tolerance height=5% --tolerance er=0.05 --tolerance drill=0.05mm --only height,er,drill
rfsolve study circuits/shorted-stubs --list       # only draw what changes
```

## Other sizes of a schematic

```bash
rfsolve sweep --window
rfsolve sweep circuits/shorted-stubs --window
```

For a Qucs-S schematic whose sizes have names, such as `W1=1 mm` in an equation. Each case is drawn from the schematic again and solved.

### 1. Choose names and values

![The names of a schematic and what they change](images/window-sweep-1-changes.png)

The window lists every name that changes the board, with its value now. Without a `sweep.toml` it proposes values 10 % below and above. Tick one and type its values: a list, `0.8, 1, 1.4 mm`, or start, stop and step, `8:8.4:0.1 mm`. Usually one name moves at a time. **Every combination of the values** solves all of them, which soon is a lot: look at the number of cases.

### 2. Read the results

![Band edges over the length of the stubs](images/window-sweep-2-results.png)

**Results over the value** shows each band edge over the size. The black point is the schematic as it is, and the grey band is the mesh check. The slope tells how much to change a length to move the band. With several names, choose one beside the button.

### 3. Go on with one of the designs

Press **Open report**. Its table "Designs" lists every design with its values. Each one is saved in the folder of the report, and a later sweep does not change it:

| In `designs/<design>/` | To go on |
| --- | --- |
| `<name>.sch` | open it in Qucs-S: your schematic with the values of this design |
| `<name>.kicad_pcb` | open it in KiCad |
| `<name>.s2p` | the solved result, for a circuit simulator |
| all of it | `rfsolve run designs/Ls-8.4` solves it with other solvers; `rfsolve study designs/Ls-8.4` shows its tolerances |

The report as a Markdown file has links to all of them; the PDF shows the same names, but cannot open them.

- After a change in the schematic open it again: the list is read when it is opened. Results from before the change are not shown any more.
- Only the schematic counts. What was changed by hand on the KiCad board is not in the cases.

**The same as a command:**

```bash
rfsolve sweep circuits/shorted-stubs --vary Ls=8:8.4:0.1mm --only Ls
```

## Parts of a board

```bash
rfsolve study circuits/lc-lowpass --window
```

![Tolerances of the parts of a board](images/window-parts.png)

A board with R, L and C has a row for each of them under **Tolerances**, as soon as the board is read. Tick those that vary; 5 % is only to begin with. **Sizes and parts** at the top tries other values on purpose: `3.3, 3.9, 4.7 pF`, or files of makers: `a.s2p, b.s2p`. A name of a size comes from a schematic, so a board alone shows its parts there.

With mom25d the copper is solved once, and the cases that change only parts take almost no time. [More](parts.md#many-values-and-tolerances).

## Try values of the parts

```bash
rf-solve my_filter.kicad_pcb 0.1:4
rf-browse my_filter.kicad_pcb
```

![One run of a low-pass filter, with another value for its capacitor](images/window-values.png)

For a board with R, L and C that mom25d solved: one run, or any case of a study or sweep.

- **Type** a value, `open`, `short` or the name of an S-parameter file, or choose a file with **…**. The black curve follows, and the table below compares the results with those of the case.
- **Arrow keys** in a field go to the next larger or smaller value of the E24 series.
- The copper is not solved again, so it takes no time. What you typed stays when you click another case, for example the board at its thickest.
- **Copy as --part** copies the values as options for `rf-solve`. To keep them, put them on the board, or [under `[parts]`](parts.md#many-values-and-tolerances) in `circuit.toml`. The browser changes no file.

## Other sizes of a FreeCAD model

The same window, with a model drawn in FreeCAD instead of a schematic. FreeCAD must be installed; its own window stays closed.

```bash
freecadcmd rfsolve/extra/freecad_example.py --pass stub.FCStd          # a model to practise with: the one in the pictures
rfsolve sweep stub.FCStd --window
```

![A FreeCAD model with other stub lengths and pads](images/window-freecad-1-changes.png)

1. **Tick sizes and type values,** as above. The list has the sizes of the model that change the board, first those that change the shape of the copper. The first look takes some seconds: FreeCAD tries every size once.
2. **Type the band** and press **Show changes**: is it what you meant? Then **Start**.
3. **Read the results** as for a schematic. Here a longer stub moves the notch down:

![The notch over the length of the stub](images/window-freecad-2-results.png)

**Open report** lists every design. In `designs/<design>/` is a FreeCAD model with the values of that design, beside its KiCad board and its result. Your own model is not changed.

**Your own model** needs a part with the label `Copper`, sizes with names, and best also points `P1` and `P2` where the ports are: [what a model must hold](other-formats.md#freecad). If the window says that ports, height or εr are missing, put them into the model, or give them as options of the command.

**The same as a command:**

```bash
rfsolve sweep stub.FCStd --band 1:6 --vary ls=6,7,9,10mm --vary pad=3,5mm --quality fast
```

## The command line

`rfsolve` alone lists the commands, and `rfsolve run --help` the options of one. A board is a `.kicad_pcb`, or a [circuit folder](../circuits/README.md) with a `circuit.toml`, which already knows its band and box.

### Solve a board

```bash
rfsolve new my_filter --er 3.66 --height 0.508 --tand 0.0037       # a board with a 50 ohm line, two ports, ground and stackup
kicad my_filter.kicad_pcb                                          # draw, save
rfsolve check my_filter.kicad_pcb                                  # seconds: what the solvers will get, with a picture
rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d      # a first look
rfsolve run my_filter.kicad_pcb --band 0.5:6                       # all solvers, one after another
```

The results are in `my_filter_results/`. Open `report.pdf` first ([finished examples](example-reports.md)), then read `summary.txt` ([its columns](../GLOSSARY.md#comparing-results)). Believe a result where independent methods agree.

### All commands

| Command | What it does |
| --- | --- |
| `do` | [the usual jobs by name](howto.md#the-usual-jobs-by-name), which ask for what is missing: `rf-solve`, `rf-translate` and so on |
| `new`, `check`, `run` | start a board, look at what the solvers get, solve and compare |
| `compare` | write the comparison again from results that exist, for example with a new measurement: `--reference measured.s2p` |
| `elements` | which copper is a line, tee, step and so on that a circuit simulator can calculate, and what is left for a field solver, with a picture |
| `study`, `sweep` | tolerances; other sizes of a schematic |
| `script` | [a whole job as a short Python program](howto.md#the-whole-job-as-a-python-script), to learn from and to change |
| `browse` | [follow a run, and look through the cases](howto.md#follow-a-run-and-look-through-its-cases) of a study or sweep |
| `convert`, `window`, `formats` | translate; the same in a window; what each format can hold |
| `from-qucs`, `from-dxf`, `from-circuitrf`, `from-sonnet` | one design to a KiCad board, to solve or to go on in KiCad |
| `from-genesys` | everything in a Genesys workspace: boards, schematics, equations, stored results |
| `to-sonnet`, `to-hertzon`, `vary` | a project for that program, with more settings than `convert`; solve a Hertzon project for several values |
| `keep` | copy finished results to the shared artifact folder |
| `versions`, `trial`, `examples` | versions of the solvers; [try their newest releases](updates.md); check the core examples |
| `install`, `update` | what is on this computer and what is missing, with `install solvers` to get the solvers; look for a new version of `rfsolve` |

### Options that many commands have

| Option | Meaning |
| --- | --- |
| `--band 0.5:6` | GHz |
| `--quality fast`, `normal`, `fine` | the mesh. `fast` is for a first look only |
| `--box` | in the metal box of the `circuit.toml` |
| `--list` | say or draw what would be done; solve and write no result |
| `--fleet`, `--on lab-a` | on [other computers of yours](install.md#6-use-other-computers-too), or only on the named ones |
| `--out folder` | where the results go |
| `--force` | replace files that exist. Without it nothing of yours is written over |

A command that failed ends with an error status, so it can be used in a script. A solver that cannot solve a board says "skipped" with the reason; that is no error.

## If something does not work

| What you see | Why, and what helps |
| --- | --- |
| "Not installed yet" | [install it](install.md); for translating only, one command |
| "The window needs Tk" | the package `python3-tk` is missing |
| A format or solver is grey | its program is not on this computer, or not [connected](install.md#4-each-program) |
| "No result for these settings yet" | the settings in the window have no solved cases. Press Start, or go back to the earlier settings |
| "No band edge could be estimated here" | the curve has no clear edge at the levels in "Follow the edges at". Try other levels, or a wider band |
| Two solvers disagree | read [the known traps](solver-notes.md#traps) before you believe either |

The pictures of this page are made by [`make_window_pictures.py`](images/make_window_pictures.py), on a screen that nobody sees. Run it again after a change of a window.
