# Changes

What changed for the user, newest first. The rules for versions: [docs/releases.md](docs/releases.md).

## 0.1.0, not released yet

The first version. Until it is released, a copy from Git calls itself `0.1.0.dev0` and names its commit.

**What it does**

- **Solve:** `rfsolve run` takes a KiCad board, or a design from Qucs-S, circuitRF, DXF, Genesys or Sonnet, to six open-source field solvers and puts the results into one plot, on this computer or on several (`--fleet`).
- **Translate:** `rfsolve convert` takes layouts and schematics between KiCad, Genesys, Qucs-S, circuitRF, LTspice, Sonnet, Hertzon and DXF, one or many, and checks each file that it writes. [What goes where](docs/translate.md).
- **A schematic from a layout**, made from its lines, tees, coupled lines, gaps, R, L, C and so on. `rfsolve elements` shows what in a layout only a field solver can calculate.
- **Lines at 45 degrees and arcs** between two lines are elements too, and come out as lines of the right length.
- **Do what can be done:** with `--allow placeholders` a layout with a few places that no circuit model has gives a schematic too, with a box in each such place for you to finish.
- **A FreeCAD model from any layout:** `rfsolve convert my_filter.kicad_pcb --to freecad` gives each line a width and a length with a name, ready for `rfsolve sweep`. Vias are in it.
- **A Python script for EMerge from any layout:** `rfsolve convert <board> --to emerge` writes one file with comments that draws, meshes and solves the board, and needs only EMerge. [For experiments](docs/howto.md#experiment-with-emerge-in-python).
- **Tolerances and sizes:** `rfsolve study` shows what the board maker's tolerances do, with an estimate of the yield; `rfsolve sweep` tries other sizes of a Qucs-S schematic or of a [FreeCAD model](docs/howto.md#a-freecad-model-also-with-other-sizes).
- **Tolerances and sweeps of a Sonnet project without translation:** `rfsolve study my.sonx` and `rfsolve sweep my.sonx` write copies of the project in which only the chosen values differ, and make the report from what your Sonnet solved. [How](rfsolve/README.md#a-sonnet-project-in-its-own-format).
- **Files for Sonnet, Genesys and LTspice** are named in the README as a main purpose, with [what each program gets](README.md#files-for-sonnet-genesys-and-ltspice).
- **Each run writes a report**, `report.md` and `report.pdf` in the results folder: how far the solvers are apart, the curves, the schematic, the copper that they got, and how each one was solved. `rfsolve compare` makes it from older results too. [What is in it](rfsolve/README.md#start-your-own-board-in-four-steps).
- **Does each example agree with the file it came from?** `rfsolve examples --truth` compares every board in `circuits/` with its [origin file](circuits/README.md#origin-files-one-for-each-open-format) and its schematic. With `--solve` a solver must also give the values that somebody else measured, published or calculated. `[truth]` in `circuit.toml` names them.
- **Windows** for translating, tolerances and sizes: `rfsolve window`, `study --window`, `sweep --window`. [Guide with pictures](docs/guide.md).
- **Gerber, GDSII, STEP, FreeCAD (also with other sizes), SVG, PDF and other board programs:** [the way in for each](docs/other-formats.md), and out to GDSII, with four small tools in `rfsolve/extra/`. A whole Gerber set goes in at once, with its drills as vias. GDSII brings its vias too, if you name their layer.
- **A solver cannot bring the computer down:** on this computer too, `run`, `study`, `sweep` and `vary` limit its memory (80 % of what is free, or `--memory`).
- **Newer solvers are welcome.** `rfsolve trial` solves test circuits with each new release and with the one that is here, and says if it is good. [How we keep up](docs/updates.md).
- **A private copy of all that the installer fetches:** `rfsolve/extra/mirror.sh`, and `RFSOLVE_MIRROR=<folder> rfsolve/install.sh` installs from it without the internet. [Why and how](docs/updates.md#a-private-copy-for-the-day-when-something-is-gone).
- **[How do I …?](docs/howto.md)** Short answers with one command each, also for the other programs around it.
- **Demos:** `demos/showcase.sh` shows all of this with the circuits here and the solvers that are installed, on one page with pictures; [one script for each](demos/README.md).
- **For other programs:** the [neutral netlist](docs/rfnet.md), `.rfnet`, and `translate.py`, which needs only Python. [Schemas](docs/schemas/) for it and for the settings files.
- `rfsolve update` looks for a new version. At a terminal and in the window this happens once a day; `rfsolve update --off` stops it.

**Known limits:** [what you can rely on](README.md#what-you-can-rely-on), and [what is planned](docs/ideas.md).
