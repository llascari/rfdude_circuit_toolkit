# Test circuits

| Folder | Circuit | Board | Measured |
| --- | --- | --- | --- |
| [`lowpass-gerber/`](lowpass-gerber/README.md) | Stepped low-pass filter, 2.8 GHz, of others; from a Gerber file of AWR | FR-4, 1.55 mm | five markers, 1 to 4.8 GHz |
| [`lowpass-gds/`](lowpass-gds/README.md) | Low-pass filter with seven stubs, 2.2 GHz, of others; from a GDSII file | RO4003, 0.51 mm | - |
| [`lowpass-circuitrf/`](lowpass-circuitrf/README.md) | Low-pass filter with three stubs, 2 GHz, of others; circuitRF schematic and layout | RO4350B, 0.508 mm | - |
| [`patch-circuitrf/`](patch-circuitrf/README.md) | Patch with an inset feed, 5.8 GHz, of others; circuitRF layout | RO4350B, 0.762 mm | - |
| [`bandpass-kicad/`](bandpass-kicad/README.md) | LC band-pass with six parts, 915 MHz, of others; KiCad schematic and board | FR-4, 0.8 mm | - |
| [`bandpass-9th-kicad/`](bandpass-9th-kicad/README.md) | LC band-pass of ninth order, 240 to 1100 MHz, of others; KiCad schematic and board | see its page | - |
| [`uhf-pin-filter/`](uhf-pin-filter/README.md) | Band-pass tuned from 157 to 590 MHz by 16 PIN diodes; circuitRF schematic with equations, and the solved board with switched parts | εr 3.66, 0.762 mm | - |
| [`line-50ohm/`](line-50ohm/README.md) | 50 ohm line: the first check of a solver | FR-4, 1.6 mm | - |
| [`open-stub/`](open-stub/README.md) | One open stub, notch at 2.45 GHz | FR-4, 1.6 mm | - |
| [`shorted-stubs/`](shorted-stubs/README.md) | Two stubs with a via at the end, on opposite sides, 10 GHz: what the position of holes does | RO4350B, 0.508 mm | - |
| [`impedance-step/`](impedance-step/README.md) | Quarter wave of 25 ohm | FR-4, 1.6 mm | - |
| [`patch-antenna/`](patch-antenna/README.md) | One patch, 2.45 GHz | FR-4, 1.6 mm | - |
| [`patch-gerber/`](patch-gerber/README.md) | Patch with an inset feed, 2.45 GHz, of others; from a Gerber file | FR-4, 1.6 mm | openEMS results of its author |
| [`coupled-line-filter/`](coupled-line-filter/README.md) | Edge-coupled band-pass filter, 5.8 GHz | RO4350B, 0.508 mm | - |
| [`filter-29ghz/`](filter-29ghz/README.md) | Edge-coupled band-pass filter of the 2013 tolerance talk | RT/duroid 5880, 0.254 mm | - |
| [`lowpass-sheen/`](lowpass-sheen/README.md) | Published test: low-pass filter of Sheen et al., 1990; from a DXF | εr 2.2, 0.795 mm | FDTD results |
| [`diplexer-kband/`](diplexer-kband/README.md) | Diplexer for 22 to 25 and 28 to 31 GHz, three ports, in a metal box; from a DXF | RO3035, 0.254 mm | - |
| [`wilkinson/`](wilkinson/README.md) | Divider with its 100 ohm resistor, 2.4 GHz, three ports | RO4350B, 0.508 mm | - |
| [`attenuator-10db/`](attenuator-10db/README.md) | Three resistors and two vias: what packages do | RO4350B, 0.508 mm | - |
| [`lc-lowpass/`](lc-lowpass/README.md) | L, C, L at 1 GHz | RO4350B, 0.508 mm | - |
| [`branch-line/`](branch-line/README.md) | Coupler with four ports, 2.4 GHz | RO4350B, 0.508 mm | - |
| [`patch-inset/`](patch-inset/README.md) | Patch with an inset feed, 5.8 GHz | RO4350B, 0.508 mm | - |
| [`plane-pair/`](plane-pair/README.md) | Supply plane over ground: its resonances, against a formula | RO4350B, 0.508 mm | - |
| [`format-test/`](format-test/README.md) | No useful circuit: made to show mistakes of a translation between programs | RO4350B, 0.508 mm | - |

