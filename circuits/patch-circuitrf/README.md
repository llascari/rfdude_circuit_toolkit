# Patch antenna from a circuitRF layout

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

A patch for 5.8 GHz with an inset feed on 0.762 mm RO4350B (εr 3.66, tan δ 0.0037), 16.9 x 18.3 mm with its feed. It is an example that comes with circuitRF. Nobody measured it, as far as its page says.

**What it is good for:** an [origin file](../README.md#origin-files-one-for-each-open-format) of circuitRF's layout format that nobody here drew, with a value to judge the result by.

| | Best match | \|S11\| below −10 dB |
| --- | --- | --- |
| *its author designed it for* | *5.8 GHz* | |
| mom25d, 201 points, 11 s | 5.800 GHz, −21.5 dB | 5.752 to 5.845 GHz |

The three zeros behind 5.8 are partly luck: the points are 5 MHz apart, and a method like this is not that exact. 5.8 GHz is what the patch was designed for, not a published or measured result. The [report](report.pdf) has three more solvers.

```bash
rfsolve examples patch-circuitrf --solve                                                    # the board against its origin file, and the value
rfsolve from-circuitrf source/patch/layout/patch.clay --out patch.kicad_pcb                 # how the board was made
```

**Source and licence:** `source/` is a part of `examples/Patch Antenna` of [circuitRF](https://github.com/potatobeanradio/circuitRF) 1.11.10, unchanged. MIT, Copyright (c) 2026 potatobeanradio ([text](source/LICENSE)). The KiCad board was made from it.
