# Format test

A layout that is of no use as a circuit. It is made so that the usual mistakes of a translation between programs can be seen. No two sizes are the same, nothing is symmetrical, and mm and mil are mixed.
RO4350B, 0.508 mm (εr 3.66, tan δ 0.0037), copper 35 µm.

| Piece, from port 1 | Width | Length |
| --- | --- | --- |
| line | 1.1 mm | 8 mm |
| **open stub, upwards** | 40 mil | 5 mm |
| line | 1.1 mm | 6 mm |
| **shorted stub, downwards**, via of 0.3 mm at its end | 0.6 mm | 4 mm |
| line | 1.1 mm | 3 mm |
| line to port 2 | 60 mil | 9 mm |

These sizes are the truth; a curve comes second. mom25d and the circuit model of Qucs-S both put the −3 dB point of S21 at 4.35 GHz, and the −20 dB point at 8.43 and 8.50 GHz (28 December 2026,
median \|dS\| 0.10). If the via is lost, the difference is large.

| What you see | The mistake |
| --- | --- |
| the open stub points down, or is nearer to the other port | mirrored |
| a width of 40 or 60 mm, or no line at all | mm and mil mixed up, or mil not known |
| the wide line is at port 1 | ports exchanged |
| no via, or S21 near 0 dB at the low end of the band | via lost |

Before 28 December 2026 this schematic gave a wrong board without a message, because Qucs-RFlayout draws a width in mil as zero.

Made by [`make_basic.py`](../make_basic.py).
