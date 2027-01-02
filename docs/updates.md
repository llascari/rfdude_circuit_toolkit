# Keeping up with the solvers

**The rule** (the maintainer, 2026-12-31): results name the versions that made them, no computer is downgraded because it updated itself, and new releases are tried as they come, so that we keep moving forward.

## What this means

- **Every result names its versions:** the end of `summary.txt`, `summary.json`, the plot, the report, `study` and `sweep`. The computer that solves writes them down, not the one that asks.
- **[`install.sh`](../rfsolve/install.sh) holds the versions that were tested last.** A new installation gets these. A newer circuitRF, EMerge or Hertzon that is there already stays. An older circuitRF or Hertzon is updated after a question, or with `--yes`; without a terminal it stays.
- **Lab computers can differ.** In one comparison that is no fault if it is written down. For small differences, such as tolerances, use one version: `study` and `sweep` warn if the cases were solved with several.
- **Old numbers in documents stay as they are**, with the version that made them. They are not solved again for each release.

## Try new releases

```bash
rfsolve versions               # tested, here, newest
rfsolve trial --look           # only what is newer
rfsolve trial                  # try all of them
rfsolve trial circuitRF        # only one
fleet run --on lab-a --minutes 150 -- rfsolve/rfsolve trial      # on a lab computer
```

`rfsolve trial` needs a copy of the repository. It installs the new release **beside** the one that is here and changes nothing that is installed. It solves seven circuits with both (`line-50ohm`, `impedance-step`, `open-stub`, `patch-gerber`, `lowpass-sheen`, and with vias `shorted-stubs` and `attenuator-10db`) and gives one of three answers:

| Answer | It means | Then |
| --- | --- | --- |
| **good** | every \|dS\| is at most 0.005, and each value of others is within its limit, or no further away than with the version before (to 0.05 % in frequency). The report lists those that both versions miss | `rfsolve trial NAME --take`, a line in the table below, commit, and `rfsolve/install.sh --yes` on each computer |
| **LOOK** | it works, but gives other numbers, or is further from the values of others | Read its release notes: a new default may need a line in our front end. Compare it with **another solver** too, phase included. Take it if it is no further from the values of others; say in the table what changed, and correct what we write about that solver |
| **BROKEN** | it does not install, or fails where the one before worked | Stay. Repair our side, or tell the author |

A release is solved once on each computer; after that the answer is remembered, and `--again` repeats it. It ends with an error unless all are good, so a nightly job shows it every morning until somebody has decided.

**Not tried by it:** openEMS, KiCad and Qucs-S, which come with the computer, and Qucs-RFlayout, which draws boards. Their versions are in the results too. Boards in a metal box are not among the seven circuits. Name others with `--circuits` when the release notes speak of something that these do not have.

**One release beside the other by hand:** `CIRCUITRF=<program> rfsolve run ...` and `HERTZON_HOME=<folder> rfsolve run ...` take another copy for one run.

## A private copy, for the day when something is gone

Projects disappear, rewrite their history, or cannot be reached. [`mirror.sh`](../rfsolve/extra/mirror.sh) keeps a copy of all that `install.sh` fetches, and of the sources of the programs that come as finished files:

```bash
rfsolve/extra/mirror.sh ~/mirror                          # make or renew it: 2.6 GB, a few minutes
RFSOLVE_MIRROR=~/mirror rfsolve/install.sh                # install from it, without the internet
```

- **Two copies on the whole network are enough**, on computers that stay in one place, renewed every night. To use one from another computer, copy the folder there first.
- **It never deletes.** A commit that was in it once stays, also when its authors rewrite their history. The versions in `install.sh` are fetched by their whole number.
- **What it holds:** 18 Git repositories, the release files of circuitRF and Hertzon, the Python packages for the Python of the computer that made it, Python 3.13, and Qucs-RFlayout as built.
- **What it does not hold:** KiCad, Qucs-S and Nix, which come with the system, and issues or discussions on GitHub. openEMS is there as source only.
- **For one computer without the internet, or a USB drive,** [`offline.py`](install.md#without-the-internet) is the easier way: smaller, with its own Python, and made on any computer. This copy here also keeps the sources and their history.
- **It is private.** Each program has a licence of its own; read them before you give the copy to others.

Tried on 2026-12-31: with the network cut off and an empty home folder, all solvers but openEMS were installed in 42 s and a board was solved. Qucs-RFlayout was on that computer already, so its way is not proven, and Hertzon was not tried.

## Moved

| Date | Program | Check | Largest \|dS\| |
| --- | --- | --- | --- |
| 2026-12-28 | circuitRF 1.11.7 to 1.11.8 | open-stub, impedance-step; five circuits with its line models | 0 |
| 2026-12-28 | Hertzon 0.4.29 to 0.4.30, now fixed | open-stub, impedance-step, line-50ohm; planar solver only, not its FEM |
| 2026-12-31 | circuitRF 1.11.8 to 1.11.10 | `rfsolve trial`, the first five circuits: good | 0.0000 |
| 2026-12-31 | Hertzon 0.4.30 to 0.5.7 | the same five. First LOOK, 0.28: a new option for the board, which our project files did not set. With "Infinite" it is good ([more](solver-notes.md#hertzon)) | 0.0037 |
| 2026-12-31 | mom25d 0.2.0 (2a9d8aa) to 0.3.0 (f08d488) | the seven and seven more. LOOK: line impedance, copper loss and vias were changed by its authors, and the largest differences are 0.02 on `coupled-line-filter` and 0.05 on the diplexer in its box. Against others: as good on three measured filters (−5.7 and −6.3 % instead of −5.8 and −6.4; +3.4 and +0.9 instead of +3.1 and +0.8; +0.7 both) | 0.054 |
| 2026-12-31 | EMerge 2.8.9 to 3.1.0 | 24 circuits, after repairs on our side for its new interface and for [a fault in its port modes](solver-notes.md#emerge-3). LOOK: with the old mesh 16 of the 22 circuits that both solve stay within 0.06, and six move by up to 0.32, away from the planar solvers. So `normal` has smaller elements at the copper edges now. With them it is as close to mom25d as 2.8.9 or closer on three of the four circuits that were solved again, and further away on `coupled-line-filter`. [Numbers](solver-notes.md#emerge-3) | 0.32 with the old mesh; 0.22 on those four with the new one |
| 2027-01-01 | mom25d 0.3.0 (f08d488) to 0.3.1 (abadec5) | the seven: good, 0.0000. Its release notes correct faults with a plane above the line and with openings in planes, which the seven do not have, so three more: `diplexer-kband` in its box 0.0006, `wilkinson` and `coupled-line-filter` 0.0000. Boards with an opening in the ground were not tried | 0.0006 |
| 2027-01-02 | EMerge 3.1.0 to 3.1.1 | the seven and `lowpass-gerber`: the same numbers, in 4 to 14 % less time. `rfsolve trial` said LOOK then, only because EMerge was outside the limits of the values of others before too (`lowpass-gerber` +1.8 % in frequency, both versions). Its new estimate for adaptive meshes is not used by `rfsolve`, whose mesh for EMerge is fixed. The [fault in its port modes](solver-notes.md#emerge-3) is repaired | 0.0000 |

**Why there is a tag now for mom25d:** its authors rewrote their Git history between 2026-12-27 and 2026-12-31, and our commit `2a9d8aa` was on no branch any more. `f08d488` has the tag `v0.3.0`.
