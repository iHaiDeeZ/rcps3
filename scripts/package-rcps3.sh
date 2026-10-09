#!/usr/bin/env bash
# Package the PS4 RPCS3 build (after configure-rpcs3.sh + build-rpcs3.sh) as rcps3, RCPS00001
# (IV0000-RCPS00001_00-RCPS300000000000.pkg).
#   RCPS3_VERSION=01.00 package-rcps3.sh [upload]
# upload: puts the pkg in the console's /data/pkg (install it with GoldHEN's Package Installer)
# and removes the rcps3 packages it supersedes there.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/ps4-env.sh"
BUILD="$PS4_BUILD_ROOT/build/rpcs3"
EBOOT="$BUILD/rpcs3/ps4/rcps3_eboot/eboot.bin"
VERSION="${RCPS3_VERSION:-01.00}"
HOST="ftp://${PS4_HOST:-192.168.0.90}:${PS4_FTP_PORT:-2121}"

[ -f "$EBOOT" ] || { echo "missing $EBOOT: build first" >&2; exit 1; }
[[ "$VERSION" =~ ^[0-9][0-9]\.[0-9][0-9]$ ]] || { echo "version must look like 01.00" >&2; exit 1; }
STAGE="$PS4_BUILD_ROOT/build/rcps3-stage"
rm -rf "$STAGE"
mkdir -p "$STAGE/sce_sys"
cp "$EBOOT" "$STAGE/eboot.bin"
cp "$HERE/../sce_sys/icon0.png" "$STAGE/sce_sys/"
echo "$VERSION" > "$STAGE/version.txt"
# RPCS3's native UI images (button glyphs, spinner, fades): looked up in /app0/Icons/ui
mkdir -p "$STAGE/Icons"
cp -r "$PS4_BUILD_ROOT/src/rpcs3/bin/Icons/ui" "$STAGE/Icons/"
# PkgTool's pkg_build crashes ("Sequence contains no elements") on empty folders.
find "$STAGE" -type d -empty -delete
# Vulkan (RADV on GNM) runs under the plain homebrew identity (4.5 GiB of direct memory).
PKG="$(SFO_STYLE=plain NO_RIGHT_SPRX=1 DOLPHIN_PS4_MODULES_DIR=/nonexistent "$HERE/make-pkg.sh" "$STAGE" RCPS00001 "rcps3" "$VERSION" RCPS3 "$PS4_BUILD_ROOT/out" | tail -1)"
ls -la "$PKG"
# a copy next to the repo (E:\PS4 Projects\rcps3\out), easy to find from Windows; *.pkg is ignored by git
mkdir -p "$HERE/../out"
cp "$PKG" "$HERE/../out/rcps3-v$VERSION.pkg"
# Keep the symbols of every packaged build: crash logs must be symbolized against the exact binary.
mkdir -p "$PS4_BUILD_ROOT/oelf"
cp "$BUILD/rpcs3/ps4/rcps3_eboot/rcps3.oelf" "$PS4_BUILD_ROOT/oelf/v$VERSION.oelf"
cp "$BUILD/bin/rcps3" "$PS4_BUILD_ROOT/oelf/v$VERSION.elf"
if [ "${1:-}" = upload ]; then
    # Only the current rcps3 package in the installer list (older test builds are rebuildable)
    for old in $(curl -s --max-time 30 --list-only "$HOST/data/pkg/" | grep -E '^IV0000-RCPS00001_00-.*\.pkg$|^rcps3-v.*\.pkg$' || true); do
        curl -s --max-time 30 -Q "DELE /data/pkg/$old" "$HOST/" >/dev/null && echo "removed old $old"
    done
    curl -sS -T "$PKG" "$HOST/data/pkg/rcps3-v$VERSION.pkg"
    echo "uploaded rcps3-v$VERSION.pkg"
fi
