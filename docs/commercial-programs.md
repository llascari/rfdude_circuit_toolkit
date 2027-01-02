# Commercial programs: we make files for them, and show no results from them

**A main purpose of `rfsolve` is to make files that commercial programs can use**, and to bring designs back out of them: [Sonnet, Genesys (Keysight) and LTspice (Analog Devices)](../README.md#files-for-sonnet-genesys-and-ltspice). It works with these programs and does not replace them. **We believe that these are excellent tools that give excellent results.** The maintainer has used Sonnet and other planar tools regularly since about 1998.

**What we cannot share is how the results compare.** Out of an abundance of caution, to respect the terms of their licences, we leave our own results from them out of this repository. A missing result says nothing about a program: not that it was better, worse or not tried.

This is our cautious reading, on 2026-12-29 and 2026-12-31. It is not legal advice and no statement by any of these companies. **The agreement that came with your own copy counts.** If something matters to you, ask the company.

## How we have tried to comply

- The Genesys reader handles only parts and units that the maintainer's own workspaces show. Everything else is left out and named.
- The Genesys writer makes only 16 kinds of part: microstrip lines, tapers, coupled lines, tees, steps, bends, open ends, vias, ground, R, L, C, ideal lines and ports. It writes no transistors, diodes, sources or networks. Its workspace frame comes from a blank workspace that the maintainer saved, and its checks use the maintainer's own circuits. The maintainer has opened some of the files that the writer made, microstrip filter models among them, in Genesys and found them good enough. Files with the other kinds of part have not been opened in Genesys.
- We read these agreements as carefully as we could, and we do our best to keep to them. If you see something we have missed, please tell us.

## What the agreements say

| Agreement | Words | How we take it, to be safe |
| --- | --- | --- |
| [Sonnet Lite](https://www.sonnetsoftware.com/products/lite/license.html), the free one | "You may not use the Software to publish comparisons to other electromagnetic software products without prior written permission from Sonnet." | No published comparison without permission |
| [Sonnet, paid, version 18](https://www.sonnetsoftware.com/support/help-18/Sonnet_Suites/LicenseAgreement.html) | No third party may have access to "any information learned or observed during the use of the Licensed Materials". | It does not name results or publishing, but results could be meant |
| the same | With a node-locked licence you may not display "any results from use of the software, on a separate computer". | Results stay with the person who has the licence |
| the same | Not to be used to make an application whose principal purpose is "to perform the same or similar functions", nor "to compete with Sonnet's products or businesses". | No open solver is tuned or repaired with Sonnet's results |
| Keysight, the licence that comes with Genesys 2025 (document 5991-3402 of 2025-05-01), "Limited Use" | "You may not disclose the results of any competitive analysis performed on the Software to any third party." | No comparison with Genesys or Momentum |
| the same | Not to be used to develop products or distribute an application if the principal purpose, "as reasonably determined by Keysight, is to compete with or perform the same or similar functions as the Software". | No open solver or simulator is tuned or repaired with its results. `rfsolve` makes files for Genesys and takes designs out of it |
| the same | "You may not use the Software as training input or prompt-based input into any Generative AI Program." "Software" includes its documentation, data and licence files. The output may be used for training, within the other terms. | Our rule: nothing that comes with Genesys (help, examples, part libraries) goes to an AI agent. Your own designs are yours |
| LTspice 26, `License.txt`, 5 | "Licensee may not publish or provide the results of any benchmark or comparison tests run on the Licensed Software to any third party without the prior written consent of Analog Devices." | No comparison with LTspice |

We found no agreement for version 19 of Sonnet in public. Older versions of Genesys may have other words.

## What we do

- **No own results in Git:** no S-parameters, voltages, plots, band edges or differences from these programs. That holds also for results that the maintainer published elsewhere; the circuits link to those publications.
- **No open solver is tuned or repaired** with their results.
- **Genesys translation is best effort.** Reports are welcome, using only files you have the right to share. Do not send vendor example files or Genesys output to the repository. Anyone who uses an AI tool on Genesys files should read the Genesys agreement first.
- **Results that somebody else has published** may be cited, with their source.
- **What we do say:** how to use the programs together with others, what their files hold, and whether a file that `rfsolve` wrote opens there and comes back with the same parts and copper.
- **Nobody gets the use of somebody else's licence.** `rfsolve` contains none of these programs. It reads and writes files. It starts Sonnet only when the person at the computer asks for it by name or says yes, never as part of "all solvers", and then it is their own copy with their own licence on that computer (the maintainer, 2027-01-01). It never starts Genesys; it starts LTspice only if you have installed it, to compare the connections of a schematic.
- **The licence identifier** in a Sonnet project is removed before the file comes into this repository, and stored results are removed from a Genesys workspace. The format of Sonnet's files [is published by Sonnet](https://www.sonnetsoftware.com/schema/project/sonnet_project_file-1.0.xsd).

## What you can do with your own licence

Everything that your agreement allows. `rfsolve` takes designs into these programs and out of them, and shows the results that they saved beside those of the open solvers, on your own computer: [worked example with Sonnet](sonnet-example.md), [Genesys](../rfsolve/README.md#start-from-a-genesys-workspace). Before you publish such a comparison, read your agreement or ask the company.

**To contributors:** please send no results of these programs, also not in an issue.

Would a written permission change this? Yes: then their curves can go beside the others in every example.
