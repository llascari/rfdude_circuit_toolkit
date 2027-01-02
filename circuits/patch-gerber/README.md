# Patch antenna with an inset feed, from a Gerber file

**[Report with several solvers (PDF)](report.pdf)**, 2027-01-02, with mom25d 0.3.1 (triangles).

37.23 x 28.69 mm for 2.45 GHz on 1.6 mm FR-4 (εr 4.4, tan δ 0.02), designed and tuned by its author with openEMS. Simulated only: nobody has built or measured it. [The project](https://github.com/Muhad33/openems-patch-antenna).

| Solver | Time | Best match | \|S11\| below −10 dB |
| --- | --- | --- | --- |
| *openEMS 0.37.0, the author* | | *2.451 GHz, −47 dB* | *2.417 to 2.484 GHz* |
| mom25d | 6 s | 2.453 GHz, −23 dB | 2.422 to 2.482 GHz |
| Hertzon, planar | 9 s | 2.460 GHz, −25 dB | 2.433 to 2.490 GHz |
| circuitRF | 39 s | 2.463 GHz, −25 dB | 2.438 to 2.487 GHz |
| openEMS here | 13 min | 2.440 GHz, −22 dB | 2.408 to 2.470 GHz |

- **All five are within 1 %.** mom25d with `--quality fine` gives the same 2.453 GHz.
- The depth of the match says little: the author tuned the feed in the same solver that gives −47 dB. A small shift in impedance makes it −22 dB.
- The two openEMS results differ by 0.4 %: another mesh and version, and the author's ground ends at 60 x 60 mm.
- Compare [`patch-antenna`](../patch-antenna/README.md) with nearly the same patch and another feed.

`patch_openems.s1p` is the author's result. To see it in the plot: `rfsolve run circuits/patch-gerber --solvers mom25d --reference circuits/patch-gerber/patch_openems.s1p`. `rfsolve` calls it "reference data" there; it is not a measurement.

**From the Gerber file to the board:** `gerber_to_dxf.py`, then the two ground pads of the connector (2.5 x 4 mm, beside the feed) were taken out, because the author's result is without them too. According to the author they move the resonance by 0.4 MHz.
Then `rfsolve from-dxf patch_gerber.dxf --er 4.4 --height 1.6 --tand 0.02 --copper 0.035 --port 30,0`. Solved on 2026-12-30.

**Source and licence:** `source/patch_antenna_2g45.GTL` and `patch_openems.s1p` (there `results/s11_final.s1p`) are from commit 7712052, unchanged. MIT, Copyright (c) 2026 Muhad ([text](source/LICENSE)). The DXF and the KiCad board were made from the Gerber file.
