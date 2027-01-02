# Literature

The sources of the formulas and methods in the code. The code names them by the key in brackets. "Details checked" says what was compared with the source itself or with a catalogue.
Sources of circuits are in their `circuit.toml`; programs are in [related repositories](related-repos.md).

| Key | Source | Used for | Details checked |
| --- | --- | --- | --- |
| **Wad91** | B. C. Wadell, *Transmission Line Design Handbook*, Artech House, Norwood, MA, 1991, ISBN 0-89006-436-9, section 5.5.13, pages 320 to 323. With the errata list to the book, items 41 and 43 | inductance of a microstrip step, centred or with a common edge: [`microstrip.py`](../rfsolve/core/microstrip.py), and from it the inductor in Qucs-S schematics | in the book and the errata, 2026-12-29. [One correction](#a-correction-to-wad91) |
| **Hof87** | R. K. Hoffmann, *Handbook of Microwave Integrated Circuits*, Artech House, Norwood, MA, 1987. Wadell prints the name as "Hoffman" | Wadell's source for that step | catalogue only; the book was not seen |
| **HJ80** | E. Hammerstad and O. Jensen, "Accurate Models for Microstrip Computer-Aided Design", *1980 IEEE MTT-S International Microwave Symposium Digest*, pages 407 to 409, [doi:10.1109/MWSYM.1980.1124303](https://doi.org/10.1109/MWSYM.1980.1124303) | impedance and effective permittivity of a line: `microstrip.py`, [`make_basic.py`](../circuits/make_basic.py) | catalogue |
| **GB79** | R. Garg and I. J. Bahl, "Characteristics of Coupled Microstriplines", *IEEE Transactions on Microwave Theory and Techniques*, vol. 27, no. 7, 1979, pages 700 to 705, [doi:10.1109/TMTT.1979.1129704](https://doi.org/10.1109/TMTT.1979.1129704) | coupled lines: `make_basic.py` | catalogue |
| **Coh58** | S. B. Cohn, "Parallel-Coupled Transmission-Line-Resonator Filters", *IRE Transactions on Microwave Theory and Techniques*, vol. 6, no. 2, April 1958, pages 223 to 231, [doi:10.1109/TMTT.1958.1124542](https://doi.org/10.1109/TMTT.1958.1124542) | design of the [coupled-line filter](../circuits/coupled-line-filter/README.md) | catalogue |
| **Ham75** | E. O. Hammerstad, 1975, probably *Microstrip Handbook* (with F. Bekkadal), ELAB report STF44 A74169, University of Trondheim | open end: `make_basic.py` | **open:** a secondary source gives 0.262 and 0.813 where our code has 0.264 and 0.8 |
| *in the library* | The dispersion, coupled lines, open end, bends and via of the LTspice parts: the papers are named in the head of [`rf_microstrip.lib`](../rfsolve/ltspice/rf_microstrip.lib) | LTspice schematics | not checked again for this list |
| **KJK83** | M. Kirschning, R. H. Jansen and N. H. L. Koster, "Measurement and Computer-Aided Modeling of Microstrip Discontinuities by an Improved Resonator Method", *1983 IEEE MTT-S International Microwave Symposium Digest*, pages 495 to 497, [doi:10.1109/MWSYM.1983.1130959](https://doi.org/10.1109/MWSYM.1983.1130959) | gap between two lines: `microstrip.gap`, for schematics from a layout | not in the paper itself: in the [technical papers of Qucs](https://qucs.sourceforge.net/tech/node79.html), equations 11.193 to 11.200, and against the gap of Qucsator-RF: 5 cases, equal within 0.1 % |
| **KJK81** | M. Kirschning, R. H. Jansen and N. H. L. Koster, "Accurate model for open end effect of microstrip lines", *Electronics Letters*, vol. 17, 1981, pages 123 to 125, [doi:10.1049/el:19810088](https://doi.org/10.1049/el:19810088) | the capacitance of an open end, inside KJK83: `microstrip.open_end` | the same way: [equations 11.185 to 11.192](https://qucs.sourceforge.net/tech/node78.html) |
| **Wil60** | E. J. Wilkinson, "An N-Way Hybrid Power Divider", *IRE Transactions on Microwave Theory and Techniques*, vol. 8, no. 1, January 1960, pages 116 to 118, [doi:10.1109/TMTT.1960.1124668](https://doi.org/10.1109/TMTT.1960.1124668) | the [divider](../circuits/wilkinson/README.md): `make_parts.py` | catalogue |
| **Poz** | D. M. Pozar, *Microwave Engineering*, Wiley, chapter 7 | the [branch-line coupler](../circuits/branch-line/README.md): `make_parts.py` | **open:** edition and section; the impedances are common knowledge |
| **Poz**, chapter 4 | the same book, chain (ABCD) matrix from S-parameters | the impedance of a part in series from its `.s2p` file: `part_values.py` | **open:** edition and table; the formula was checked with files calculated from known R, L and C |
| **Bal** | C. A. Balanis, *Antenna Theory* | first size of the patch antenna: `make_basic.py` | **open:** edition and equation |
| **Bro65** | C. G. Broyden, "A Class of Methods for Solving Nonlinear Simultaneous Equations", *Mathematics of Computation*, vol. 19, no. 92, 1965, pp. 577–593 | the search for several sizes and goals: `Together` in `rfsolve/core/goal.py`. The update is applied to what the model missed, not to the function itself | **open:** written from memory of the known rank-one update, not compared with the paper; equation number |

"Catalogue" means that title, pages and year are confirmed, but the equations in the code were not compared with the paper.

## A correction to Wad91

In the factor B, equation 5.5.13.7, the book prints the exponent of (1 + a)/(1 − a) as a/2. **It must be 2/a.** Errata item 41 corrects two signs in 5.5.13.6 and 5.5.13.7 but prints a/2 again.
Item 43 swaps the words at 5.5.13.11, so that Δ is 1 for a common edge and 2 for a centred step. The printing we saw has all of these changes already.

Found on 2026-12-29 by mode matching of the ideal step: magnetic walls at the sides, one dielectric, a common edge. Inductance in pH for effective widths of 4 and 3 mm, height 0.508 mm:

| 2 × width / wavelength | Mode matching | As printed, a/2 | With 2/a |
| --- | --- | --- | --- |
| 0.02 | 41.4 | 41.4 | 41.3 |
| 0.50 | 45.3 | 66.0 | 45.1 |
| 0.80 | 56.1 | −351.8 | 55.8 |

With 2/a it stays within 1 % for widths of 4 to 1, 4 to 2 and 4 to 3, up to 0.95; a test holds this. On real microstrip there is more error:
for steps between 1.112 mm and 3.0 or 6.0 mm, and between 0.4 and 3.0 mm, on a 0.508 mm board with εr 3.66, the extra inductance of the common edge is 2 to 34 % above mom25d (1 to 10 GHz).
Scripts and results are in the shared artifact folder, `offset-step/2026-12-29/`.
