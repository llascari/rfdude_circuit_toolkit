# Contributing to rfdude_circuit_toolkit

This is the work of one person and some coding agents, so an answer can take a while. Before you change something larger, ask in an issue.

## What we accept

- Bug fixes and tests, and solver repairs with a test and a note in [`docs/solver-notes.md`](docs/solver-notes.md).
- New circuits in `circuits/<name>/`, with `source` and `licence` in `circuit.toml`, and the source of the design named. Designs from a commercial program are not accepted without the owner's written permission, and [nothing from elsewhere](docs/outside-material.md) before the maintainer has looked at it.
- New translations and readers. Check first whether an existing open-source tool already does the job ([`docs/related-repos.md`](docs/related-repos.md)).
- Not accepted: results, files or numbers from a program whose licence forbids publishing them ([Sonnet, Genesys, LTspice](docs/commercial-programs.md)). Please do not send them in an issue either.

## Before you open a pull request

1. Read [`AGENTS.md`](AGENTS.md): the rules of this project, also for people.
2. Run the [quick tests](AGENTS.md#check-your-change). A skipped program is not a pass.
3. Keep the change to one thing. Say in the pull request what changed for the user, what was checked, and what was not.
4. Do not include real host names, addresses, home folder paths, accounts or licence numbers.

## Licence and sign-off

The program is under GPL-3.0 (see [`LICENSE`](LICENSE)). By contributing you agree that your change is under the same licence.
Sign each commit with `git commit -s`. That adds a line `Signed-off-by: Your Name <you@example.org>`, which certifies the [Developer Certificate of Origin](https://developercertificate.org/). No separate agreement is needed.

## Review

- The maintainer reviews every pull request before it is merged.
- An automated review is planned for some of them. It would only comment, never approve or merge. See [how they would be routed](docs/review-routing.md).
- Security problems are not reported in a public issue: see [`SECURITY.md`](SECURITY.md).

## Commit messages

Start with a short line in plain words that says what changed for the user. Give each number with its unit and what it is compared with, and name the solver and its version if a solver made it. For example: "EMerge 3.1.1: same results as 3.1.0 on eight circuits (largest \|dS\| 0.0000, linear, no unit), in 4 to 14 % less time".
