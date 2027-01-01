# Patch antenna with an inset feed

For 5.8 GHz on 0.508 mm RO4350B. The feed enters the patch by a third of its length, where its impedance is lower, so it needs no quarter-wave line. Compare [`patch-antenna`](../patch-antenna/README.md).

mom25d: best match at 5.79 GHz, S11 -13 dB. The sizes are from formulas and untuned on purpose: move the depth of the feed (`depth` in the script) and see how the match changes.

Made by [`make_parts.py`](../make_parts.py). Solved with mom25d (`rfsolve run circuits/patch-inset --solvers mom25d`) on 2026-12-29; the other solvers follow.
