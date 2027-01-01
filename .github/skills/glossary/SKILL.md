---
name: glossary
description: "Use when a term is added, renamed or questioned, when one word is used for different things (for example box, reference, sweep, converged, edge), when writing plot labels, printed results or documents for a new feature, and at each substantial closeout to keep GLOSSARY.md current."
---

# Glossary

Generic counterpart, with the full method: `project-glossary` in the maintainer's [general skills](../../../AGENTS.md#skills), if you have them.

[`GLOSSARY.md`](../../../GLOSSARY.md) is the only list of terms. Other documents link to it.

## When

- **At once**, when the maintainer asks what a word means, or two people could read it differently.
- **In the same change**, when a solver, option, result column, plot label or file field is new or renamed.
- **At each substantial closeout.**

## Steps

1. List the terms that changed: `git log -p <last closeout>..` for documents, plot labels, `summary.txt`, options and `circuit.toml` fields.
2. Read what the code does before you define a term. Result columns are defined in `rfsolve/core/report.py`, geometry in `rfsolve/core/design.py`.
   For a word of a solver, read that solver: the same word differs between them.
3. If a word has several meanings, put it in "Words that need a second word", with the wording for each meaning.
4. Give a definition in one or two plain sentences: what it is, not how it works. Numbers, limits and findings stay in
   [`docs/solver-notes.md`](../../../docs/solver-notes.md).
5. Keep the names of commands, options, columns and fields. Explain a confusing one in the glossary. Renaming it is a separate change.
6. Fix the wording in current documents and labels that you touch. Leave snapshots and dated results alone.
7. Check the links ([command](../../../AGENTS.md#check-your-change)).

If the code and a document disagree, report it. If it is not clear which meaning or name is right, ask the maintainer. Do not choose silently.
