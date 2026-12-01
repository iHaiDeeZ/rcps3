#!/usr/bin/env bash
# Configure + build with logs (~/rpcs3-build/logs/{configure,build}.log) and an error summary.
#   rebuild-rpcs3.sh [clean]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
[ "${1:-}" = clean ] && rm -rf "$HOME/rpcs3-build/build/rpcs3"
# The normal build folder is the build that ships (docs/pgo.md): profile-guided + ThinLTO. A folder that exists
# keeps that by itself (configure-rpcs3.sh); one that is new - after "clean", or the first build - gets it here
# when the profile is there. Another folder (RPCS3_BUILD) is configured by whoever made it.
B="${RPCS3_BUILD:-$HOME/rpcs3-build/build/rpcs3}"
PROF="$HOME/rpcs3-build/pgo/rpcs3.profdata"
SHIP=()
if [ -z "${RPCS3_BUILD:-}" ] && [ ! -f "$B/CMakeCache.txt" ] && [ -f "$PROF" ]; then
    SHIP=(-DPS4_PGO=use "-DPS4_PGO_DATA=$PROF" -DPS4_LTO=thin)
fi
bash "$HERE/logrun.sh" configure bash "$HERE/configure-rpcs3.sh" "${SHIP[@]}" || { tail -40 "$HOME/rpcs3-build/logs/configure.log"; exit 1; }
bash "$HERE/logrun.sh" build bash "$HERE/build-rpcs3.sh" -k 0
L="$HOME/rpcs3-build/logs/build.log"
echo "build: PS4_PGO=$(sed -n 's/^PS4_PGO:[A-Z]*=//p' "$B/CMakeCache.txt") PS4_LTO=$(sed -n 's/^PS4_LTO:[A-Z]*=//p' "$B/CMakeCache.txt") (the build that ships: use, thin)"
tail -1 "$L"; echo "errors: $(grep -c 'error:' "$L")"
grep "error:" "$L" | sed 's/.*src\/rpcs3\///' | sort | uniq -c | sort -rn | head -${TOP:-60}
