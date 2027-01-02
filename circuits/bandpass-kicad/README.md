# LC band-pass from KiCad files

Three resonators of six chip parts (0402 and 0603) for 902 to 928 MHz, between two SMA connectors, on 0.8 mm FR-4, 40 x 24 mm. A student project, simulated only: the board was not built when we took it (December 2026).

**What it is good for:** [origin files](../README.md#origin-files-one-for-each-open-format) for KiCad schematics and KiCad boards that nobody here made. The two can be checked against each other, and the schematic against a published curve.

| Question | Answer, 2026-12-31 |
| --- | --- |
| Has the board the connections of the schematic? | yes: KiCad's own comparison finds no difference |
| Have the parts the same values in both? | yes, all six |
| Does circuit theory with ideal parts give the author's ideal curve? | yes: largest \|dS\| 7e-13, 0.2 to 2.2 GHz |
| Is the board that we solve the author's? | yes: copper, ports and vias are the same; only the stackup was added |

```bash
rfsolve examples bandpass-kicad --truth
```

- **By hand or by program?** The author made the KiCad files with a script of their own and KiCad, not by drawing. They are independent of `rfsolve`, which is what counts here, but not an example of how people draw.
- **The stackup is typed in here.** The author's file has none, and names 0.8 mm, 35 µm copper and an assumed εr of 4.3 beside it. So the board here has 0.73 mm of εr 4.3 between its copper layers. tan δ 0.02 is our assumption.
- **The schematic's curve is not the board's.** With ideal parts the filter goes from 0.863 to 1.453 GHz at −3 dB. The author's own model with estimated parasitics gives 0.728 to 1.043 GHz: the values of the parts allow for the pads and lines.
- **With the copper of the board** mom25d 0.3.1 has the −3 dB edges of \|S21\| at 0.650 and 0.982 GHz and −0.5 dB at best (2027-01-01, 0.3 to 2 GHz, 201 points, 73 s). The author's model with parasitics has 0.728 and 1.043 GHz. So 902 to 928 MHz lie in the pass band in both. The finer mesh changes nothing (largest \|dS\| 0.004, linear, no unit). No measurement.
- **The 3D solvers have not finished on this board** (normal quality, 0.3 to 2 GHz, 2026-12-31): openEMS was stopped after an hour, and EMerge refused the geometry (`Domain with tag 51 has multiple geometries`).
- `rfsolve` cannot read a KiCad schematic. The check uses the netlist that KiCad writes.

**Source and licence:** `source/` holds `rf915.kicad_sch`, `rf915.kicad_pcb`, `rf915.kicad_pro` and `ideal.s2p` from commit 6562019 of [915-MHz-RF-Bandpass-Filter](https://github.com/plansf/915-MHz-RF-Bandpass-Filter), unchanged. MIT, Copyright (c) 2026 plansf ([text](source/LICENSE)). Its author says that footprints derived from KiCad and data of the vendors keep their own sources.
