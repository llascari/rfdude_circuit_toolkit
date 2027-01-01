# Related repositories

Only public ones. Look here before you write something new.

## Own repositories

| Repository | What is in it | Use here |
| --- | --- | --- |
| [`RFdudeSmithChartV2`](https://github.com/llascari/RFdudeSmithChartV2) | Smith chart program | look at the `.s2p` results; later it can [use the export of this project](ideas.md#translation-as-a-part-of-other-programs) |
| [`spare-computer-fleet`](https://github.com/llascari/spare-computer-fleet) | how to give long calculations to spare Linux computers over SSH: lessons, a setup, and the small command `fleet` | `rfsolve ... --fleet` calls it |

## From others

`Multilayer_SMA2Microstrip` (SMA to microstrip in openEMS, with KiCad boards and `.s2p`), `OpenParEM` (3D finite elements), `EMerge`,
`EMerge-hub` (example models), `Hertzon` (front end for openEMS and EMerge), `openEMS-Project`, `CTB` (circuit toolbox for Octave).

**Chips instead of boards:** for layouts in GDSII with several metal levels, the tools of [V. Mühlhaus](https://github.com/VolkerMuehlhaus) do what `rfsolve` does not. `gds2palace_ihp_sg13g2` (3D finite elements with Palace) and
`gds2openEMS` start from a GDSII file and a layer file, `setupEM` and `gds2sim` are windows for that (GPL-3.0). The process data are in the [IHP Open PDK](https://github.com/IHP-GmbH/IHP-Open-PDK) (Apache-2.0). Not run here; their files were only read.

## Next candidates

Parameter sweeps and tolerance analysis: [plan](sweeps.md). Circuits from the website: [ideas.md](ideas.md).

1. A board of our own, measured with our own analyzer: [not soon](ideas.md#measured-data).
2. The stub geometry captured for `py/`, through `rfsolve from-dxf`.
