#!/bin/sh
# A schematic from a layout, also from one with a place that you must finish. Ten seconds; no solver needed.
exec python3 "$(dirname "$0")/demo.py" schematic "$@"
