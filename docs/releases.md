# Versions, updates and file formats that last

Decided by the maintainer on 2026-12-29, and built step by step. It has to be there on the first public day, because a program that people already have cannot be changed afterwards.

## What there is today

| Thing | State |
| --- | --- |
| Neutral netlist, [`.rfnet`](rfnet.md): schematics | version 1, with rules 1 to 3 below, a [schema](schemas/rfnet-1.schema.json) and a sample in the tests |
| Version, `rfsolve --version`, [`CHANGELOG.md`](../CHANGELOG.md) | built. The newest release is 0.2.0, of 2027-01-02; the first was 0.1.0, of 2027-01-01. In every report and written `.rfnet`; not shown in the windows yet |
| Looking for a new version | built, on by default; the tests use a made-up server. Tried with the real release 0.1.0 on 2027-01-01: an older copy found it |
| `circuit.toml`, `study.toml`, `sweep.toml`, job files of `convert` | version 1 each, with rules 1 to 3 below, a [schema](schemas/) and a sample in the tests. One reader for all: [`settings_file.py`](../rfsolve/core/settings_file.py) |
| Layouts | one record in the middle, [`Layout`](../rfsolve/core/formats/records.py), but only in memory. No neutral file |
| Package | built: [`pyproject.toml`](../pyproject.toml), the small installation. Tried on Linux with Python 3.11 and 3.14, with the oldest and the newest packages it allows. [How to install](install.md). Not on PyPI |

## The version of the program

- **One number in one file**, [`rfsolve/core/VERSION`](../rfsolve/core/VERSION). Every report and every written file take it from there.
- **Between two releases it ends in `.dev0`**, so `0.1.0.dev0` is what comes before 0.1.0. `rfsolve --version` and the reports of the solvers also name the commit, in a copy from Git and after `uv tool install git+…`.
- **Three parts, 1.4.2:** the last for repairs, the middle for new things, the first when an old file or command no longer works. Until 1.0 the middle one may break something, and the notes say so.
- **A change of results counts as a change:** if a repair moves numbers, as the etching of mom25d did, the notes say which circuits to solve again.
- **`CHANGELOG.md`**, one entry for each release, in plain words. 
### To make a release

Only the maintainer does it.

1. All tests pass on the maintainer's computer, with all programs there, and [`tests.yml`](../.github/workflows/tests.yml) is green (Actions > tests > Run workflow).
2. A new version of a file format has its sample in `rfsolve/tests/samples/` and its schema.
3. `CHANGELOG.md`: the version with its date. What to solve or convert again stands first.
4. `rfsolve/core/VERSION`: the number without `.dev0`. Commit and push.
5. Actions > release > Run workflow: [`release.yml`](../.github/workflows/release.yml) builds the [packages for computers without the internet](install.md#without-the-internet), and installs and uses each one on its system. It publishes nothing. Green?
6. `git tag v0.1.0`, and push the tag. The same workflow then makes a **draft release** with the packages, `rfsolve-offline.py`, the checksums and the part of the changelog. Read it, and press **Publish release**. Until then nobody sees it, and `rfsolve update` finds nothing. The tag begins with `v`, and the release is not marked as a pre-release.
7. Install it on another computer: `uv tool install git+https://github.com/llascari/rfdude_circuit_toolkit@v0.1.0`. Translate one file, and look at `rfsolve --version`.
8. `VERSION` goes to the next number with `.dev0`, with a new part in the changelog. Commit and push.

## Looking for a new version

- **It asks GitHub for the newest release**, at most once a day and in the background, with a timeout of 2 seconds. Without a network it says nothing.
- **It sends nothing about the user:** no name, no number, no list of files. GitHub sees the internet address, as with every web page. The first start says so, and asks nothing yet.
- **It only tells:** one line at the bottom of the window, or one line at the end of a command on a terminal. Never in a script or on the lab computers. It never installs by itself.
- **Off** with `update_check = false` in `~/.config/rfsolve/settings.toml`, which `rfsolve update --off` writes, or `RFSOLVE_NO_UPDATE_CHECK=1`.
- **`rfsolve update`** asks now, and shows where the notes are and how to get the new version.

## File formats

Four rules, for `.rfnet` and for the settings files:

1. **Every file names its format and version.** A settings file without one counts as version 1, so today's files stay right.
2. **A new program reads all old files.** It brings them up step by step, 1 to 2 to 3. One sample of each released version stays in the tests for ever.
3. **An old program reads newer files as far as it safely can.** An entry that it does not know gives a note and is left out. What must not be left out stands in a list, `"needs": ["noise"]`: a program that does not know the word refuses the file and names the program that wrote it. The number goes up only when the meaning of an old entry changes.
4. **A new program can write the older version:** `--rfnet-version 1`. It says what is lost.

For whoever adds something to `.rfnet`:

- **If a program that ignores the new entry would get another circuit, its word must be in `needs`.**
- **A new kind of part or a new value keeps the number.** Older programs refuse such a file and name what they do not know.
- **A value that is added to a diode or transistor later is written only if it is not neutral.** We state all others; stating a new one always would make every such file unreadable for older programs.
- **Defaults belong to the version.** Another default needs version 2. A [frozen copy](../rfsolve/tests/samples/rfnet-1-defaults.json) in the tests holds them.
- **Names that begin with `x_`** belong to other programs for ever.

In a settings file these are the first lines. The program writes them; people who type a file may leave them out:

```toml
format  = "rfsolve study 1"      # or circuit, sweep, convert
made_by = "rfsolve 0.1.0"
```

A mistyped entry must still be found: in `.rfnet` an unknown entry that is almost a known one is refused, so a new entry needs a name that is not close to an old one. In a settings file, which people type, an unknown entry stays an error as long as `made_by` is not newer than the program.
`circuit.toml` describes a design and may say more than the program knows: there an unknown entry gives a note, and only one that is almost a known one is refused.

Each format gets a **JSON Schema** in `docs/schemas/`, so that other programs and editors can check their files. A test holds schema, reader and examples together.

## Still to do

1. Rule 4, when there is a version 2, for `.rfnet` and the settings files.
2. The package on PyPI, so that `uv tool install rfsolve` is enough. It needs an account of the maintainer.
3. The window on Windows and macOS: [the tests](../.github/workflows/tests.yml) pass there since 2027-01-01, but they skip [the window](install.md#5-windows).

## For the maintainer to decide

- **A neutral file for layouts too**, beside `.rfnet`? Proposal: not until a program asks for it, because KiCad boards and Sonnet projects already carry ports, layers or both. Its rules would be the same.
- **The name of the package.** `rfsolve` was free on PyPI on 2026-12-29. Nobody has reserved it.
