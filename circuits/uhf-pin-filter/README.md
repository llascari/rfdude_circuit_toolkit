# UHF band-pass filter tuned by PIN diodes

Two coupled quarter-wave resonators, 50 mm long and shorted at one end. At the open end of each one, eight PIN diodes switch capacitors of 0.2 to 30 pF to ground, so a number from 0 to 255 sets the frequency. Two inductors of 22 nH couple the signal in and out. 0.762 mm board, εr 3.66. L. Lascari drew it in Genesys in October 2024 as "a starting point to explore": the bias networks are missing, and it was never built.

**What it is good for:** equations that switch parts, and an example of a [co-simulation](../../GLOSSARY.md#ports-and-results): the copper is solved once, with a [port across each part](../../GLOSSARY.md#ports-and-results), and a circuit simulator does the rest. One solution of about 3 minutes serves all settings of both banks.

![](picture.png)

## Use it in circuitRF

Open `source/` as a workspace.

| Cell | What it is |
| --- | --- |
| `uhf_pin_filter` | the schematic, with circuit models for all lines, drawn as in Genesys |
| `uhf_pin_filter_cosim` | the same parts around the solved board, `em/board.s36p` |
| `chip_cap`, `pin_diode` | the capacitor as a series R, L and C; the diode as R and L in series, with a capacitance across the switched part |

- **`tr1` in the block BANK sets the bank**, 0 to 255. `tr2` follows it; give it a number of its own to tune the resonators apart.
- **DECODE1 and DECODE2 hold the equations.** Bit b of the number n is `floor(n/2^b) - 2*floor(n/2^(b+1))`, and `if(bit==1, pin_ron, pin_roff)` is the resistance of the diode. circuitRF 1.11.10 has no `mod`.
- **BANKSWEEP** runs eight settings from 4 to 255.
- **PARTS** has the values of the diodes (0.9 Ω on, 10 kΩ and 0.25 pF off, 0.05 Ω and 0.45 nH package), capacitors (0.1 Ω, 0.4 nH) and inductors (1.5 Ω).

## Results

Peak of \|S21\|, its frequency and the −3 dB points from the peak, both banks alike, 2026-12-31:

| Bank | Circuit models | Co-simulation, mom25d |
| --- | --- | --- |
| 4 | −4.1 dB at 592 MHz (556 to 628) | −4.0 dB at 583 MHz (549 to 617) |
| 7 | −3.5 dB at 559 MHz (528 to 598) | −3.5 dB at 550 MHz (520 to 585) |
| 13 | −3.3 dB at 493 MHz (467 to 533) | −3.3 dB at 487 MHz (459 to 520) |
| 24 | −3.3 dB at 421 MHz (399 to 458) | −3.3 dB at 415 MHz (392 to 446) |
| 43 | −3.4 dB at 340 MHz (322 to 370) | −3.5 dB at 334 MHz (316 to 360) |
| 78 | −4.2 dB at 268 MHz (256 to 293) | −4.4 dB at 265 MHz (252 to 286) |
| 141 | −6.1 dB at 202 MHz (191 to 217) | −6.6 dB at 199 MHz (188 to 212) |
| 255 | −4.2 dB at 157 MHz (150 to 172) | −4.7 dB at 154 MHz (148 to 169) |

**How far to trust it.** Nothing here was measured.

- **The design note shows a tuning range that is too high.** By a slip of units its diodes had no capacitance. Its curves are [not repeated here](../../docs/commercial-programs.md). A quick test checks three settings of both cells against the table above.
- **The mesh:** cells of 1.2 mm in place of 2.5 mm move the −3 dB points by 1 MHz or less.
- **The parasitics are not data of a part.** R and L of the capacitors and the loss of the inductors are reasonable values, chosen so that the circuit loses about as much as the design did. Put in those of your parts.

## The board

`uhf_pin_filter.kicad_pcb` is the layout from Genesys. Each diode is a resistor of 1 Ω on it, so the board as it is means **setting 255** with ideal parts; take a resistor away and its capacitor is off. `rfsolve run` with mom25d takes about 4 minutes (8 threads, since it has triangles: 2027-01-01) and peaks at −4.1 dB at 154 MHz, with ideal diodes of 1 Ω. On 2026-12-31 openEMS did not finish in 60 minutes, and EMerge needed more than 48 GB. `solve_ports.py` takes about 3 minutes, with a mesh made for this board, and makes `board.s36p`:

```bash
~/.local/share/rfsolve/main/bin/python circuits/uhf-pin-filter/solve_ports.py
```

**Source and licence:** the schematic and the board come from the Genesys workspace of the [design note](https://www.rfdude.com/s/RFDUDE_quick_UHF_filter_20241028a.pdf) of 2024-10-28, by L. Lascari, translated by `rfsolve`; the equations were put back afterwards. GPL-3.0, as this repository. This is why it is no [origin file](../README.md#origin-files-one-for-each-open-format) of circuitRF: circuitRF did not save it.
