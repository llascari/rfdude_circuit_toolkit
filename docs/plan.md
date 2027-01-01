# Plan: translate designs between RF programs

The design, and what was decided. What came out is in the [results](translation-results.md), what is left in the [ideas](ideas.md). It comes from a review on 2026-12-28.

**Goal.** One design, drawn once, in every program that can hold it. A command translates many files at a time, and a window offers the same with checkboxes.
Later, the same machine makes parameter sweeps and tolerance analyses.

## What works today

Layouts go with [`rfsolve convert`](../rfsolve/README.md#translate-layouts-into-other-programs) in one step, schematics too.

| From | KiCad board | KiCad schematic | Qucs-S | LTspice | circuitRF | Sonnet | Hertzon | DXF | Genesys |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Genesys | yes | yes | yes | yes | schematic, layout | yes | yes | yes | schematic |
| Sonnet `.sonx` | yes | proposal | proposal | proposal | layout, proposal | | yes | yes | proposal |
| KiCad board | | proposal | proposal | proposal | layout, proposal | yes | yes | yes | proposal |
| circuitRF layout | yes | proposal | proposal | proposal | proposal | yes | yes | yes | proposal |
| circuitRF schematic | - | yes | yes | yes | schematic | - | - | - | schematic |
| Qucs-S | yes: lines and vias; other parts are refused | yes | yes | yes | schematic, layout | yes | yes | yes | schematic |
| DXF | yes, stackup and ports typed | proposal | proposal | proposal | layout, proposal | yes | yes | | proposal |

What each format can hold: `rfsolve formats`. `-` is not built. *proposal*: a schematic that is [recognized in the copper](#from-a-layout-to-a-schematic), or a refusal that says why.

## Top-level design

```
 files ──► readers ──►  Layout  and/or  Schematic  ──► writers ──► files
                         │  (one Circuit, in memory)      ▲
                         │                                │
                         ├──► changes: a value, etching ──┘      later: sweeps, tolerances
                         └──► prepared board ──► solvers ──► compare      as today

 format table ──► command line, window, refusals, the table in the documents
 messages     ──► report of the batch
```

| Piece | What it is |
| --- | --- |
| **Layout** | copper for each layer, stackup with roughness, ports with impedance, vias, R L C, metal box. In mm, y up |
| **Schematic** | parts with nets and positions, ports, substrates, and every value as formula *and* number. In SI units |
| **Circuit** | a name, a layout or a schematic or both, variables, band, stored results, where it came from |
| **Reader, writer** | one file for each format. `read(file)` gives circuits and messages; `write(circuit, folder)` gives files and messages |
| **Format table** | for each format: what it can hold, its options, and the programs that it needs |
| **Message** | a short fixed code, a level, the text, and the part it is about: *exact*, *approximated*, *lost*, *refused* |

Rules of the design:

1. **Nothing is lost without a message.** What the target cannot hold is known from the table before the writer starts.
2. Formats never import each other, and never a solver. Only the command line prints.
3. Layouts can hold several signal layers from the start. Writers and solvers may refuse the second one.
4. The records live in memory. The form that people edit stays a KiCad board or a schematic, with `circuit.toml` beside it. The one file format of our own is the [neutral netlist](rfnet.md), for other programs (since 2026-12-29).
5. KiCad's Python module stays inside the KiCad reader and writer, because KiCad 11 drops it.
6. One repository and one program, `rfsolve`. Translating must work without the solvers installed.

### From a layout to a schematic

A layout does not say which lines, tees and gaps the designer meant, so the result is a proposal to check. It is made from the [standard elements](../GLOSSARY.md#board-and-materials) in the copper; [how it is used](../rfsolve/README.md#a-schematic-from-a-layout), [how it came about and how close it is](translation-results.md#from-a-layout-to-a-schematic).

## The command, the job file and the window

```
rfsolve convert FILES or FOLDERS --to kicad,qucs,sonnet,dxf --out converted [--list]
rfsolve convert filters.toml          # the same, from a saved job
rfsolve formats                       # what can become what, and what is lost
```

Built with phase 3 for layouts; `qucs` and other schematics follow with phase 5. The window is built with phase 4.

The job file keeps the answers, so that a second run does not ask again:

```toml
inputs = ["genesys/**/*.wsg", "dxf/*.dxf"]

[convert]
to  = ["kicad", "qucs", "sonnet"]
out = "converted"

[[answer]]                       # what the files themselves do not say
files  = "dxf/*.dxf"
er     = 3.6
height = "0.254 mm"              # a length needs its unit
tand   = 0.0015
```

- **The report** has a line for each file and format: ok, with losses, waiting for an answer, refused, failed. The same message on 300 files is one line with a count.
- **One bad file never stops the rest.** Each input runs in its own process with a time limit. Running the command again goes on where it stopped, and never replaces a file that was edited by hand.
- **The window** edits the job file, runs the same command and shows it. It has no translation of its own. A format that no input can give is grey, with the reason. It is made with
  Tk, which is installed already and can be tested without a display.
- The commands `from-...` and `to-...` go on working until `convert` has replaced them.

### Pictures, to see gross mistakes at a glance

Asked for by the maintainer on 2026-12-28. `convert` makes them, so they are there with and without the window:

- **One PNG for each design**: the source on the left, each translated file on the right, at the same scale, with ports, vias and parts named. For layouts also the two outlines
  on top of each other, with the difference in red.
- **One overview PNG for a batch**: a small picture of every design with its state, so that a wrong one among a hundred stands out. `--show` opens it in the picture viewer.
- **The picture is drawn from the file that was written**, never from our records in memory. Otherwise it would look right when the file is wrong.
- Layouts: `rfsolve check` draws them already. Schematics: Qucs-S and KiCad make an SVG without a window, which becomes the PNG (Qucs-S and a KiCad board
  tried on 2026-12-28). The PNG that Qucs-S makes itself has black text on black.
  Without such a program, or for circuitRF, a plain drawing of parts and wires from the file read back. Genesys cannot draw without its window, so its side is always this plain drawing.
- The window shows the same PNG when a line of the report is selected. It is a picture to look at, not an editor.
- A picture finds a missing or mirrored part. It does not replace the checks [below](#when-is-a-format-supported).

### Ready to share

Sharing the program is no phase of its own, but it sets some rules from the start:

- Translating installs in one step, without the solvers (3.4 GB), the lab computers or a Dropbox folder. A missing program turns off its formats, with the reason.
- The first start offers the core examples, so that a new user sees a result before opening a file of their own.
- Messages say what to do, in the words of an RF engineer. No Python error reaches the user.
- **Before anything is made public:** the terms of Genesys and Sonnet on their file formats, the licences of all parts, and a check for private data.

## Core examples

A small set that every reader and writer is tested with. They stay in [`circuits/`](../circuits/README.md); the other circuits remain as solver tests.

| Example | Why | Formats | Right answer |
| --- | --- | --- | --- |
| **First:** [`open-stub`](../circuits/open-stub/README.md) | the simplest; also the tutorial | all; Genesys when we can write it | theory, solvers |
| [`coupled-line-filter`](../circuits/coupled-line-filter/README.md) | coupled lines and steps; exists as a workspace that Genesys saved | all but circuitRF, which draws the steps in another way | solvers |
| [`diplexer-kband`](../circuits/diplexer-kband/README.md) | three ports, narrow gaps, metal box, roughness | all layout formats | none |
| [`format-test`](../circuits/format-test/README.md) | made to show mistakes: unequal ports and stubs, one via, mm and mil; one named length with phase 5 | all; Genesys when we can write it | list of its sizes; theory for the shorted stub |
| **Later:** [`filter-29ghz`](../circuits/filter-29ghz/README.md) with named sizes | coupled gap and variables; first circuit for sweeps | all | none |
| `rlc-ladder`, new | R, L, C in different units, one as a formula | schematics and boards; Sonnet must refuse it | exact circuit theory |
| `two-dielectric-line`, new | two dielectrics under one line | layouts; Qucs-S must refuse it | planar and 3D solver |

- Each example has **one master file** that people edit. Its list of sizes is the truth; a curve comes second.
- **Native** files were saved by the program itself. Only they prove a reader: our reader and our writer can share a mistake. **Generated** files are made by `convert` and are not in Git.
- **Native files come from what exists already**, not from new hand work ([sources](#where-native-files-come-from)).
- Git takes `.wsg` and `.sonx` files only from the example folders, after a check for licence identifiers, user names and home folder paths.
- A table of example and format in `circuits/README.md` is made by a command. Each empty cell says why: *not yet*, or *not possible*.

### Where native files come from

Looked up on 2026-12-28. The maintainer wants very little hand work, so nobody draws anything anew.

| Format | Source | In Git? |
| --- | --- | --- |
| Sonnet | [latentred](https://github.com/azonenberg/latentred) (`.sonx`) and [starshipraider](https://github.com/azonenberg/starshipraider) (`.son`), both BSD-3-Clause. Not opened yet: the names suggest boards with several layers, which would test a refusal; `.son` is not read today | a few, after [review](outside-material.md) |
| Sonnet | the `.sonx` files of our own circuits, opened and solved by Sonnet with a script | after a check for private data and review |
| Genesys | the maintainer's own workspaces: the coupled-line filter that Genesys saved, the K-band diplexer | after [review](outside-material.md); opened only when the maintainer names the file |
| circuitRF | its own examples, MIT licence for the program; check that it covers them | a few, after review |
| KiCad, Qucs-S, DXF | our circuits, and public projects with a licence | ours yes; others after review |

Of public Genesys workspaces only one was found on GitHub, without a licence: it is not used.

## When is a format "supported"?

Until all rows hold that apply, it is called **experimental**. The limits are a first proposal.

| Level | Check | Limit |
| --- | --- | --- |
| 1 File | the other program opens it | no error |
| 2 Copper | edges, ports, stackup, box against the master | 1 µm, or the stated step of the grid |
| 3 Connections | netlist made by the other program; values | the same; 1e-6 |
| 4 Circuit result | same schematic in both programs | median \|dS\| below 0.02 for lines and R L C. For tees, bends and crosses: within the known difference of the models |
| 5 Field result | the same solver on both boards | \|dS\| below 0.02 |
| always | what cannot be translated | refused or named |

## Phases

Each phase ends with its check. The present commands and tests work after every step.

| Phase | Work | Done when |
| --- | --- | --- |
| **0 Repair** | Translations that changed the circuit silently. Faults that end a whole workspace. Exit status. Tests that pass without checking. Git rules for private files. Statements that contradict each other. One list of later work | the shorted stub is translated or refused; a missing program shows as "skipped"; files that could hold a private design cannot be committed by accident |
| **1 Examples** | The first four core examples; private-data check; native files from existing work and public sources | each reader passes levels 1 to 3 on at least one native file |
| **2 The middle** | `Layout`, messages, format table; code in a package with one direction of imports; DXF and circuitRF layout as outputs | Sonnet to DXF works without KiCad; the examples give the same boards as before |
| **3 Batch** | `convert` for many files, job file, report, pictures | all examples to all formats with the expected messages; a mirrored outline and a missing via, made on purpose, are seen in the pictures; then about 20 files that the maintainer picks |
| **4 Window** | Tk window over `convert`, with the pictures; one-step install without solvers | somebody who does not know the project installs it on a clean computer and converts an example without help |
| **5 Schematics** | `Schematic`; Qucs-S and circuitRF schematics as input; then Genesys as output | the core examples go between Genesys, Qucs-S and circuitRF at level 4 |
| **6 Later** | [sweeps and tolerance analysis](sweeps.md), stripline and two layers, ngspice and Xyce for circuits without lines | the maintainer picks one at a time |

**Hand work for the maintainer:** none in phases 0 to 2. Then one look at a prepared list of files that may go into Git, a choice of about 20 files for the first real batch, and in phase 5
opening a few workspaces that we wrote in Genesys, all in one go. Anything else is done by script or left out.

What came out of each phase, with numbers: [results](translation-results.md).

## Rules that keep it on the rails

1. One phase at a time; one feature and at most one repair in progress.
2. A new format or feature needs a task that the maintainer names, a row in the format table and an example.
3. "Supported" is said only from the table above.
4. Two sessions without a new check that passes: stop, write down why, and ask.
5. Solver research and version trials rest until phase 4, except where a translation needs them.
6. Files from real work never go into Git, tests, shared documents or a chat. An agent opens only the files that the maintainer names, and nothing from elsewhere enters the repository
   before the maintainer's [review](outside-material.md).
7. Later work goes into [`ideas.md`](ideas.md) only. A decision that is hard to undo gets a dated line below.

## Decisions for the maintainer

None is open.

**Decided**

- 2026-12-28: phase 0 may start; after it, phases 1 and 2.
- 2026-12-28: a layout may become a schematic, to model an existing board with circuit elements. It was ruled out before.
- 2026-12-28: the designs with numbers in [`genesys-format.md`](genesys-format.md) are the maintainer's own and stay; agreed again on 2027-01-01. (Was question 1.)
- 2026-12-28: very little hand work for the maintainer. Native files come from existing work and public sources.
- 2026-12-28: public sources are fine if their licence allows it. The maintainer [reviews](outside-material.md) everything before it goes in.
- 2026-12-29: questions 2, 3, 4, 6 and 7 were not answered one by one, but settled by the work, as recommended: the order of the phases; solver research beside it; the first examples; a file that would become another circuit is refused, and an option allows it by name; a Genesys schematic and its layout are both translated as they are.
- 2027-01-01: question 5, native files enter Git only after the maintainer's [review](outside-material.md). Question 8, Linux first; on Windows and macOS the translator works [by command](install.md#5-windows).
