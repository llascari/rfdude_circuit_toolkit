#!/bin/bash
# Install rfsolve and its solvers in your home folder. No administrator rights. Safe to repeat.
#   install.sh --convert  only what `rfsolve convert` and `rfsolve window` need: 0.6 GB, a minute
#   install.sh            also the solvers: 3.4 GB
#   install.sh --kicad    only the reader of KiCad boards, for an rfsolve that pip, pipx or uv installed (`rfsolve install kicad`)
#   install.sh --check    only test
#   install.sh --yes      also update an older circuitRF or Hertzon that is here. Without it, it asks; without a terminal they stay as they are
#   install.sh --menu     only the entries in the menu of the desktop
#   RFSOLVE_MIRROR=<folder> install.sh     without the internet: from a private copy that extra/mirror.sh made, or from a package of extra/offline.py
#   RFSOLVE_PYTHON=<python> install.sh     this Python for the solvers instead of /usr/bin/python3
# --convert needs Python 3.11 or newer with venv and Tk, and git; KiCad 10 for KiCad boards. The solvers need KiCad 10, openEMS (~/.local/bin/openems-python), Nix and Python 3.13 from Hertzon or uv.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
home="${RFSOLVE_HOME:-$HOME/.local/share/rfsolve}"
export PATH="$HOME/.local/bin:/usr/bin:$PATH" QT_QPA_PLATFORM=offscreen
unset DISPLAY WAYLAND_DISPLAY PYTHONPATH VIRTUAL_ENV

# The versions that were tested last: a new installation gets these. A newer one that is here already stays: every result names the version that made it,
# and `rfsolve trial` compares new releases with these (docs/updates.md)
CRF=1.11.10;  CRF_SHA=297a720824bc7fd624f3466ae6f1872cdc52132b38e3b7d445cddf5ba3ee7286
MOM25D=abadec5;  FIELDFORGE=ba45a52;  RFSIM=5143601;  RFLAYOUT=0a912db;  EMERGE=3.1.1
# The same in full: GitHub still gives a commit by its whole number after the authors rewrote their history, as mom25d's did in December 2026
MOM25D_ALL=abadec50a317a1af72e4d75682b29b2a20c18690;  FIELDFORGE_ALL=ba45a525a7ef3409e47ec4326b0bdf82d35b09b9
RFSIM_ALL=5143601169b81980f046620fad4b1c74815c586a;  RFLAYOUT_ALL=0a912dbdb9762b85be4b9566ae000b0938ef8046
NUMPY=2.5.5;  SHAPELY=2.2.0;  EZDXF=1.4.5;  MATPLOTLIB=3.11.2;  PILLOW=13.0.0;  SKRF=2.3.0       # for --convert
HERTZON=0.5.7;  HERTZON_SHA=8b3a533683265a5c30bf768e0a30547ebf13435157565d0ebde67c81a1cbac7f    # only where Hertzon is installed already

mirror="${RFSOLVE_MIRROR:-}"
if [ -n "$mirror" ]; then
  mirror="$(cd "$mirror" && pwd)"; [ -d "$mirror/git" ] || [ -d "$mirror/python" ] || { echo "$mirror is no copy that extra/mirror.sh or extra/offline.py made." >&2; exit 1; }
  export PIP_NO_INDEX=1 PIP_FIND_LINKS="$mirror/python"
fi
python="${RFSOLVE_PYTHON:-/usr/bin/python3}"
source_of() { if [ -n "$mirror" ]; then echo "file://$mirror/git/$1.git"; else echo "https://github.com/$1"; fi; }
fetch() { if [ -n "$mirror" ]; then cp "$mirror/files/$(basename "$1")" "$2"; else curl -fsSL -o "$2" "$1"; fi; }      # a release file

