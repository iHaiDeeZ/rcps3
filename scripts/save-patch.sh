#!/usr/bin/env bash
# Commit the work in ~/rcps3-build/src/rpcs3 (branch ps4) and export it as patches/rpcs3-ps4.patch
# against the upstream base recorded in patches/BASE.txt.
#   save-patch.sh "commit message"
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${RPCS3_SRC:-$HOME/rcps3-build/src/rpcs3}"
BASE="$(awk '/^base:/{print $2}' "$HERE/../patches/BASE.txt")"
git -C "$SRC" add -A
git -C "$SRC" diff --cached --quiet || git -C "$SRC" commit -q -m "${1:-PS4 port work}"
git -C "$SRC" diff "$BASE" HEAD > "$HERE/../patches/rpcs3-ps4.patch"
echo "patches/rpcs3-ps4.patch: $(grep -c '^diff --git' "$HERE/../patches/rpcs3-ps4.patch") files"
