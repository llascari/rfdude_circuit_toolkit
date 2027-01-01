# How pull requests are reviewed

**A plan, not in use yet.** No workflow does this today: the maintainer reviews each pull request.

**Principle.** A person approves every change. Automated review gives advice: it comments, and it never approves or merges. Automated reviewers miss things and sometimes invent them, so their comments are checked by a person.

## Labels, set from the changed files

| Label | Files (a starting list, to check) | Extra review |
| --- | --- | --- |
| `risk:data` | `rfsolve/core/write_*.py`, `keep.py`, `convert.py`, `formats/` | automated review for data safety and integrity |
| `risk:network` | `update.py`, `main.py` (fleet and `subprocess`), `system.py`, `versions.py`, anything with `ssh` or `socket` | automated review for network security |
| `risk:impact` | the solvers' inputs (`solve_*.py`, `openems_planes.py`, `cells.py`, `design.py`), `CHANGELOG.md` for a changed result | automated review for the effect on results, and a note to re-solve affected circuits |
| none | everything else | normal tests and one human review |

## What the automated review checks

1. Data: does a file get written, deleted or overwritten where the user did not ask for it? Are results rounded, truncated or mixed with another circuit?
2. Network: does a new connection, download or program start happen? Are keys or host names written anywhere?
3. Impact: which circuits, documents and stored results change? Does a changed number have a note saying which results need solving again?

## What a person does

- Reads the automated comments and says which ones are wrong.
- Decides whether the change is merged. A `risk:*` label is never removed to get a faster merge.
- Anything a comment says about a licence goes to the maintainer, who decides.

## Cost and speed

Automated review runs only on the labelled pull requests, not on every one. A whole-project panel stays a periodic review, not a per-change gate.
