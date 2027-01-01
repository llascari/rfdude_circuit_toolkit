#!/bin/sh
# One layout with every quick solver that is installed. About a minute; --all-solvers adds the slow ones, about 17 minutes.
exec python3 "$(dirname "$0")/demo.py" solve "$@"
