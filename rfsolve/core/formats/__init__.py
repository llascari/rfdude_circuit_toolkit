"""Designs from other programs: one record in the middle, one reader and one writer for each format.

records   what a layout is, and the messages about what a translation changes
geometry  helpers for copper
table     what each format can hold; `read` and `write` for all of them
the rest  one module for each format, with `read(path, answers)` and `write(layout, folder)`, as far as there is one

A format never imports another one, a solver or the command line (a test checks that). The plan: docs/plan.md.
"""
