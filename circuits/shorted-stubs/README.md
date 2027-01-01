# Two shorted stubs

Two stubs, half a wave long at about 10 GHz, on opposite sides of a 50 ohm line. A via at the end of each connects it to the ground. RO4350B, 0.508 mm, holes of 0.3 mm.

Made to see what the position of the holes does ([`rfsolve study`](../../rfsolve/README.md#holes-and-random-boards)):

- **All holes shifted together** along the stubs: one stub gets longer and the other shorter. The centre of the −20 dB band stays within a few MHz.
- **Each hole on its own:** nothing cancels. 0.1 mm on one hole moves the centre by about 60 MHz, on both by 120 MHz.
- **The diameter** matters too: a larger hole has less inductance, and the stub acts shorter.

mom25d with the fine mesh: −20 dB from 9.70 to 11.04 GHz, with the normal one 9.67 to 11.02. **openEMS puts it 1.3 % lower:** 9.54 to 10.88 GHz (`normal`, 2026-12-30). Why was not looked into; the holes are the first thing to suspect, since 0.1 mm on both moves it as much. [How well it follows a small move](../../docs/solver-notes.md#traps).

The schematic has named sizes: `Ls` and `Ws`, length and width of the stubs, and `D`, the hole. [`sweep.toml`](sweep.toml) is an example for [`rfsolve sweep`](../../rfsolve/README.md#sweep-the-sizes-of-a-schematic):
0.01 mm more length moves the centre of the −20 dB band down by about 12 MHz (mom25d, fast mesh).

Made by [`make_basic.py`](../make_basic.py).