say() { printf '== %s\n' "$*"; }
check() {
  local bad=0
  t() { local n="$1"; shift; if v="$("$@" 2>/dev/null | tail -1)" && [ -n "$v" ]; then echo "   ok: $n $v"; else echo "   MISSING: $n"; bad=1; fi; }
  t circuitRF  "$HOME/.local/bin/circuitrf" --version
  t mom25d     "$home/main/bin/python" -c 'import mom25d, importlib.metadata as m; print(m.version("mom25d"))'
  t Fieldforge "$home/main/bin/python" -c 'import mom.cli, pyff.run_request, importlib.metadata as m; print(m.version("fieldforge"))'
  t EMerge     "$home/emerge/bin/python" -c 'import h5py, gmsh, importlib.metadata as m; print(m.version("emerge"))'      # gmsh needs libraries of the system, which KiCad brings
  v="$("$home/emerge/bin/python" -c 'import gmsh' 2>&1 | sed -n 's/^OSError: \(lib[^:]*\): cannot open.*/\1/p')" || true
  [ -z "$v" ] || echo "            EMerge needs $v of the system. KiCad brings it; on Debian and Ubuntu: libglu1-mesa libxft2 libxinerama1 libxcursor1"
  t openEMS    "$HOME/.local/bin/openems-python" -c 'import h5py, CSXCAD, openEMS, importlib.metadata as m; print(m.version("openEMS"))'
  t RFsim      cat "$home/rfsim/.version"
  t Qucs-RFlayout "$home/rflayout/bin/qucsrflayout" --version
  t KiCad      /usr/bin/python3 -c 'import pcbnew; print(pcbnew.GetBuildVersion())'
  if v="$("${HERTZON_HOME:-$HOME/.local/share/hertzon}/.venv/bin/hertzon-cli" version 2>/dev/null | tail -1)" && [ -n "$v" ]; then
    echo "   ok: Hertzon $v"; else echo "   not installed: Hertzon (optional: https://github.com/c8501024/Hertzon)"; fi
  return $bad
}
yes=""; [ "${1:-}" != --yes ] || { yes=1; shift; }
if [ "${1:-}" = --check ]; then say "Test"; check; exit; fi
case "${1:-}" in ''|--convert|--kicad|--menu) ;; *) echo "Unknown: $1. Possible: --convert, --kicad, --menu, --check, --yes" >&2; exit 2;; esac

get_rfsim() {      # its reader of KiCad boards
  [ "$(cat "$home/rfsim/.version" 2>/dev/null || true)" != "$RFSIM" ] || return 0
  say "RFsim $RFSIM"
  local tmp; tmp="$(mktemp -d)"
  if [ -n "$mirror" ] && [ -s "$mirror/files/kicad-rfsim-$RFSIM_ALL.tar.gz" ]; then
    tar --no-same-owner -xzf "$mirror/files/kicad-rfsim-$RFSIM_ALL.tar.gz" -C "$tmp" && mv "$tmp/kicad-rfsim-$RFSIM_ALL" "$tmp/r"
  else
    command -v git >/dev/null || { echo "git is needed." >&2; exit 1; }
    git clone -q "$(source_of NBalciunas/kicad-rfsim)" "$tmp/r"
    git -C "$tmp/r" fetch -q origin "$RFSIM_ALL"
    git -C "$tmp/r" checkout -q "$RFSIM_ALL"
  fi
  mkdir -p "$home/rfsim"
  cp -r "$tmp/r/plugins" "$tmp/r/LICENSE" "$home/rfsim/"
  echo "$RFSIM" > "$home/rfsim/.version"
  rm -rf "$tmp"
}
start_menu() {     # the command, and the window in the menu of the desktop
  local command="${RFSOLVE_COMMAND:-$here/rfsolve}"               # set by an installed package, which has its command already
  [ -n "${RFSOLVE_COMMAND:-}" ] || ln -sfn "$here/rfsolve" "$HOME/.local/bin/rfsolve"
  local n f
  [ -n "${RFSOLVE_COMMAND:-}" ] || for n in look solve compare translate schematic tolerances sizes target script browse new window start; do      # as in core/recipes.py; a test compares them
    f="$HOME/.local/bin/rf-$n"
    if [ -e "$f" ] && [ "$(basename "$(readlink -f "$f")")" != rfsolve ]; then echo "NOTE: $f is another program and stays. Use: rfsolve do $n"; else ln -sfn "$here/rfsolve" "$f"; fi
  done
  local menu="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$menu"
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=rfsolve: translate layouts' 'Comment=KiCad, DXF, Sonnet, Genesys, circuitRF and Hertzon' \
    "Exec=\"$command\" window %F" 'Icon=applications-engineering' 'Terminal=false' 'Categories=Development;Electronics;Engineering;' > "$menu/rfsolve.desktop"
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=rfsolve: start' 'Comment=Look at a design, solve, compare, translate, tolerances and sizes' \
    "Exec=\"$command\" do start %f" 'Icon=applications-engineering' 'Terminal=false' 'Categories=Development;Electronics;Engineering;' > "$menu/rfsolve-start.desktop"
}

mkdir -p "$home" "$HOME/.local/bin"
if [ "${1:-}" = --menu ]; then start_menu; exit; fi
if [ "${1:-}" = --kicad ]; then
  get_rfsim
  /usr/bin/python3 -c 'import pcbnew' 2>/dev/null || { echo "The reader is here, but KiCad 10 with its Python module is not: https://www.kicad.org/download/" >&2; exit 1; }
  say "Done. KiCad boards can be read and written"
  exit
