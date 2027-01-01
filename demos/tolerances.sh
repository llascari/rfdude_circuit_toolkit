#!/bin/sh
# What board thickness and hole size do to a filter. About a minute; needs mom25d.
exec python3 "$(dirname "$0")/demo.py" tolerances "$@"
