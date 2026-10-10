#!/usr/bin/env bash
# One-time: create ~/rpcs3-build from copies of Crema's build tree (libc++ 21 sysroot with the libc
# overlay and prebuilt libraries, the patched Mesa source and its host tools), so this port never
# writes into ~/cemups4-build or ~/dolphinps4-build. Mesa is then rebuilt here (build-mesa.sh) so
# the GPU driver's logs go to /data/rpcs3/gpu.
set -euo pipefail
CRM="${CRM:-$HOME/cemups4-build}"
PSB="${PSB:-$HOME/rpcs3-build}"
mkdir -p "$PSB/src" "$PSB/build" "$PSB/out" "$PSB/logs" "$PSB/oelf"
for d in sysroot host-compat host-tools mesa-venv src/mesa src/libdrm; do
    [ -e "$PSB/$d" ] || cp -a "$CRM/$d" "$PSB/$d"
done
# Space-free path to this repo: toolchain flags (linker script paths) break on "PS4 Projects".
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -e "$HOME/rpcs3" ] || ln -s "$REPO" "$HOME/rpcs3"
du -sh "$PSB"/* 2>/dev/null
