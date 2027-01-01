#!/bin/sh
# The resonances of a supply plane. About a minute; needs mom25d.
exec python3 "$(dirname "$0")/demo.py" planes "$@"
