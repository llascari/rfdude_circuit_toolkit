#!/bin/sh
# What the solvers get from a board, and which copper is a line, tee or step. Seconds; solves nothing.
exec python3 "$(dirname "$0")/demo.py" look "$@"