fi
if [ "${1:-}" = --convert ]; then
  py=/usr/bin/python3
  bad=""
  command -v git >/dev/null || bad="$bad git"
  "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || { echo "Python 3.11 or newer is needed as $py." >&2; exit 1; }
  "$py" -c 'import ensurepip, venv' 2>/dev/null || bad="$bad python3-venv"
  "$py" -c 'import tkinter' 2>/dev/null || bad="$bad python3-tk"
  if [ -n "$bad" ]; then
    echo "Missing on this computer:$bad. On Debian, Ubuntu and Mint an administrator installs them with:" >&2
    echo "  sudo apt install$bad" >&2
    echo "Then run this again." >&2
    exit 1
  fi
  if [ ! -s "$home/main/.version" ]; then                      # an installation with the solvers has all of it already
    say "Python packages (0.6 GB)"
    "$py" -m venv --clear "$home/main"
    "$home/main/bin/pip" install -q --disable-pip-version-check --only-binary :all: "numpy==$NUMPY" "shapely==$SHAPELY" "ezdxf==$EZDXF" \
      "matplotlib==$MATPLOTLIB" "pillow==$PILLOW" "scikit-rf==$SKRF"
    echo "convert" > "$home/main/.version"
  fi
  get_rfsim
  start_menu
  say "Test"
  "$here/rfsolve" formats
  say "Done. Start it from the menu of your desktop (rfsolve: translate layouts), or with: $here/rfsolve window"
  exit
