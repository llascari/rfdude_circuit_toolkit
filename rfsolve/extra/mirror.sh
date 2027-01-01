#!/bin/bash
# Keep a private copy of everything that install.sh fetches, for the day when a project, its history or GitHub is not there. Safe to repeat; made to run every night.
#   mirror.sh FOLDER                              make or renew the copy: Git repositories, release files, Python packages, Qucs-RFlayout. A few GB
#   RFSOLVE_MIRROR=FOLDER rfsolve/install.sh      install from the copy alone, without the internet
# It never deletes: a commit that was in the copy once stays, also if its authors rewrite their history. Python packages fit the Python of the computer that runs this.
# The programs belong to their authors, each with a licence of its own. This is a safety copy for yourself; read the licences before you give it to others.
set -uo pipefail
to="${1:?the folder for the copy, for example ~/mirror}"
here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
home="${RFSOLVE_HOME:-$HOME/.local/share/rfsolve}"
export PATH="$HOME/.local/bin:/usr/bin:$PATH" GIT_TERMINAL_PROMPT=0
unset PYTHONPATH VIRTUAL_ENV
mkdir -p "$to/git" "$to/files" "$to/python" && to="$(cd "$to" && pwd)" || exit 1
exec 9>"$to/lock"; flock -n 9 || { echo "Another one is working in $to" >&2; exit 1; }
good=0; bad=0
result() { if [ "$1" = 0 ]; then good=$((good + 1)); else bad=$((bad + 1)); echo "FAILED mirror: $2"; fi; }
eval "$(grep -oE '(^|[[:space:]])[A-Z0-9_]+=[0-9A-Za-z.]+(;|[[:space:]]|$)' "$here/install.sh" | grep -E '(CRF|HERTZON|EMERGE|_SHA|_ALL)=' | tr -d ';')"

# ---- Git repositories: what we install, and the sources of the programs that come as finished files
repository() {      # owner/name [commit that must be there]
  local r="$to/git/$1.git" ref
  [ -d "$r" ] || { git init -q --bare "$r" && git -C "$r" config uploadpack.allowAnySHA1InWant true && git -C "$r" config uploadpack.allowFilter true && git -C "$r" config gc.pruneExpire never; }
  git -C "$r" fetch -q --force --no-auto-gc "https://github.com/$1" '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*' || return 1
  if [ -n "${2:-}" ] && ! git -C "$r" cat-file -e "$2^{commit}" 2>/dev/null; then git -C "$r" fetch -q "https://github.com/$1" "$2" || return 1; fi
  [ -z "${2:-}" ] || git -C "$r" update-ref "refs/kept/$2" "$2" || return 1
  git -C "$r" for-each-ref --format='create refs/kept/%(objectname) %(objectname)' refs/heads refs/tags | sort -u | while read -r _ ref id; do    # a name for each tip that ever was
    git -C "$r" show-ref -q --verify "$ref" || git -C "$r" update-ref "$ref" "$id"; done
  git -C "$r" symbolic-ref HEAD "$(git ls-remote --symref "https://github.com/$1" HEAD | awk '/^ref:/{print $2; exit}')"
}
while read -r name commit; do repository "$name" "$commit"; result $? "repository $name"; done <<EOF
erdarnel/mom25d $MOM25D_ALL
0xSufi/fieldforge $FIELDFORGE_ALL
NBalciunas/kicad-rfsim $RFSIM_ALL
thomaslepoix/Qucs-RFlayout $RFLAYOUT_ALL
FennisRobert/EMerge
thliebig/openEMS-Project
thliebig/openEMS
thliebig/CSXCAD
thliebig/fparser
thliebig/AppCSXCAD
thliebig/QCSXCAD
thliebig/CTB
c8501024/Hertzon
c8501024/hertzon-mom
potatobeanradio/circuitRF
VolkerMuehlhaus/gds2sim
ra3xdh/qucs_s
ra3xdh/qucsator_rf
EOF

# ---- release files of the tested versions, checked with the checksums of install.sh
file() {            # name, address, sha256 or ""
  [ -s "$to/files/$1" ] || { curl -fsSL --retry 3 -o "$to/files/$1.new" "$2" && mv "$to/files/$1.new" "$to/files/$1" || return 1; }
  [ -z "$3" ] || echo "$3  $to/files/$1" | sha256sum -c --quiet
}
file "circuitRF-$CRF-linux-x64.tar.gz" "https://github.com/potatobeanradio/circuitRF/releases/download/$CRF/circuitRF-$CRF-linux-x64.tar.gz" "$CRF_SHA"; result $? "circuitRF $CRF"
file "Hertzon-$HERTZON-linux.tar.gz" "https://github.com/c8501024/Hertzon/releases/download/v$HERTZON/Hertzon-$HERTZON-linux.tar.gz" "$HERTZON_SHA"; result $? "Hertzon $HERTZON"
file "Hertzon-$HERTZON-linux-offline.tar.gz" "https://github.com/c8501024/Hertzon/releases/download/v$HERTZON/Hertzon-$HERTZON-linux-offline.tar.gz" ""; result $? "Hertzon $HERTZON with its packages"

# ---- Python packages: exactly those that are installed here, and what builds the ones that come as source
packages() { "$1/bin/pip" freeze 2>/dev/null | grep -v ' @ ' > "$to/python/$2.txt" && [ -s "$to/python/$2.txt" ] && "$1/bin/pip" download -q --disable-pip-version-check --only-binary :all: -d "$to/python" -r "$to/python/$2.txt"; }
packages "$home/main" main && "$home/main/bin/pip" download -q --disable-pip-version-check -d "$to/python" setuptools wheel pip; result $? "Python packages of mom25d and Fieldforge"
if [ "$(cat "$home/emerge/.version" 2>/dev/null)" = "$EMERGE" ]; then
  packages "$home/emerge" emerge; result $? "Python packages of EMerge"
  py="$(dirname "$(dirname "$(readlink -f "$home/emerge/bin/python")")")"               # EMerge needs Python 3.13, which the system may not have
  [ -s "$to/files/python-3.13.tar.gz" ] || { tar -czf "$to/files/python-3.13.new" -C "$(dirname "$py")" "$(basename "$py")" && mv "$to/files/python-3.13.new" "$to/files/python-3.13.tar.gz"; }; result $? "Python 3.13"
fi

# ---- Qucs-RFlayout, as it was built here
if [ -e "$home/rflayout/bin/qucsrflayout" ] && command -v nix >/dev/null; then
  built="$(readlink -f "$home/rflayout")"
  said="$(nix --extra-experimental-features 'nix-command flakes' copy --to "file://$to/nix" "$built" 2>&1)" && echo "$built" > "$to/nix/qucsrflayout"; result $? "Qucs-RFlayout: $(tail -n 1 <<< "$said")"
fi
date -Is > "$to/renewed"
echo "$(du -sh "$to" | cut -f1) in $(ls "$to/git"/* -d | wc -l) owners' repositories, $(ls "$to/files" | wc -l) release files, $(ls "$to/python" | grep -cv txt) Python packages"
echo "$good passed"
[ "$bad" = 0 ]
