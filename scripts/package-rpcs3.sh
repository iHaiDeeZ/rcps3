#!/usr/bin/env bash
# Package the PS4 RPCS3 build (after configure-rpcs3.sh + build-rpcs3.sh) as rpcs3, RPCS00001
# (IV0000-RPCS00001_00-RPCS300000000000.pkg).
#   RPCS3_VERSION=01.00 package-rpcs3.sh [upload]
# upload: puts the pkg in the console's /data/pkg (install it with GoldHEN's Package Installer)
# and removes the rpcs3 packages it supersedes there.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/ps4-env.sh"
BUILD="${RPCS3_BUILD:-$PS4_BUILD_ROOT/build/rpcs3}"
EBOOT="$BUILD/rpcs3/ps4/rpcs3_ps4_eboot/eboot.bin"
VERSION="${RPCS3_VERSION:-01.00}"
HOST="ftp://${PS4_HOST:-192.168.0.90}:${PS4_FTP_PORT:-2121}"

[ -f "$EBOOT" ] || { echo "missing $EBOOT: build first" >&2; exit 1; }
[[ "$VERSION" =~ ^[0-9][0-9]\.[0-9][0-9]$ ]] || { echo "version must look like 01.00" >&2; exit 1; }
STAGE="$PS4_BUILD_ROOT/build/rpcs3-stage"
rm -rf "$STAGE"
mkdir -p "$STAGE/sce_sys"
cp "$EBOOT" "$STAGE/eboot.bin"
# RPCS3_TWIN=<another build folder>: its executable goes in as eboot-twin.bin - the same source built another way
# (the plain build next to the profile-guided one, docs/pgo.md). The hook's "boot-exe twin <path>" starts a game in
# it, so two builds are compared on one install, start after start.
TWIN="${RPCS3_TWIN:-}"
if [ -n "$TWIN" ]; then
    [ -f "$TWIN/rpcs3/ps4/rpcs3_ps4_eboot/eboot.bin" ] || { echo "missing the twin's eboot.bin in $TWIN" >&2; exit 1; }
    cp "$TWIN/rpcs3/ps4/rpcs3_ps4_eboot/eboot.bin" "$STAGE/eboot-twin.bin"
fi
# what a build folder is, as the hook's "info" says it ("build ..."): PS4_PGO in its CMakeCache.txt
kind() {
    case "$(sed -n 's/^PS4_PGO:[A-Z]*=//p' "$1/CMakeCache.txt")" in
        use) echo profile-guided ;;
        generate) echo instrumented ;;
        *) echo plain ;;
    esac
}
# Say which build goes into the package: the one that ships is profile-guided + ThinLTO (docs/pgo.md), and a
# folder configured another way packages just as quietly.
LTO_KIND="$(sed -n 's/^PS4_LTO:[A-Z]*=//p' "$BUILD/CMakeCache.txt" 2>/dev/null || true)"
echo "packaging the $(kind "$BUILD")${LTO_KIND:++lto} build in $BUILD as v$VERSION" >&2
if [ "$(kind "$BUILD")" != profile-guided ] || [ "$LTO_KIND" != thin ]; then
    echo "NOTE: not the build that ships (profile-guided + ThinLTO) - fine for a test package, slower as a release" >&2
fi
cp "$HERE/../sce_sys/icon0.png" "$STAGE/sce_sys/"
echo "$VERSION" > "$STAGE/version.txt"
# RPCS3's per-game recommended settings (scripts/make-config-db.py), applied at boot as on desktop
cp "$HERE/../assets/config_database.txt" "$STAGE/config_database.txt"
# RPCS3's native UI images (button glyphs, spinner, fades): looked up in /app0/Icons/ui
mkdir -p "$STAGE/Icons"
cp -r "$PS4_BUILD_ROOT/src/rpcs3/bin/Icons/ui" "$STAGE/Icons/"
# PkgTool's pkg_build crashes ("Sequence contains no elements") on empty folders.
find "$STAGE" -type d -empty -delete
# Vulkan (RADV on GNM) runs under the plain homebrew identity (4.5 GiB of direct memory).
# "supports NEO mode" (param.sfo ATTRIBUTE 0x800000): a PS4 Pro runs the app in its own mode (CPU 2.13 GHz
# without Boost Mode, the full GPU); a base PS4 ignores it. v02.33 shipped with it and the Pro's GPU hung at
# Tekken 6's first 3D frame, so the regular package (v02.34+) leaves it out - with Boost Mode on a Pro runs
# RPCS3 at 2.13 GHz anyway - and RPCS3_NEO=1 makes the "-neo" test package (same build: it looks at
# sceKernelIsNeoMode at run time).
SFO_ATTR=0
[ "${RPCS3_NEO:-0}" = 1 ] && SFO_ATTR=0x800000
PKG="$(SFO_STYLE=plain SFO_ATTRIBUTE=$SFO_ATTR NO_RIGHT_SPRX=1 DOLPHIN_PS4_MODULES_DIR=/nonexistent "$HERE/make-pkg.sh" "$STAGE" RPCS00001 "RPCS3" "$VERSION" RPCS3 "$PS4_BUILD_ROOT/out" | tail -1)"
ls -la "$PKG"
# a copy next to the repo (E:\PS4 Projects\rpcs3\out), easy to find from Windows; *.pkg is ignored by git
mkdir -p "$HERE/../out"
SUFFIX=""
[ "$SFO_ATTR" != 0 ] && SUFFIX="-neo"
cp "$PKG" "$HERE/../out/rpcs3-v$VERSION$SUFFIX.pkg"
# Keep the symbols of every packaged build: crash logs must be symbolized against the exact binary.
mkdir -p "$PS4_BUILD_ROOT/oelf"
cp "$BUILD/rpcs3/ps4/rpcs3_ps4_eboot/rpcs3_ps4.oelf" "$PS4_BUILD_ROOT/oelf/v$VERSION.oelf"
cp "$BUILD/bin/rpcs3_ps4" "$PS4_BUILD_ROOT/oelf/v$VERSION.elf"
if [ -n "$TWIN" ]; then
    # two executables: each one's symbols by its kind as well (tools/ps4hook.py picks v<version>-<build>.elf)
    cp "$BUILD/bin/rpcs3_ps4" "$PS4_BUILD_ROOT/oelf/v$VERSION-$(kind "$BUILD").elf"
    cp "$TWIN/bin/rpcs3_ps4" "$PS4_BUILD_ROOT/oelf/v$VERSION-$(kind "$TWIN").elf"
    cp "$TWIN/rpcs3/ps4/rpcs3_ps4_eboot/rpcs3_ps4.oelf" "$PS4_BUILD_ROOT/oelf/v$VERSION-$(kind "$TWIN").oelf"
    echo "twin: eboot.bin is the $(kind "$BUILD") build, eboot-twin.bin the $(kind "$TWIN") one"
fi
if [ "${1:-}" = upload ]; then
    # Only the current rpcs3 package in the installer list (older test builds are rebuildable)
    for old in $(curl -s --max-time 30 --list-only "$HOST/data/pkg/" | grep -E '^IV0000-RPCS00001_00-.*\.pkg$|^rpcs3-v.*\.pkg$' || true); do
        curl -s --max-time 30 -Q "DELE /data/pkg/$old" "$HOST/" >/dev/null && echo "removed old $old"
    done
    curl -sS -T "$PKG" "$HOST/data/pkg/rpcs3-v$VERSION.pkg"
    echo "uploaded rpcs3-v$VERSION.pkg"
fi
