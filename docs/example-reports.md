# Example reports: what you get

One command solves a board with several field solvers and writes a report. These are real ones, to look at before you install anything. Each is a PDF of three or four pages: how close the solvers come to the values of others and to each other, the curves, the schematic, the copper, and how each one was solved, with every warning and failure.

[![The first page of a report](images/example-report.png)](../circuits/lowpass-sheen/report.pdf)

| Report | What it shows | Drawn in | Distance from the values of others |
| --- | --- | --- | --- |
| [Low-pass filter, 5.6 GHz](../circuits/lowpass-sheen/report.pdf) | a filter from a paper of 1990 that many solvers are tried on; four solvers | DXF | −1.6 to +0.4 %, published |
| [K-band diplexer](../circuits/diplexer-kband/report.pdf) | three ports, in its metal box; the schematic with a close-up | DXF, and a circuitRF schematic | none; the two solvers agree within 1.9 % at the 3 dB edges |
| [Patch antenna, 5.8 GHz](../circuits/patch-circuitrf/report.pdf) | one port; an example that comes with circuitRF | circuitRF | −0.3 to +0.4 % from the 5.8 GHz that it was designed for; no result of others |
| [Patch antenna, 2.45 GHz](../circuits/patch-gerber/report.pdf) | a board that exists only as Gerber | Gerber | −0.5 to +0.6 %, published |
| [Low-pass filter on FR-4, 2.8 GHz](../circuits/lowpass-gerber/report.pdf) | a student team built and measured it; four solvers | Gerber | −0.9 to +1.5 %, **measured** |
| [Low-pass filter on FR-4, 1.4 GHz](../circuits/README.md#measured-circuits-not-in-the-repository) | the solvers agree within 0.5 % and are still 3 % from the measurement; the circuit model fails above the pass band; one solver ran out of memory | Qucs-S | +0.8 to +3.6 %, **measured** |
| [Stub low-pass on FR-4, 1.9 GHz](../circuits/README.md#measured-circuits-not-in-the-repository) | the solvers agree within 1.6 % and are all 6 to 8 % from the measurement; a lower εr of the board would explain it, not verified; two solvers ran out of time | Qucs-S | −8.4 to −5.8 %, **measured** |
| [Stub low-pass, 2 GHz](../circuits/lowpass-circuitrf/report.pdf) | an ideal filter from theory, and what the real junctions make of it; one solver ran out of time | circuitRF | −4.5 to +1.1 %, theory |
| [Stub low-pass, 2.2 GHz](../circuits/lowpass-gds/report.pdf) | a layout from the chip world; two solvers finished, one failed and one ran out of time | GDSII | none; the two agree within 0.8 % |
| [Open stub, 2.45 GHz](../circuits/open-stub/report.pdf) | the simplest one: four solvers and the circuit model of Qucs-S | Qucs-S | none; the solvers agree within 0.9 % |

The two rows that link to *measured circuits* cannot be made again from this repository alone: their boards are not in it.

Published values are often calculated too, so they are no proof. The page of each circuit says where its values come from.

**Make one yourself** ([install](install.md) first):

```bash
rfsolve run circuits/open-stub --solvers mom25d        # half a minute; the report is in the results folder
```

Without the solvers, `demos/showcase.sh` shows [the translators](../demos/README.md). [What the report holds](../rfsolve/README.md#start-your-own-board-in-four-steps).

**For whoever renews them:** only when a result changes, because Git keeps every old PDF. Solve from a clean commit, with open solvers only, look at each page, and copy `report.pdf` into the circuit's folder.
