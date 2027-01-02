# Changes

What changed for the user, newest first. The rules for versions: [docs/releases.md](docs/releases.md).

## 0.3.0, not released yet

- **Find the size for a wanted band edge:** `rf-target my_filter.sch 4:8 L1=7:9mm "S21 -3 dB falling = 5.6"`, or `rfsolve sweep --goal`. It solves the ends of the range and a few values between them, and the report has the answer on top. For named sizes of a schematic or a FreeCAD model, and for R, L and C of a board. [How](docs/howto.md#find-the-size-for-a-wanted-band-edge). After an update from Git, `install.sh` makes the new command; until then `rfsolve do target` is the same.
- **Several sizes and several goals together:** `rf-target my_filter.sch 7:13 Ls=7:9mm Ws=0.7:1.6mm "S21 -3 dB centre = 10.5" "S21 -3 dB width = 3.3"`. If they cannot all be met, it shows the nearest combination and how far each goal is off. [How](docs/howto.md#find-the-size-for-a-wanted-band-edge).
- **Sonnet is a solver like the others, if you have it:** `--solvers sonnet` solves a board with your own Sonnet, also beside open solvers in one report. `rfsolve sweep` takes `--solver sonnet` for a schematic or a FreeCAD model, and `--goal` works for these and for Sonnet projects. Sonnet is started only when you name it or say yes, and is never part of `all`. Boards with R, L and C too, as components of Sonnet, with values, packages and the `.s2p` files of makers. [How](README.md#if-you-have-sonnet).
- **Tick the solvers:** Solve and Compare in `rf-start` have a box for each solver, and so has the form for a script. No names to type. Sonnet is one of them where it is installed.
- **`rf-start` remembers your designs:** **Last used** lists the ten that you last clicked a job for, and **File …** opens where the last one is. The list stays on your computer, in `~/.local/share/rfsolve/last-designs.json`.
- **Sonnet solves your own project:** `rf-compare my_filter.sonx --solvers mom25d,sonnet` gives Sonnet a copy of the project with your cells and box, and mom25d the board made from it. Before, Sonnet got a new project made from the board, with other cells. [When it still does](rfsolve/README.md#a-sonnet-project-in-its-own-format). Comparisons of a `.sonx` with `--solvers sonnet` made before this can change a little.
- **openEMS takes 4 threads unless you say otherwise.** Before, it took 8 for most boards, which saved at most 13 % of the time on eight laptops and took up to 1.5 times as long on some. On a desktop computer try `--threads 8`. [Measurements](docs/solver-notes.md#openems-threads). `--threads` now also reaches openEMS in studies, sweeps and with `--fleet`; it was ignored there. Nothing has to be solved again.
- **EMerge 3.1.1** is the tested version; `rfsolve/install.sh` gets it. On eight circuits it gives the same results as 3.1.0, in 4 to 14 % less time. Nothing has to be solved again. [More](docs/updates.md#moved).
- **`rfsolve trial` no longer blames a new version for an old error.** A value of others that the version before missed by as much does not give LOOK any more; the report names it. [The answers](docs/updates.md).

## 0.2.0, 2027-01-02

Put in another value for a part without solving again, tolerances without jumps, and a mesh that follows slanted copper.

**What to solve again**

- **Every board with a through-hole connector at a port, in the planar solvers:** its port may have been shorted, and the result wrong altogether.
- **A board with a part without a value** (a diode, for example), in mom25d: it was a short circuit there.
- **Whatever you compare with a new result of mom25d.** With triangles \|dS\| changes by up to 0.03 on most circuits here (largest over the band, normal mesh, linear, no unit), by 0.05 to 0.06 on narrow filters, and by more on the [K-band diplexer](circuits/diplexer-kband/README.md). `--mesh grid` gives the old mesh. Cases of studies and sweeps, and copper that was kept, are solved again by themselves.

Nothing has to be converted again.

**New, and corrected**

- **Another value for a part, at once:** `rf-solve my_filter.kicad_pcb --part C1=4.7pF`. mom25d solves the copper once, keeps it beside the result, and adds the parts afterwards, so a new value takes no new solution. `open`, `short`, and another kind of part (`C1=10ohm`) work too. EMerge and openEMS take the same option and solve again. [How](docs/howto.md#try-other-values-of-the-parts).
- **The S-parameter file of a maker in place of a value:** `--part C1=c_maker.s2p`, or a field `S-parameters` on the part in KiCad. `.s1p` and `.s2p`, for parts with two pads, with mom25d; the other solvers are skipped with the reason. [Step by step, and what is left out](docs/parts.md).
- **Many values of a part, and tolerances of parts:** `rf-sizes my_filter.kicad_pcb C1=3.3,3.9,4.7pF` also takes a KiCad board and files of makers (`C1=a.s2p,b.s2p`), and `rf-tolerances` takes `C*=5%`, both also in their window. With mom25d the copper is solved once for all of them. `[parts]` in `circuit.toml` keeps a value. [How](docs/parts.md#many-values-and-tolerances).
- **Tune parts by hand in the browser:** `rf-browse` shows the parts of a board beside the curves, also after one `rf-solve`. Type a value, or step through the E24 series with the arrow keys, and the curves follow at once. [How](docs/guide.md#try-values-of-the-parts).
- **The whole job as a Python script:** `rf-script my_filter.kicad_pcb 0.1:4 look,solve,translate --to qucs`, **Script** in `rf-start`, or **Python script …** beside the command in the windows. A short program with comments that calls `rfsolve` for each step and reads the results: to learn from, and to change. [How](docs/howto.md#the-whole-job-as-a-python-script). After an update from Git, `install.sh` makes the new command `rf-script`; until then `rfsolve do script` is the same.
- **The solved copper as one block in a schematic:** `rf-solve my_filter.kicad_pcb --sheet` writes sheets for Qucs-S and circuitRF with every part connected to the block, and beside them the usual schematic with circuit models. They are yours to change: later runs renew only the copper. In circuitRF a bias can go through the block, for diodes. [How](docs/parts.md#the-copper-as-a-block-in-a-schematic).
- **mom25d cuts the copper into triangles** that follow slanted and round edges, and no longer into a grid that draws them as a staircase. Lines at 45 degrees have their right length now (they were 2 to 3 % too long), three circuits with slanted copper or parts are solved 1.7 to 3.6 times faster with the normal mesh, and boards with slanted copper in ground areas, such as [`bandpass-9th-kicad`](circuits/bandpass-9th-kicad/README.md), can be solved at all. `--mesh grid` gives the old mesh. [The numbers](docs/solver-notes.md#triangles-or-the-grid-in-mom25d).
- **Studies and sweeps without small jumps:** with mom25d all cases have the triangles of the nominal board, moved with the copper, also for etching, holes, sizes and boards with parts. A new mesh in each case looked like an effect of a few MHz. A case whose copper became too different gets its own triangles, and the report names it. [How much smoother](docs/solver-notes.md#triangles-or-the-grid-in-mom25d).
- A schematic made from a layout shows `8.2 nH` in Qucs-S and circuitRF, and no longer `8.2e-09`.
- The report lists the parts with the values or files that the solvers got.
- A translation of a KiCad board names each part with two pads and no value of R, L or C, and leaves it out.
- **Corrected:** a part with two pads and no value of R, L or C, such as a diode, was a short circuit in mom25d. It is open now, as in EMerge and openEMS, and a warning names it. `--part D1=0.3pF` gives it a value.
- **Corrected: connectors with a pin through the board.** The plated hole of a signal pin was taken for a connection to ground, in all solvers but EMerge and openEMS, and the line that mom25d puts behind a port could touch the ground pads beside the pin. Both shorted the port: a band-pass filter showed −70 dB where it passes. Holes whose net is not on the ground layer are left out now, and so is copper in the way of that line; a warning and a note say so.
- **Corrected:** a report gave the number of triangles of mom25d as its unknowns.

## 0.1.0, 2027-01-01

The first release. Nothing has to be solved or converted again: there was no release before it. A copy from Git that is older calls itself `0.1.0.dev0`.

**What it does**

- **The usual jobs by name:** `rf-solve`, `rf-compare`, `rf-translate`, `rf-tolerances` and more ask for what is missing, show the full command and start it, at the command line or with `--window`. [The list](docs/howto.md#the-usual-jobs-by-name).
- **One window for everything:** `rf-start`, also in the menu of the desktop. Choose a design, see it, click the job. A field for every option is under "More options". [With pictures](docs/guide.md#start-here-one-window-for-everything).
- **Every window shows its command,** to copy and to learn from: the ticks and numbers as the options of `rfsolve`.
- **Follow a run and look through its cases:** `rf-browse` shows a tolerance run or sweep while it works: state, progress, the log of the solver, the copper of a case, and any S-parameters of any cases in one plot. It can report on the cases solved so far, stop the run after a question, and save a variant as a new design. [How](docs/howto.md#follow-a-run-and-look-through-its-cases).
- **No run ends by accident:** every window asks before it stops a run, and the safe answer is the one that Enter gives.
- **Any design can be solved directly:** `rf-solve my_filter.sonx`, also DXF, Genesys and schematics. It is converted only if the solver needs a board, compared with the original, and never changed itself. [What happens to it](docs/howto.md#solve-a-design-of-another-program-directly).
- **You see the copper first:** the form of `rf-solve --window` draws each design when you choose it, and `--show` opens the picture and the report.
- **Solve:** `rfsolve run` takes a KiCad board, or a design from Qucs-S, circuitRF, DXF, Genesys or Sonnet, to six open-source field solvers and puts the results into one plot, on this computer or on several (`--fleet`).
- **Translate:** `rfsolve convert` takes layouts and schematics between KiCad, Genesys, Qucs-S, circuitRF, LTspice, Sonnet, Hertzon and DXF, one or many, and checks each file that it writes. [What goes where](docs/translate.md).
- **A schematic from a layout**, made from its lines, tees, coupled lines, gaps, R, L, C and so on. `rfsolve elements` shows what in a layout only a field solver can calculate.
- **Lines at 45 degrees and arcs** between two lines are elements too, and come out as lines of the right length.
- **Do what can be done:** with `--allow placeholders` a layout with a few places that no circuit model has gives a schematic too, with a box in each such place for you to finish.
- **A FreeCAD model from any layout:** `rfsolve convert my_filter.kicad_pcb --to freecad` gives each line a width and a length with a name, ready for `rfsolve sweep`. Vias are in it.
- **A Python script for EMerge from any layout:** `rfsolve convert <board> --to emerge` writes one file with comments that draws, meshes and solves the board, and needs only EMerge. [For experiments](docs/howto.md#experiment-with-emerge-in-python).
- **Tolerances and sizes:** `rfsolve study` shows what the board maker's tolerances do, with an estimate of the yield; `rfsolve sweep` tries other sizes of a Qucs-S schematic or of a [FreeCAD model](docs/howto.md#a-freecad-model-also-with-other-sizes).
- **Tolerances and sweeps of a Sonnet project without translation:** `rfsolve study my.sonx` and `rfsolve sweep my.sonx` write copies of the project in which only the chosen values differ, and make the report from what your Sonnet solved. If Sonnet is on the computer, one button or `--solve` starts it. [How](rfsolve/README.md#a-sonnet-project-in-its-own-format).
- **Files for Sonnet, Genesys and LTspice** are named in the README as a main purpose, with [what each program gets](README.md#files-for-sonnet-genesys-and-ltspice).
- **Each run writes a report**, `report.md` and `report.pdf` in the results folder: how far the solvers are apart, the curves, the schematic, the copper that they got, and how each one was solved. `rfsolve compare` makes it from older results too. [What is in it](rfsolve/README.md#start-your-own-board-in-four-steps).
- **Does each example agree with the file it came from?** `rfsolve examples --truth` compares every board in `circuits/` with its [origin file](circuits/README.md#origin-files-one-for-each-open-format) and its schematic. With `--solve` a solver must also give the values that somebody else measured, published or calculated. `[truth]` in `circuit.toml` names them.
- **Windows** for translating, tolerances and sizes: `rfsolve window`, `study --window`, `sweep --window`. [Guide with pictures](docs/guide.md).
- **Gerber, GDSII, STEP, FreeCAD (also with other sizes), SVG, PDF and other board programs:** [the way in for each](docs/other-formats.md), and out to GDSII, with four small tools in `rfsolve/extra/`. A whole Gerber set goes in at once, with its drills as vias. GDSII brings its vias too, if you name their layer.
- **No silent giants:** mom25d says at once how many unknowns a board has, and does not begin one with more than 100,000 unless you add `--large`.
- **A solver cannot bring the computer down:** on this computer too, `run`, `study`, `sweep` and `vary` limit its memory (80 % of what is free, or `--memory`).
- **Newer solvers are welcome.** `rfsolve trial` solves test circuits with each new release and with the one that is here, and says if it is good. [How we keep up](docs/updates.md).
- **A private copy of all that the installer fetches:** `rfsolve/extra/mirror.sh`, and `RFSOLVE_MIRROR=<folder> rfsolve/install.sh` installs from it without the internet. [Why and how](docs/updates.md#a-private-copy-for-the-day-when-something-is-gone).
- **For computers without the internet:** one download for Linux, Windows or macOS with everything in it, and a script that collects the solvers too on a USB drive. [How](docs/install.md#without-the-internet).
- **[How do I …?](docs/howto.md)** Short answers with one command each, also for the other programs around it.
- **Demos:** `demos/showcase.sh` shows all of this with the circuits here and the solvers that are installed, on one page with pictures; [one script for each](demos/README.md).
- **For other programs:** the [neutral netlist](docs/rfnet.md), `.rfnet`, and `translate.py`, which needs only Python. [Schemas](docs/schemas/) for it and for the settings files.
- `rfsolve update` looks for a new version. At a terminal and in the window this happens once a day; `rfsolve update --off` stops it.

**Known limits:** [what you can rely on](README.md#what-you-can-rely-on), and [what is planned](docs/ideas.md).
