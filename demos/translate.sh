#!/bin/sh
# Designs into the files of KiCad, Qucs-S, LTspice, Genesys, Sonnet, circuitRF, Hertzon and DXF. Ten seconds; no solver needed.
exec python3 "$(dirname "$0")/demo.py" translate "$@"
