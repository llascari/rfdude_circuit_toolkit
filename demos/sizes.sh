#!/bin/sh
# Three lengths of a stub, each drawn and solved. About a minute; needs mom25d and Qucs-RFlayout.
exec python3 "$(dirname "$0")/demo.py" sizes "$@"
