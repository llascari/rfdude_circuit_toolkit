---
name: solver-comparison
description: "Use when comparing field solvers with each other, with a measurement or with published results, when adding a solver or changing its mesh, ports or materials, and before writing that a result is right, converged or better."
---

# Solver comparison

Generic counterpart: `measurement-performance` in the maintainer's [general skills](../../../AGENTS.md#skills), if you have them. Words: [`GLOSSARY.md`](../../../GLOSSARY.md). What we know so far: [`docs/solver-notes.md`](../../../docs/solver-notes.md).
Read that first; do not repeat an experiment that is recorded there.

## 1. Same problem for all

- Every solver gets the same prepared board (`rfsolve run`), band and reference plane. Do not draw a board again for one solver.
- Compare like with like: open board with open board, metal box with metal box, rough copper with rough copper. Name every difference that remains.
- Ground and metal cover get the conductor data of the real metal, never lossless, wherever the solver allows it. If it does not, say so.
- Turn on what a careful user would: cells that follow the copper edges, and an adaptive frequency sweep.
- RMS roughness goes in as the data sheet gives it. Check a new solver's own definition.

## 2. Is each result sound by itself?

- `power` above 1.02: not physical, do not use it. Far below 1: find out where the power goes.
- Mesh: solve once more with a finer one. The change is the least uncertainty you may claim. A solver's own "converged" or "not converged" is a hint, not proof.
- Frequencies: few solved points can step over a narrow passband. Look at the points, not only at the curve.
- Ports: with a bad calibration or port line, do not trust the phase.
- Box resonances: real only in the metal box.
- Read the warnings in `summary.txt`. Report failures too, with the memory and time they took.

## 3. Compare

- Give the band edges, the best value and \|dS\| with its baseline solver. A \|dS\| from phase alone matters less for a filter: look at magnitudes as well.
- Agreement of two planar solvers does not test what they both assume. Use another method (3D), a measurement or an exact solution before you write "right".
- With a measurement: magnitude only, unless the calibration planes are known. If all solvers miss it in the same way, suspect the material data.
- Do not adjust a solver until it matches another. Fix a cause that you can name and test, and check it on a second circuit.
- Change one thing at a time, and keep the first failure.

## 4. Record

- Solve time with the threads and memory it had; `lab-a`, never a real computer name.
- The finding, with numbers and circuit, in `docs/solver-notes.md`. The circuit's own table in its README.
- Say what was compared with what, and what was not tested. Correct an older statement that is now wrong, in every document that has it.
- **Results of commercial programs (Sonnet, Genesys, Momentum, LTspice) never go into this repository**, no number and no difference, also not in commit messages; and no open solver is tuned with them ([why](../../../docs/commercial-programs.md)). They go to the artifact folder. Results that somebody else published are cited with their source.
- `rfsolve keep` for the results behind the numbers.
