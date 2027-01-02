# Instructions for coding agents

This is the one copy of the rules, for GitHub Copilot, Claude Code and people alike. `CLAUDE.md` and `.github/copilot-instructions.md` only point
here. Keep it short, fix a rule here instead of adding a second one elsewhere, and keep nothing that matters only in one tool's memory or chat.

**Purpose.** The maintainer draws circuits; the tools automate what comes after. Every tool must take input that somebody made by hand in KiCad, Qucs-S or
a DXF editor, and explain itself in a few lines.

## Start

- Look at `git status`: files that are already modified are the maintainer's.
- Do what was asked, all of it: the change, its check, its documents. A plan or a review is not a request to build. Put new ideas in
  [`docs/ideas.md`](docs/ideas.md), the only list of later work.
- Do not reinvent: look in [`docs/related-repos.md`](docs/related-repos.md) and at existing open-source tools first. **What a tool that we work with does easily is not built here:** write down how, or make a small script for its command line.

## Words

- [`GLOSSARY.md`](GLOSSARY.md) defines them. Add a new or changed term in the same change ([glossary skill](.github/skills/glossary/SKILL.md)). Never write "box", "reference",
  "sweep", "converged", "adaptive" or "roughness" without saying which kind.
- Write short, plain sentences, the result first, numbers with units and conditions.
- **Every table, plot and list of numbers, in chat and in reports, says what the number is, its unit, and against what.** "Linear, no unit" is said too: never a bare "difference". A report says once how each
  number is computed. Do not mix \|dS\|, dB and a frequency error in %, nor "measured" and "published". The definitions are in the [glossary](GLOSSARY.md#comparing-results).

## Where text goes

| Text | Home |
| --- | --- |
| A question that users ask, with one command and a link; also for other programs | [`docs/howto.md`](docs/howto.md), with its line in the index there |
| How to use the tools now | [`rfsolve/README.md`](rfsolve/README.md), [`circuits/README.md`](circuits/README.md) |
| A finding, quirk or trick about a solver, with numbers, version, the circuit that shows it, how to notice it and what to do. Written for people and agents who have never seen this project | [`docs/solver-notes.md`](docs/solver-notes.md) |
| Results of one circuit | its `README.md` |
| Finished reports to look at: `report.pdf` in a circuit's folder, open solvers only, renewed only when a result changes | [`docs/example-reports.md`](docs/example-reports.md) |
| What changed for the user, and what to solve or convert again | [`CHANGELOG.md`](CHANGELOG.md) |
| Later work; plans | [`docs/ideas.md`](docs/ideas.md); an own page such as [`docs/sweeps.md`](docs/sweeps.md) |
| The source of a formula or method | [`docs/literature.md`](docs/literature.md); the code names author, year, equation number and every correction we made |
| A dated record | a page with the date in its name; do not rewrite it, add a dated note |

State a fact once and link to it. A change that makes a document wrong fixes that document too.

## Circuits and solvers

- **Circuits** are folders in `circuits/` with a `circuit.toml` ([how](circuits/README.md)). Name the source and licence of each one. Say whether data is
  measured, published or a solver result.
- **Standard elements first:** when you draw a structure or interpret raw artwork, try to map it to elements with a [nodal model](GLOSSARY.md#board-and-materials) (line, step, tee, cross, bend, gap, open end,
  coupled lines, via), joined at nodes. Where that does not work out, say which part has no such model and leave it to the field solver.
- Before you compare solvers, change one, or call a result right, follow the [solver comparison skill](.github/skills/solver-comparison/SKILL.md).
  In short: same prepared board for all, real metal for ground and cover, a finer mesh as a check, and another method or a measurement before you say "right".
- **No own results of commercial programs** (Sonnet, Genesys, Momentum, LTspice) in Git: no number, curve, difference or commit message, and no solver tuned with them. Say that they are excellent tools and [why their results are left out](docs/commercial-programs.md) (the maintainer, 2026-12-31).
  Agents do not read what comes with Genesys: its help, its example workspaces, its part libraries. Its licence does not allow that as input to an AI program. The maintainer's own designs are fine.
- **Whoever has a licence is not limited here:** what a command does with the open solvers it shall do with Sonnet too, asked for by name or with a yes (the maintainer, 2027-01-02). That is about using it; results still stay out of Git.
- **Versions: write down, never downgrade** (the maintainer, 2026-12-31). Every report, comparison and quoted number names the version that made it. A computer with a newer version keeps it.
  New releases are tried as they come, with [`rfsolve trial`](docs/updates.md) on a lab computer, and taken when they pass. Never compare a number of one version with one of another without saying so.

## Computers

- **No windows** on the maintainer's desktop: run KiCad, Qucs-S, Hertzon and circuitRF only without a display
  (`env -u DISPLAY -u WAYLAND_DISPLAY`, `QT_QPA_PLATFORM=offscreen`), also for a harmless looking call: `circuitrf --help` opens its window. Our own window (`rfsolve window`) only in Xvfb, as its tests do.
  **Wine finds the screen without these variables too** and shows its error windows there: run it only in Xvfb, or in a sandbox (`bwrap`) without `/run`, `/tmp/.X11-unix` and the network.
- **Long runs** go to the lab computers (`rfsolve run ... --fleet`), with a time and a memory limit. A timeout is not a result.
- **No administrator rights:** never run `sudo` or ask for a password. Write a script that shows its changes without root, and give the one command to run.
- **Private information** stays out of files, test data and commit messages: no computer names, addresses, home folder paths, accounts or licence
  numbers. Use `lab-a`, `<host>`. `private-check --install` guards each push of a clone.
- **Files that were not made here:** open only this repository, its artifact folder and what the maintainer named. Never search their other folders, not even to read. "I have more" is no
  permission: ask which file. Nothing from elsewhere, public or private, goes into the repository, nor do numbers taken from it, before the maintainer has reviewed it: propose it in
  [`docs/outside-material.md`](docs/outside-material.md) with source, licence and purpose, and wait.
- **Files worth keeping that do not belong in Git or on one computer** (results, large files, reports, output of commercial programs) go to the shared [artifact
  folder](rfsolve/README.md#keep-results). For `*_results/` use `rfsolve keep`; put other
  files in `<subject>/<date>/`. Never change or delete what is there without asking, and never leave the only copy in a temporary folder.
- **Designs enter Git only in `circuits/<name>/`**, with `source` and `licence` in `circuit.toml`. `.gitignore` and a test hold the list of formats. Never use `git add -f` for one.

## Check your change

- **Quick tests** (only mom25d as solver; about 14 minutes in one piece, 4 with the files of `rfsolve/tests/` side by side). A program that is missing shows as "skipped", which is not a pass (a new test names what it needs with [`needs.py`](rfsolve/tests/needs.py), so that it also runs on GitHub's computers): `~/.local/share/rfsolve/main/bin/python -m unittest discover -s rfsolve/tests`
- **Links and the guide's list of commands** are in those tests; alone: `cd rfsolve/tests && ~/.local/share/rfsolve/main/bin/python -m unittest test_documents`
- A new option or solver is also run once as a user would run it. Look at the plot.
- Report what was checked, what failed first, and what was not tested. Correct a wrong statement openly.

## Git

- One coherent, checked change per commit. Stage files by name and read the staged diff. Say what changed for the user, in plain words.
- Fetch first: the maintainer works on several computers. Never force-push, amend pushed commits or skip hooks.

## Skills

Skills for this repository are in `.github/skills/<name>/SKILL.md`. `.claude/skills/<name>` are links to the same folders: add or remove both together, never copy.
