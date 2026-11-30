#!/usr/bin/env bash
# Build RPCS3 for PS4 (run scripts/configure-rpcs3.sh first). Extra args go to ninja.
#   build-rpcs3.sh [ninja args...]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/ps4-env.sh"
ninja -C "${RPCS3_BUILD:-$PS4_BUILD_ROOT/build/rpcs3}" -j"${JOBS:-16}" "$@"
