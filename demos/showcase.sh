#!/bin/sh
# The showcase: all demos one after another, then one page with all pictures. About 5 minutes with the quick solvers.
#   demos/showcase.sh                  the quick solvers that are installed
#   demos/showcase.sh --all-solvers    also openEMS, EMerge and Fieldforge, about 17 minutes more
#   demos/showcase.sh --list           what there is and what is missing here; runs nothing
exec python3 "$(dirname "$0")/demo.py" "$@"
