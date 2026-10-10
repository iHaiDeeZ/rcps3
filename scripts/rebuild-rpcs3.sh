#!/usr/bin/env bash
# Configure + build with logs (~/rpcs3-build/logs/{configure,build}.log) and an error summary.
#   rebuild-rpcs3.sh [clean]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
[ "${1:-}" = clean ] && rm -rf "$HOME/rpcs3-build/build/rpcs3"
bash "$HERE/logrun.sh" configure bash "$HERE/configure-rpcs3.sh" || { tail -40 "$HOME/rpcs3-build/logs/configure.log"; exit 1; }
bash "$HERE/logrun.sh" build bash "$HERE/build-rpcs3.sh" -k 0
L="$HOME/rpcs3-build/logs/build.log"
tail -1 "$L"; echo "errors: $(grep -c 'error:' "$L")"
grep "error:" "$L" | sed 's/.*src\/rpcs3\///' | sort | uniq -c | sort -rn | head -${TOP:-60}
