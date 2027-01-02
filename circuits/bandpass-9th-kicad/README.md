# LC band-pass of ninth order from KiCad files

Eighteen chip inductors and capacitors between two connectors, about 240 to 1100 MHz, on a KiCad board. Drawn by its author in KiCad 7, with a SPICE deck of the same filter. We know of no measurement.

**What it is good for:** a second [origin file](../README.md#origin-files-one-for-each-open-format) for KiCad schematics and boards, saved by KiCad's own editors. The schematic, the board and the deck can be checked against each other.

| Question | Answer, 2026-12-31 |
| --- | --- |
| Has the board the connections of the schematic? | yes: KiCad's own comparison finds no difference that matters (it does name changed descriptions, and a voltage source that exists for the simulation only) |
| Have the parts the same values in both? | yes, all 20 |
| Does circuit theory give the same curve for the schematic and for the author's deck? | yes: largest \|dS\| 3e-15 |
| Is the board that we solve the author's? | yes: all copper of the top layer, the vias and the stackup are the same; only two ports were added |

With ideal parts the filter goes from 0.245 to 1.117 GHz at −3 dB and has −20 dB at 0.227 and 1.177 GHz.

```bash
rfsolve examples bandpass-9th-kicad --truth
```

- **The board is another filter than the schematic.** mom25d 0.3.1 (2027-01-01, 0.1 to 1.5 GHz, 201 points) has \|S21\| at most −6.5 dB, of which 6 dB are R1 and R2, and it is 3 dB below that at 0.198 GHz and, after a dip at 0.40 to 0.52 GHz, at 0.555 GHz: half the upper edge of ideal parts. Tracks of several millimetres lie in series with each part, and no value was changed for them. The finer mesh moves these points by 0.001 GHz or less (largest \|dS\| 0.029, linear, no unit). No other solver and no measurement has confirmed it.
- **It takes 1.5 to 2 minutes** (7125 unknowns, normal, 8 threads). With `--mesh grid` it would be 478,000 unknowns, because of the slanted tracks 0.25 mm wide, and `rfsolve run` refuses that without `--large`.
- **mom25d leaves out a little copper here** and says so: the ground pads of the connectors reach into the line that it puts behind each port.
- **R1 and R2 are the source and the load** of the author's simulation, 50 Ω each, and they are on the board, in series with the connectors. A result of the board holds them; the comparison with the deck leaves them out.
- **What was changed for the solvers** in `bandpass_filter.kicad_pcb`: a port P1 in the pad of J3 and P2 in the pad of J1, near its outer edge, because a port must be at the end of a line; and the value of R1 and R2 is written `50`, not `r=50`.

**Source and licence:** `source/` holds the KiCad files and the SPICE deck from commit 24a7e95 of [bandpass_filter](https://github.com/savagesmc/bandpass_filter), unchanged but for one thing (2027-01-01): the two entries for the 3D model of a connector name only the file, no longer the folder on the author's computer. GPL-3.0 ([text](source/LICENSE)).