New to this? Start with `open-stub`: open `open_stub.sch` in Qucs-S and simulate it, look at `open_stub.kicad_pcb` in KiCad, then run
`rfsolve run circuits/open-stub --solvers mom25d` (10 seconds) and open `compare.png` in the results folder.

Those from `line-50ohm` to `filter-29ghz`, `shorted-stubs` and `format-test` come from [`make_basic.py`](make_basic.py), which computes their dimensions. To change one, edit its `.sch` in Qucs-S and add
`--redraw` to the run, or edit the board in KiCad. Running `make_basic.py` again overwrites the schematics.

Those from `wilkinson` to `plane-pair` are drawn by [`make_parts.py`](make_parts.py), without a schematic: `rfsolve convert circuits/wilkinson --to qucs` makes one. The formulas and sizes are in the script.

Two measured circuits are not in this repository: see [the section on them](#measured-circuits-not-in-the-repository).

**Numbers of mom25d before 2027-01-01** on the pages of the circuits were made on its rectangular grid. Since then it has [triangles](../docs/solver-notes.md#triangles-or-the-grid-in-mom25d), which change \|dS\| by up to 0.03 on most of them (normal mesh, linear, no unit); `--mesh grid` gives the old ones.

## Core examples: can we read what other programs save?

Four circuits go through every reader ([plan](../docs/plan.md#core-examples)). Each file was saved by the named program itself, read by `rfsolve`, and compared with the board here: copper, ports, vias,
stackup and metal box. "Copper to" is the largest distance between the edges. In Sonnet it cannot be better than its cells.

<!-- made by: rfsolve examples --table -->
| Example | DXF, saved by KiCad | Sonnet | circuitRF | Genesys |
| --- | --- | --- | --- | --- |
| [`open-stub`](open-stub/README.md) | yes: copper to 0.0 um; it holds no stackup, ports or vias | yes: copper to 11.5 um (cell 282 um), ports, stackup | not yet | not yet |
| [`coupled-line-filter`](coupled-line-filter/README.md) | yes: copper to 0.6 um; it holds no stackup, ports or vias | yes: copper to 12.0 um (cell 43 um), ports, stackup | no: circuitRF draws each step with both lines centred, this board has them level at the gap | yes: schematic: connections in 3 of 3 programs |
| [`diplexer-kband`](diplexer-kband/README.md) | yes: copper to 0.0 um; it holds no stackup, ports or vias | yes: copper to 0.0 um (cell 25 um), ports, stackup, box | not yet: we can write it, but circuitRF has not saved one | yes: copper to 0.0 um, ports, stackup, box; schematic: connections in 3 of 3 programs |
| [`format-test`](format-test/README.md) | yes: copper to 0.5 um; it holds no stackup, ports or vias | yes: copper to 23.5 um (cell 61 um), ports, via, stackup | not yet | not yet |
<!-- end -->

The files are in `native/` of each example, [reviewed](../docs/outside-material.md) by the maintainer; only the diplexer's workspace is in the shared artifact folder. Check them again with
`rfsolve examples`; `rfsolve examples --make FOLDER` lets the programs on this computer save new ones. Qucs-S: the two [measured circuits](#measured-circuits-not-in-the-repository) were saved by Qucs, and the [tests](../rfsolve/tests/test_rfsolve.py) read them when they are pointed to.

## Where the truth of each example is

Each core example has a **master file** for its layout (the board named in `circuit.toml`) and, where one exists, one for its schematic. The other formats are made from these, or checked against them by `rfsolve examples`. The logical path is the same for all four:

1. **Layout formats** (DXF, Sonnet, circuitRF layout, Hertzon) take copper, ports, stackup and box from the master board.
2. **Schematic formats** (Qucs-S, KiCad schematic, circuitRF schematic, LTspice, netlist) take parts and nets from the master schematic. `circuit.toml` names it with `schematic = "…"`; without that key, a Qucs-S or circuitRF file of the board's name beside it is used. Copper is a proposal only where no schematic exists, and then the answer says so.
3. **Genesys** takes layout and schematic together from its workspace, the one that Genesys saved.
4. A **native** file is proof of a reader only. It is compared with the master; it does not replace it.

| Example | Master board | Master schematic | Sizes and stored results | Native files |
| --- | --- | --- | --- | --- |
| [`open-stub`](open-stub/README.md) | `open_stub.kicad_pcb` | `open_stub.sch`, written by [`make_basic.py`](make_basic.py): microstrip MS1 to MS5, open end MS4 | the README: 2.45 GHz, 15.0 mm quarter wave on 50 ohm | `kicad.dxf`, `sonnet.sonx`; circuitRF and Genesys not yet |
| [`coupled-line-filter`](coupled-line-filter/README.md) | `coupled_line_filter.kicad_pcb` | `coupled_line_filter.sch`, written by `make_basic.py`: three pairs of coupled lines, with their steps | sizes from formulas; the README has the results of the solvers | `genesys.wsg` (written by `rfsolve`, opened, solved and saved by Genesys), `kicad.dxf`, `sonnet.sonx`; no circuitRF file: it draws the steps centred, this board has them level at the gap |
| [`diplexer-kband`](diplexer-kband/README.md) | `diplexer.kicad_pcb`, made from `source/diplexer.dxf` by `rfsolve from-dxf` | `diplexer.csch`, circuitRF's format, from `aa_design_combined` of the Genesys workspace (renamed `diplexer`), with its stackup in `diplexer.ctech`. Tapers stay tapers; a Qucs-S file cannot hold one | `source/equations.txt` | `kicad.dxf`, `sonnet.sonx`, `sondata/`; the Genesys workspace in the artifact folder; circuitRF not yet |
| [`format-test`](format-test/README.md) | `format_test.kicad_pcb` | `format_test.sch`, written by `make_basic.py`: microstrip MS1 to MS11, a via MS8, a step MS10 | the sizes table of its README: these are the truth | `kicad.dxf`, `sonnet.sonx`; circuitRF and Genesys not yet |

**Board and schematic are two masters, not copies.** A board carries things a schematic does not: stackup, box, roughness, copper and its vias. A schematic carries things a board does not: the circuit model, its parts and the couplings it can see. So each view keeps its own master, and neither is copied from the other.

**Known gaps.**

- A board with no master schematic beside it gets a schematic proposed from its copper, and the messages say so. Its Qucs-S output is exact, but Qucs-S has no taper, so each one is three lines (`--allow taper-steps=N` makes N). Its wires do not join the way the source does, so Qucs-S draws the sheet with named nets instead of wires.
- That a board and its schematic agree in copper, ports, vias and stackup is [checked](#origin-files-one-for-each-open-format) since 2026-12-31. It was true for all of them.

## Origin files: one for each open format

A file that `rfsolve` wrote cannot prove `rfsolve` right: reader and writer can share a mistake. So each open format needs a circuit whose [origin file](../GLOSSARY.md) came from another program or a person, better two. `[truth]` in its `circuit.toml` names the file, and the values that somebody else measured, published or calculated, each with a limit.

```bash
rfsolve examples --truth                        # 5 seconds: is each board the same as its origin file and as its schematic?
rfsolve examples lowpass-gerber --solve         # and does a solver give the outside values?
rfsolve examples --solve --fleet                # all of them, on other computers
```

<!-- made by: rfsolve examples --table (origins) -->
| Format | Origin files | Saved by | Outside values |
| --- | --- | --- | --- |
| Qucs-S | [not in this repository](#measured-circuits-not-in-the-repository) | Qucs, by the authors of Qucs-RFlayout | lowpass-measured: measured, stub-measured: measured |
| circuitRF schematic | [`lowpass-circuitrf`](lowpass-circuitrf/README.md) | circuitRF, by its author | lowpass-circuitrf: theory |
| circuitRF layout | [`lowpass-circuitrf`](lowpass-circuitrf/README.md), [`patch-circuitrf`](patch-circuitrf/README.md) | circuitRF, by its author | lowpass-circuitrf: theory, patch-circuitrf: design |
| DXF | [`diplexer-kband`](diplexer-kband/README.md), [`lowpass-sheen`](lowpass-sheen/README.md) | the maintainer, 2024, drawn here from published sizes | diplexer-kband: none, lowpass-sheen: published |
| GDSII | [`lowpass-gds`](lowpass-gds/README.md) | the authors of gds2sim | lowpass-gds: none |
| KiCad board | [`bandpass-9th-kicad`](bandpass-9th-kicad/README.md), [`bandpass-kicad`](bandpass-kicad/README.md) | KiCad 7, by its author, KiCad, from a script of its author | bandpass-9th-kicad: published, bandpass-kicad: published |
| KiCad schematic | [`bandpass-9th-kicad`](bandpass-9th-kicad/README.md), [`bandpass-kicad`](bandpass-kicad/README.md) | KiCad 7, by its author, KiCad, from a script of its author | bandpass-9th-kicad: published, bandpass-kicad: published |
| LTspice | **none yet** | - | - |
| Gerber | [`lowpass-gerber`](lowpass-gerber/README.md), [`patch-gerber`](patch-gerber/README.md) | AWR, by its designers, its author | lowpass-gerber: measured, patch-gerber: published |
<!-- end of origins -->

For a KiCad schematic, KiCad itself compares the connections with the board, `rfsolve` compares the values of the parts, and circuit theory with ideal parts must give the published curve.

LTspice is free but not open source, so it comes last. Genesys and Sonnet are commercial and are not counted; their files are in the [table above](#core-examples-can-we-read-what-other-programs-save).

- **The limits** are wide where the material was never measured: 5 % for `lowpass-measured` and 7 % for `stub-measured`, both on FR-4 ([not in this repository](#measured-circuits-not-in-the-repository)). They show a gross mistake, not a small one.
- **The other circuits** were drawn by our own scripts. Their boards and schematics are compared too, but both come from one script, so that shows only that they still fit together.
- **To add one:** the file must be [reviewed](../docs/outside-material.md) first. Then write `[truth]` with `origin`, `saved_by` and `[[truth.point]]` ([all entries](../docs/schemas/circuit-1.schema.json)).

## Add a circuit

1. Make a folder with the board (`.kicad_pcb`, or a Qucs-S `.sch` with the same name beside it). `rfsolve new name` gives a start.
2. Add measured data as Touchstone, if you have it. State the calibration plane: solver results are at the centres of the port pads.
3. Write `circuit.toml`:

   ```toml
   title    = "Edge-coupled band-pass filter, RO4350B"
   board    = "bpf.kicad_pcb"
   band     = "1:6"                 # GHz
   measured = "bpf_measured.s2p"    # leave out if there is none
   source   = "own design"
   licence  = "GPL-3.0"
   ```

   Other entries: `ports`, `roughness` in µm, a metal `[box]`, and `report_schematic`, the schematic to draw in the report of a run if it is not the one beside the board. [All of them](../docs/schemas/circuit-1.schema.json).

4. Add a line to the table above, and a short `README.md` for what the numbers cannot say: how it was measured, what is uncertain.
   `rfsolve check circuits/<name>` shows what the solvers will get.

## Measured circuits: not in the repository

`lowpass-measured` and `stub-measured` are not stored here. They are from the test folder `test/lpf/` and `test/stub/` of [Qucs-RFlayout](https://github.com/thomaslepoix/Qucs-RFlayout), at commit `2bd6528` (lowpass, 28 June 2020) and `3ebbe3c` (stub, 22 July 2020), by its authors (GitHub `thomaslepoix` and the contributors of that project). Licence: GPL-3.0, the text is in [LICENSE](../LICENSE). Their data (the schematic, the measured and simulated `.s2p` files) is not published here, and their KiCad boards have no known origin, so none is published either.

To use them, make a folder of your own with `lowpass-measured/` and `stub-measured/` in it, each with the schematic and `.s2p` files from the upstream commit. Make each board with `rfsolve convert <folder>/stub-measured/stub.sch --to kicad --out <tmp>` and copy it beside its schematic as `stub.kicad_pcb` (and `lpf.kicad_pcb` for the low-pass). Each folder also needs a `circuit.toml`:

```toml
# stub-measured/circuit.toml
title    = "Stub low-pass filter, FR-4"
board    = "stub.kicad_pcb"
band     = "0.5:4"                  # GHz; measured from 1 to 3
measured = "stub_measure.s2p"
source   = "https://github.com/thomaslepoix/Qucs-RFlayout at commit 3ebbe3c"
licence  = "GPL-3.0"
```

```toml
# lowpass-measured/circuit.toml
title    = "Stepped-impedance low-pass filter, FR-4"
board    = "lpf.kicad_pcb"
band     = "0.1:5"                  # GHz
measured = "lpf_measure.s2p"
source   = "https://github.com/thomaslepoix/Qucs-RFlayout at commit 2bd6528"
licence  = "GPL-3.0"
```

Then point `RFSOLVE_MEASURED` at that folder:

- the tests of these circuits read from it, and skip with a message when it is not set;
- `docs/images/make_howto_pictures.py` makes its picture from it;
- run one by hand: `rfsolve run $RFSOLVE_MEASURED/stub-measured --fleet`. Results go to `<board>_results/` in its folder and are not committed.