fi
newer() { [ -n "$1" ] && [ "$1" != "$2" ] && [ "$(printf '%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]; }      # is $1 newer than $2?
may_update() {     # NAME OLD NEW: a program of the user's own is changed only when they say so
  [ -z "$yes" ] || return 0
  if [ -t 0 ]; then
    local a; read -r -p "$1 $2 is on this computer. Update it to $3, the version that was tested? [y/N] " a || a=""
    case "$a" in [yY]|[yY][eE][sS]) return 0;; esac
  fi
  say "$1 $2 stays as it is; $3 is the tested version. To update it: run this again with --yes"; return 1
}
now="$(circuitrf --version 2>/dev/null | grep -oE '[0-9]+(\.[0-9]+)+' | head -1 || true)"
if newer "$now" "$CRF"; then say "circuitRF $now is newer than the tested $CRF. It stays"
elif [ "$now" = "$CRF" ]; then :
elif [ -z "$now" ] || may_update circuitRF "$now" "$CRF"; then
  say "circuitRF $CRF"
  tmp="$(mktemp -d)"
  fetch "https://github.com/potatobeanradio/circuitRF/releases/download/$CRF/circuitRF-$CRF-linux-x64.tar.gz" "$tmp/c.tgz"
  echo "$CRF_SHA  $tmp/c.tgz" | sha256sum -c --quiet
  tar --no-same-owner -xzf "$tmp/c.tgz" -C "$tmp"
  "$tmp/circuitRF-$CRF/install.sh" >/dev/null
  rm -r "$tmp"
fi
if [ "$(cat "$home/main/.version" 2>/dev/null || true)" != "$MOM25D $FIELDFORGE" ]; then
  say "mom25d and Fieldforge"
  mom="mom25d[fast,odb,dxf] @ git+$(source_of erdarnel/mom25d)@$MOM25D_ALL#subdirectory=Engine"; forge="fieldforge @ git+$(source_of 0xSufi/fieldforge)@$FIELDFORGE_ALL"
  if [ -n "$mirror" ] && ls "$mirror"/python/mom25d-*.whl >/dev/null 2>&1; then mom="mom25d[fast,odb,dxf]"; forge=fieldforge; fi      # built already
  "$python" -m venv --clear "$home/main"
  "$home/main/bin/pip" install -q --disable-pip-version-check matplotlib scikit-rf gdstk gmsh h5py "$mom" "$forge"
  echo "$MOM25D $FIELDFORGE" > "$home/main/.version"
fi
now="$(cat "$home/emerge/.version" 2>/dev/null || true)"
if newer "$now" "$EMERGE"; then say "EMerge $now is newer than the tested $EMERGE. It stays"
elif [ "$now" != "$EMERGE" ]; then
  say "EMerge $EMERGE (large)"
  py="${RFSOLVE_PYTHON:-}"
  [ -n "$py" ] || ! [ -x "$HOME/.local/share/hertzon/.venv/bin/python" ] || py="$(readlink -f "$HOME/.local/share/hertzon/.venv/bin/python")"
  [ -n "$py" ] || py="$(uv python find 3.13 2>/dev/null || true)"
  if [ -z "$py" ] && [ -s "$mirror/files/python-3.13.tar.gz" ]; then mkdir -p "$home/python" && tar --no-same-owner -xzf "$mirror/files/python-3.13.tar.gz" -C "$home/python"; py="$(ls "$home"/python/*/bin/python3.13 | head -1)"; fi
  if [ -z "$py" ]; then say "NOTE: EMerge is left out: it needs Python 3.13. Install uv, then: uv python install 3.13, and run this again"
  else
    "$py" -m venv --clear "$home/emerge"
    "$home/emerge/bin/pip" install -q --disable-pip-version-check --only-binary :all: "emerge==$EMERGE" h5py
    echo "$EMERGE" > "$home/emerge/.version"
  fi
fi
get_rfsim
if ! "$home/rflayout/bin/qucsrflayout" --version >/dev/null 2>&1; then
  if [ -n "$mirror" ] && [ ! -s "$mirror/nix/qucsrflayout" ]; then say "NOTE: Qucs-RFlayout is left out: it is not in $mirror. Only layouts from a Qucs-S schematic need it"
  elif ! command -v nix >/dev/null; then say "NOTE: Qucs-RFlayout is left out: it needs Nix (https://nixos.org/download/). Only layouts from a Qucs-S schematic need it"
  else
  say "Qucs-RFlayout"
  if [ -n "$mirror" ]; then
    nix --extra-experimental-features 'nix-command flakes' copy --no-check-sigs --from "file://$mirror/nix" "$(cat "$mirror/nix/qucsrflayout")" && ln -sfn "$(cat "$mirror/nix/qucsrflayout")" "$home/rflayout"
  else nix --extra-experimental-features 'nix-command flakes' build "github:thomaslepoix/Qucs-RFlayout/$RFLAYOUT_ALL#qucsrflayoutMinimal" \
    -o "$home/rflayout" 2>&1 | grep -iE "^error" || true
  fi
  fi
fi
hz="${HERTZON_HOME:-$HOME/.local/share/hertzon}"
if [ -x "$hz/.venv/bin/hertzon-cli" ]; then
  now="$("$hz/.venv/bin/hertzon-cli" version 2>/dev/null | tail -1 | grep -oE '[0-9]+(\.[0-9]+)+' | head -1 || true)"
  if [ "$now" = "$HERTZON" ]; then :
  elif [ "$(printf '%s\n' "$now" "$HERTZON" | sort -V | tail -1)" = "$now" ]; then
    say "NOTE: Hertzon $now is newer than $HERTZON. It stays: an older one may not open your projects"
  elif [ "$hz" != "$HOME/.local/share/hertzon" ]; then
    say "NOTE: Hertzon in HERTZON_HOME is $now, not $HERTZON. Update it yourself"
  elif pgrep -u "$(id -u)" -f "$hz/.venv/bin/" >/dev/null; then
    say "NOTE: Hertzon is open or solving. Stop it and run this again to get $HERTZON (now $now)"
  elif may_update Hertzon "${now:-of an unknown version}" "$HERTZON"; then
    say "Hertzon $HERTZON (now $now)"
    tmp="$(mktemp -d)"
    if [ -n "$mirror" ]; then cp "$mirror/files/Hertzon-$HERTZON-linux-offline.tar.gz" "$tmp/h.tgz"
    else fetch "https://github.com/c8501024/Hertzon/releases/download/v$HERTZON/Hertzon-$HERTZON-linux.tar.gz" "$tmp/h.tgz"; echo "$HERTZON_SHA  $tmp/h.tgz" | sha256sum -c --quiet; fi
    tar --no-same-owner -xzf "$tmp/h.tgz" -C "$tmp"
    "$tmp/Hertzon-$HERTZON/install.sh" </dev/null >"$tmp/log" 2>&1 || { tail -5 "$tmp/log"; exit 1; }    # without a terminal it asks for nothing, no password either
    rm -r "$tmp"
  fi
fi
start_menu
say "Test"; check || { say "What is MISSING is only switched off; the rest works, for example: rfsolve run my_filter.kicad_pcb --band 0.5:6 --solvers mom25d"; exit 1; }
if [ -n "${RFSOLVE_COMMAND:-}" ]; then say "Done. Try: rfsolve new my_filter"; else say "Done. Try: rfsolve check $(dirname "$here")/circuits/open-stub"; fi
