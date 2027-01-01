# Install rfsolve, and the programs that it works with

`rfsolve` itself is small and complete for translating. Every other program is a separate installation, and only needed for what stands beside it here. `rfsolve formats` and `rfsolve install` show at any time what is on your computer; what is missing is only switched off.

## 1. rfsolve

It needs [Python](https://www.python.org/downloads/) 3.11 or newer. [uv](https://docs.astral.sh/uv/getting-started/installation/) is the easiest way, because it brings a Python if yours is too old; [pipx](https://pipx.pypa.io/stable/) works in the same way.

```bash
uv tool install git+https://github.com/llascari/rfdude_circuit_toolkit       # or: pipx install git+https://…
rfsolve --version
rfsolve formats                                                    # what can be read and written here
rfsolve convert my_design.wsg --to qucs,ltspice,kicad-sch
rf-start                                                           # all of it with the mouse: choose a design, click the job
```

This also installs [the usual jobs by name](howto.md#the-usual-jobs-by-name): `rf-solve`, `rf-translate` and so on.

This needs [git](https://git-scm.com/downloads). No administrator rights. To remove it: `uv tool uninstall rfsolve`. It is not on PyPI yet, so `pip install rfsolve` does not find it.

**This takes the newest state, not a release**; `rfsolve --version` names the commit. For a release, add its name: `…/rfdude_circuit_toolkit@v0.1.0`. [All releases](https://github.com/llascari/rfdude_circuit_toolkit/releases).

**Once a day `rfsolve` asks GitHub if there is a new version**, only at a terminal or in the window. It sends nothing about you or your files, and installs nothing. `rfsolve update --off` stops it.

**To change the program, or for the test circuits**, take a copy of the repository instead: `git clone https://github.com/llascari/rfdude_circuit_toolkit`, then `rfsolve/install.sh --convert`, or `rfsolve/install.sh` with the solvers. Use one of the two ways, not both: each makes a command `rfsolve`.

**Without installing anything:** [`translate.py`](translate.md#to-bring-along-translatepy) takes schematics from one program to another with Python alone.

### Without the internet

For a computer behind a strict firewall, or with no network at all. Two ways, both without administrator rights and without git, pip or a Python on that computer:

**1. Download one file** from [the newest release](https://github.com/llascari/rfdude_circuit_toolkit/releases/latest) and carry it over, for example on a USB drive. It holds `rfsolve`, its own Python 3.13 and all packages:

| Computer | File, about 0.1 GB | Unpack it there, then |
| --- | --- | --- |
| Linux, 64-bit PC | `rfsolve-…-offline-linux-x86_64.tar.gz` | `bash install.sh` |
| Windows, 64-bit PC | `rfsolve-…-offline-windows-x86_64.zip` | double click on `install.cmd` |
| Mac with an Apple chip, macOS 14 or newer | `rfsolve-…-offline-macos-arm64.tar.gz` | `bash install.sh` in a terminal |

**2. With the solvers** (Linux on a 64-bit PC): `rfsolve-offline.py` of the same release collects everything on a drive. Run it on any computer that has the internet and Python 3.9 or newer; that can be a Windows computer:

```bash
python3 rfsolve-offline.py /media/usb --solvers       # 1.9 GB, a few minutes. In a copy of the repository: rfsolve/extra/offline.py
```

Then, on the other computer: `bash /media/usb/rfsolve-…-with-solvers/install.sh`. It needs 3.7 GB there.

- **With it:** mom25d, Fieldforge, EMerge, circuitRF and the reader of KiCad boards are installed. Hertzon lies in `files/`, to be installed by hand.
- **Not with it:** [KiCad](#kicad), which every solver needs to read a board, [openEMS](#openems) and [Qucs-RFlayout](#qucs-rflayout). They belong to the system or are built on it. Get KiCad there first, in the way your administrator installs programs. It also brings the system libraries that EMerge needs (`libGLU.so.1` and some of X11); `install.sh --check` names one that is missing.
- **Why the solvers are not a download here:** each has a licence of its own, and comes from its own authors. The script takes the versions that were tested.
- **Checked:** the installer compares every file with its checksum, so a bad copy is noticed. `SHA256SUMS` of the release does the same for the downloads. The same command again goes on after a broken download.
- **Newer version:** the same way again. To remove it, delete `~/.local/share/rfsolve` and `rfsolve` and `rf-*` in `~/.local/bin`.

Tried on 2027-01-01 on Linux, with the network cut off and an empty home folder: installed in 12 s, with the solvers in 42 s, and four solvers solved a board. The packages for Windows and macOS are installed and used on GitHub's computers before each release; nobody has tried them by hand yet.

## 2. What do I need for my job?

| Job | Also needed |
| --- | --- |
| Schematics between Genesys, Qucs-S, circuitRF, KiCad, LTspice and the neutral netlist | nothing |
| Layouts from Genesys, Sonnet and DXF to Sonnet, DXF and circuitRF | nothing |
| Read or write KiCad boards | [KiCad](#kicad) |
| A schematic from a layout | nothing; [circuitRF](#circuitrf) for some shapes, such as a line that comes to its port at 45 degrees |
| Read a circuitRF layout | [circuitRF](#circuitrf) |
| A layout from a Qucs-S schematic | [Qucs-S](#qucs-s), [Qucs-RFlayout](#qucs-rflayout) and [KiCad](#kicad) |
| Write Hertzon projects | [Hertzon](#hertzon) |
| Compare a translated schematic with the program's own netlist | that program: Qucs-S, KiCad, circuitRF or [LTspice](#ltspice). Without it a note says that this was not done |
| Solve boards: `run`, `study`, `sweep` | [the solvers](#3-the-solvers) |
| Sweep a FreeCAD model (`.FCStd`) | [FreeCAD](https://www.freecad.org) 1.0 or later, without a window. Optional: without it the program says where it looked and asks once in a terminal for the command |

Genesys and Sonnet are never needed: `rfsolve` reads and writes their files itself.

FreeCAD is optional: only the FreeCAD models need it. Nothing in the install asks for it.

## 3. The solvers

Linux on a 64-bit PC (x86-64). First install by hand what stands in the first table, then:

```bash
rfsolve install             # only looks: what is here, what is missing
rfsolve install solvers     # 3.4 GB in ~/.local/share, no administrator rights, safe to repeat
```

In a copy of the repository the same is `rfsolve/install.sh --check` and `rfsolve/install.sh`.

| By hand, before | Why |
| --- | --- |
| [KiCad](#kicad) | every board goes through it |
| [openEMS](#openems) | a solver that is built on your computer |
| [Nix](https://nixos.org/download/) | builds [Qucs-RFlayout](#qucs-rflayout) |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) with `uv python install 3.13`, or [Hertzon](#hertzon) | EMerge needs Python 3.13 |
| git, curl, and for the system's Python the package `python3-venv` | to fetch and install the rest |

| `rfsolve install solvers` then brings | |
| --- | --- |
| [mom25d](https://github.com/erdarnel/mom25d), [Fieldforge](https://github.com/0xSufi/fieldforge), [EMerge](https://github.com/FennisRobert/EMerge) | solvers, each in a Python environment of `rfsolve` |
| [circuitRF](#circuitrf) | a program with a window of its own, and a solver |
| [RFsim](https://github.com/NBalciunas/kicad-rfsim) | the reader of KiCad boards, and the front end for openEMS |
| Qucs-RFlayout | draws a board from a Qucs-S schematic |

A new installation gets the **versions that were tested last**, written in [`install.sh`](../rfsolve/install.sh). A newer one that is here already stays. An older circuitRF or Hertzon is yours: it is updated only if you say yes, or with `rfsolve install solvers --yes`. Every result names the version that made it. `rfsolve versions` shows them beside the newest ones; `rfsolve trial` [compares a new release](updates.md) with the tested one. Then use them, for example the quick one:

```bash
rfsolve new my_filter
rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d
```

One solver missing? The others still work: name them with `--solvers`. For a start, KiCad and mom25d are enough; without Nix, openEMS or Python 3.13 the installer says what it leaves out, installs the rest, and ends with exit status 1.

**Tried on 2026-12-31** in an empty Ubuntu 24.04 without anything of ours: both ways of step 1, KiCad 10 from its PPA, `rfsolve install solvers`, and a board solved with mom25d. Not tried there: building openEMS, Qucs-RFlayout with Nix, and the windows.

## 4. Each program

### KiCad

- **Get it:** version 10 from [kicad.org](https://www.kicad.org/download/linux/); for Ubuntu and Mint the [KiCad PPA](https://www.kicad.org/download/ubuntu/). It must be a normal package of the system, because `rfsolve` uses its Python module: `/usr/bin/python3 -c "import pcbnew"` has to work. The Flatpak keeps that module to itself.
- **Connect it:** `rfsolve install kicad` fetches the reader of boards, once. With `install.sh` it is there already.
- **Use it:** `rfsolve convert my_board.kicad_pcb --to sonnet,dxf`, `rfsolve new my_filter` for a board to draw on. [Rules for a board](../rfsolve/README.md#rules-for-a-board).

### Qucs-S

- **Get it:** from [its page](https://ra3xdh.github.io/), which has packages for Debian, Ubuntu, Fedora and openSUSE. The simulator Qucsator-RF must be there too: `qucsator_rf --version` has to answer. The page does not say for every kind of package whether it comes along.
- **Connect it:** nothing to do if `qucs-s` and `qucsator_rf` are commands. The AppImage has another name, so `rfsolve` does not find it by itself.
- **Use it:** `rfsolve convert my_filter.wsg --to qucs`, then open the `.sch` and simulate. With the solvers: `rfsolve run my_filter.sch --band 0.5:6`.

### Qucs-RFlayout

- **Get it:** `rfsolve install solvers` builds the tested version with [Nix](https://nixos.org/download/). `rfsolve` looks only for that one, because other versions draw other boards. [Its page](https://github.com/thomaslepoix/Qucs-RFlayout).
- **Use it:** never by hand. It works when a `.sch` becomes a layout.

### circuitRF

- **Get it:** `rfsolve install solvers` brings the tested version, keeps a newer one, and asks before it updates an older one. Without the solvers: the `linux-x64.tar.gz` from [its releases](https://github.com/potatobeanradio/circuitRF/releases), unpack it and start its `install.sh`; no administrator rights.
- **Connect it:** nothing to do if `circuitrf` is a command. Another copy for one run: `CIRCUITRF=<program> rfsolve run …`.
- **Use it:** `rfsolve convert my_filter.wsg --to circuitrf,circuitrf-sch`. [From its layouts](../rfsolve/README.md#start-from-a-circuitrf-schematic-and-layout).

### LTspice

- **Get it:** from Analog Devices, <https://www.analog.com/ltspice>. It is free, but not open source. On Linux it runs under [Wine](https://gitlab.winehq.org/wine/wine/-/wikis/Download).
- **Connect it:** for the comparison, `wine` and `xvfb-run` (package `xvfb`) must be commands, and LTspice where its installer puts it. Another place: the variable `LTSPICE`. No window opens.
- **Use it:** `rfsolve convert my_filter.wsg --to ltspice`. Keep the files of the folder together, open the `.asc` and press Run.

### Hertzon

- **Get it:** the `linux.tar.gz` from [its releases](https://github.com/c8501024/Hertzon/releases), unpack it and start its `install.sh`; it brings its own Python. Later, `rfsolve install solvers` offers to update an older one to the version that we tested.
- **Connect it:** nothing to do in its usual folder, `~/.local/share/hertzon`. Another place: the variable `HERTZON_HOME`.
- **Use it:** `rfsolve convert my_board.kicad_pcb --to hertzon`; as a solver: `--solvers hertzon`. [More](../rfsolve/README.md#with-hertzon).

### openEMS

- **Get it:** build it with its Python modules, as [its manual](https://docs.openems.de/en/latest/install/clone-build-install.html) says. The packages that it needs first are [listed there](https://docs.openems.de/en/latest/install/requirements.html); they need administrator rights.

  ```bash
  git clone --recursive https://github.com/thliebig/openEMS-Project.git
  cd openEMS-Project
  ./update_openEMS.sh ~/opt/openEMS --python
  ~/opt/openEMS/venv/bin/python -m pip install h5py
  ```

- **Connect it:** `rfsolve` starts `~/.local/bin/openems-python`, a small file that you make once. It names the Python that has the modules:

  ```bash
  printf '%s\n' '#!/bin/sh' 'exec "$HOME/opt/openEMS/venv/bin/python" "$@"' > ~/.local/bin/openems-python
  chmod +x ~/.local/bin/openems-python
  openems-python -c "import CSXCAD, openEMS, h5py"       # says nothing if all is well
  ```

- **Use it:** `rfsolve run my_board.kicad_pcb --solvers openems`.

### Genesys and Sonnet

Not needed. Save the workspace (`.wsg`, `.wsx`) or the project (`.sonx`, Sonnet 19.5 or later) and give the file to `rfsolve convert`. What it writes for them opens there. [Sonnet, with pictures](sonnet-example.md).

## 5. Windows

| | On Windows |
| --- | --- |
| Schematics between all programs; layouts from Genesys, Sonnet and DXF to Sonnet, DXF and circuitRF; by command | **works**, tested on GitHub's computers on 2027-01-01 |
| The window | meant to work, **not tried there yet** |
| KiCad boards, circuitRF layouts as input, Hertzon, a layout from a Qucs-S schematic, comparing with the netlists of other programs | not connected: `rfsolve` looks for these programs where Linux has them |
| Solvers, `rfsolve install`, `--fleet` | Linux only. WSL, the Linux inside Windows, may do; not tried |

Install it as in step 1. On 2027-01-01 [the tests](../.github/workflows/tests.yml) built, installed and used it on GitHub's Windows computers, with Python 3.11 and 3.14: of 460 tests 292 passed, none failed, and 168 were skipped, because they need KiCad, a solver, another program or Linux. The tests of the window are among the skipped ones. Nobody has used it on a Windows computer with KiCad or circuitRF installed.

**macOS:** the same tests on the same day: 300 passed, none failed, 160 skipped. The table above is what to expect there too.

## 6. Use other computers too

**Optional.** All solvers for one board can take hours. If you have other Linux computers, `--fleet` gives them the work: each solver, or each case of a `study`, `sweep` or `vary`, runs on one of them, and the results come back into the same report. Without `--fleet` all of it runs on your own computer.

The **fleet** is your own computers, reached over SSH. There is no service and no account behind it. The work is given out by a small separate program, [`fleet`](https://github.com/llascari/spare-computer-fleet) (MIT licence).

1. **Set up `fleet`** with its guide, [Build your own](https://github.com/llascari/spare-computer-fleet/blob/main/docs/build-your-own.md), steps 1 to 4. You give each computer a short name there, such as `lab-a`. `rfsolve` looks for the command at `~/.local/bin/fleet`, where the guide puts it.
2. **Install `rfsolve` and the solvers on each worker**, as in steps [1](#1-rfsolve) and [3](#3-the-solvers): the same solvers on all of them. Your own computer needs `rfsolve` and [KiCad](#kicad), because it prepares the board.
3. **Tell `fleet` how to find them.** It does not know `rfsolve` by itself and would stop with "unknown tool rfsolve". Put this into `~/.config/fleet/tools.toml` on your own computer:

   ```toml
   [tools.rfsolve]
   program = "rfsolve"
   version = "(rfsolve install || true) | grep -c '  ok:' | sed 's/$/ parts ok/'"

   [tools.hertzon]                 # only for `rfsolve vary`
   program = "hertzon"
   version = "~/.local/share/hertzon/.venv/bin/hertzon-cli version | tail -1"
   ```

4. **Check, then solve:**

   ```bash
   fleet tools rfsolve                                   # the same number for every worker; 9 parts are all
   rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d --fleet
   ```

**[What to use it for](howto.md#give-long-work-to-other-computers):** comparisons, tolerances, sweeps, tests and nightly jobs, each with its command.

`-` means that `rfsolve` is not on that computer. If the numbers differ, `fleet` refuses to start: `rfsolve install` on each worker shows what is missing. `--on lab-a,lab-b` takes only these computers. Limits for time and memory: [`--minutes` and `--memory`](../rfsolve/README.md#start-your-own-board-in-four-steps).

## If something does not work

- `rfsolve: command not found`: run `uv tool update-shell`, or `pipx ensurepath`, and open a new terminal.
- "The window needs Tk": the system's Python lacks it; an administrator installs `python3-tk`. The Python of uv has it.
- "not installed" for a program that is there: compare with "Connect it" above.
- [More messages and what they mean](guide.md#if-something-does-not-work).
