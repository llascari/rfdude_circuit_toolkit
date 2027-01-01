# Demos

See what `rfsolve` does, with circuits of this repository. Nothing of yours is read or changed. They need a copy of the
repository (`git clone`): an installed package has no circuits.

```bash
demos/showcase.sh              # all demos, then one page with all pictures: about 5 minutes
demos/showcase.sh --list       # what there is, how long it takes, and what is missing on this computer
demos/solve.sh                 # only one
```

Each demo shows its commands before it runs them. They are ordinary ones: copy one, and put your own file in it.

| Script | What you see | About | Needs |
| --- | --- | --- | --- |
| [`look.sh`](look.sh) | What the solvers get from a board, and which copper is a line, tee or step | 5 s | KiCad |
| [`translate.sh`](translate.sh) | Designs in the files of KiCad, Qucs-S, LTspice, Genesys, Sonnet, circuitRF, Hertzon and DXF, each compared with its source | 10 s | KiCad |
| [`schematic.sh`](schematic.sh) | A schematic made from a layout, also with a place that is left for you | 10 s | KiCad |
| [`solve.sh`](solve.sh) | One layout, all quick solvers that are installed, one plot | 75 s | a solver |
| [`planes.sh`](planes.sh) | The resonances of a supply plane, against a formula | 1 min | mom25d |
| [`sizes.sh`](sizes.sh) | Three lengths of a stub, each drawn and solved | 1 min | mom25d, Qucs-RFlayout |
| [`tolerances.sh`](tolerances.sh) | What board thickness and hole size do to a filter | 1 min | mom25d |
| [`windows.sh`](windows.sh) | The windows, to try with the mouse. Not part of the showcase | - | a screen |

The times are from a fast desktop computer. What is not installed is skipped and named; that is no error. The four that solve need KiCad too.

- **Which solvers:** mom25d, circuitRF and Hertzon if they are here. `--all-solvers` adds Fieldforge, openEMS and EMerge in `solve`, about 17 minutes more. `--solvers mom25d,openems` takes only these.
- **Results** are in `demo_results/`, which Git ignores: `index.html` for the showcase, `solve.html` and so on for one demo. The page opens at the end; `--no-open` prevents that. A demo that runs again replaces its own folder there and nothing else.
- **Several, in your order:** `demos/showcase.sh schematic solve`.

## Install first

`./rfsolve/install.sh --convert` is enough for `look`, `translate` and `schematic`, `./rfsolve/install.sh` for all. [What each program is and where to get it](../docs/install.md).

## Windows and macOS

[`demo.py`](demo.py) does the work and needs only Python 3.9. On Windows start `demos\demo.cmd translate`, on macOS the same scripts as on Linux. Neither was tried on a real computer yet, and the solvers
install only on Linux, so expect the first three demos there. [State](../docs/install.md#5-windows).

## Change them

The table `DEMOS` in [`demo.py`](demo.py) has the commands and the pictures to show. Next step after the demos: the [guide with pictures](../docs/guide.md).
