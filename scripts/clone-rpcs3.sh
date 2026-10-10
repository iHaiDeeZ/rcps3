#!/usr/bin/env bash
# Clone upstream RPCS3 into the WSL build tree with only the submodules the PS4 build uses (no LLVM
# mirror - LLVM is cross-built from a release tarball by scripts/build-llvm.sh - no Qt, no Windows
# FFmpeg binaries).
set -euo pipefail
PSB="${PSB:-$HOME/rpcs3-build}"
mkdir -p "$PSB/src"
cd "$PSB/src"
[ -d rpcs3 ] || git clone https://github.com/RPCS3/rpcs3.git rpcs3
cd rpcs3
git log -1 --format='%H %ci %s'
git config -f .gitmodules --get-regexp '^submodule\..*\.path$' | awk '{print $2}' > /tmp/rpcs3-submodules.txt
cat /tmp/rpcs3-submodules.txt
skip='^3rdparty/(llvm/llvm|ffmpeg|qt|libsdl-org|OpenAL|discord-rpc|hidapi|libusb|opencv|feralinteractive|curl|cubeb|rtmidi|MoltenVK)'
grep -Ev "$skip" /tmp/rpcs3-submodules.txt | xargs -r git submodule update --init --depth 1 --
git submodule status
