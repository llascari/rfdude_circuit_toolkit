# Parts after the field solver: the plan

Chosen by the maintainer on 2027-01-01 as the first new thing of 0.2.0. **Step 1 is built;** the others are not. Words: [port across a part, co-simulation](../GLOSSARY.md#ports-and-results).

## What was missing in 0.1.0

`rfsolve run` solved a board with R, L and C, in mom25d, EMerge and openEMS. But the values were inside the solution:

- another value meant solving again, minutes each time;
- a part is only an ideal R, L or C with one inductance or loss for its package. A maker's S-parameter file cannot be used (still so);
- switches and banks of parts need a script of their own, as in [`uhf-pin-filter`](../circuits/uhf-pin-filter/README.md).

## The idea, tried

Solve the copper once, with a port across each part. Add the parts afterwards with circuit theory. Tried on 2027-01-01 on [`lc-lowpass`](../circuits/lc-lowpass/README.md): mom25d 0.3.1, quality normal, 40 frequencies from 0.1 to 4 GHz. Compared with the same board solved with the parts in it, by \|dS\| (linear, no unit; the S-parameter that differs most at each frequency):

| | Largest over the band | Median |
| --- | --- | --- |
| As drawn, C1 = 3.6 pF | 0.0015 | 0.0006 |
| C1 = 4.7 pF, the copper not solved again | 0.0014 | 0.0006 |
| For scale: the board with 3.6 against 4.7 pF | 0.33 | 0.032 |

Adding the parts took 1.3 ms for the 40 frequencies. A part of the small difference is the impedance of the port lines: mom25d finds it in another way when a board has ports inside (up to 0.35 ohm apart at 0.1 GHz here).

## What you will be able to do

The first two lines [work now](howto.md#try-other-values-of-the-parts).

```bash
rf-solve my_filter.kicad_pcb                                   # the copper is kept beside the result
rf-solve my_filter.kicad_pcb --part C1=4.7pF                   # at once: the copper is not solved again
rf-solve my_filter.kicad_pcb --part C1=maker_file.s2p --part R3=open
rf-sizes my_filter.kicad_pcb --vary C1=3.3,3.9,4.7pF           # all cases in the browser
rf-tolerances my_filter.kicad_pcb --tolerance C1=5%            # with an estimate of the yield
```

In `circuit.toml` the same will stand under `[parts]` (with step 3, so that a tolerance study takes it too). In the browser a table of the parts: type a value, and the curves follow.

## Steps

1. **mom25d solves the copper with ports, and the parts are added.** A changed value does not solve again; changed copper does. `--part` with a value, `open` or `short`. **Done on 2027-01-01.** The table above is the check; in a metal box, where no port line is fitted, both ways agree within \|dS\| 0.0001. EMerge 3.1.0 with C1 = 4.7 pF in the field has its -3 dB point at 0.994 GHz, mom25d with the part added at 0.993 GHz; median \|dS\| 0.052 (linear, no unit), about as far apart as with the value drawn (0.046).
2. **Parts from files:** `.s1p` and `.s2p`. A maker's file is usually a part in series between two lines; its way to ground is left out, and a line says so.
3. **Values in sweeps and tolerance studies,** together with sizes and the tolerances of the board.
4. **The table of parts in the browser.**
5. **The copper for other programs:** the file with named ports, and a sheet for circuitRF and Qucs-S with the parts around it, as `uhf-pin-filter` has it. Its own script then goes.

## Limits, said when they matter

- Parts with two pads. Transistors and other parts with more pins come later.
- A part feels no field of its neighbours, as in every solver here today.
- Only mom25d keeps the copper. EMerge and openEMS go on solving with the parts in the board, which makes them the independent check.
- The PIN filter needs fewer cells too, which is the [next thing](ideas.md#next-in-this-order) on the list. Until then its script stays.
