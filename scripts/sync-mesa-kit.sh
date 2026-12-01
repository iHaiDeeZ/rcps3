#!/usr/bin/env bash
# The Mesa tree (~/rpcs3-build/src/mesa) at ps4-kit's level, from v03.06: fast-forwarded to the kit's Mesa
# branch - Mesa 26.0.8 with the kit's 34 PS4 patches, the first 13 of which are what seed-build-tree.sh
# copies from Crema's tree (github.com/iHaiDeeZ/ps4-kit has them as gpu/mesa-patches) - and then this repo's
# own patches on top (patches/mesa/*.patch). The GNM layer stays this repo's port/mesa/ac_ps4_drm.c, which
# build-mesa.sh copies over the tree's own; so run build-mesa.sh afterwards.
#   sync-mesa-kit.sh [the kit's Mesa tree]     (default ~/ps4kit-build/src/mesa; it is only read)
# The state before the first sync keeps the tag pre-kit-sync.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/ps4-env.sh"
MESA="$PS4_BUILD_ROOT/src/mesa"
KIT="${1:-$HOME/ps4kit-build/src/mesa}"
KIT_COMMIT=4f1149aa21847922ccad9ce0118e3130a56b1d35   # "PS4: tessellation - the factor ring ..." (kit patch 0034)

cd "$MESA"
# the only change allowed in the working tree: the GNM layer file build-mesa.sh copied in
if git status --short | grep -v ' src/amd/common/ac_ps4_drm.c$' | grep -q .; then
    echo "the Mesa tree has changes of its own:"; git status --short; exit 1
fi
git checkout -q -- src/amd/common/ac_ps4_drm.c
if ! git merge-base --is-ancestor "$KIT_COMMIT" HEAD 2>/dev/null; then
    git tag pre-kit-sync HEAD 2>/dev/null || true
    git fetch -q "$KIT" "$KIT_COMMIT" 2>/dev/null || git fetch -q "$KIT" ps4-kit
    git merge -q --ff-only "$KIT_COMMIT"
    echo "fast-forwarded to the kit's $(git log --oneline -1 "$KIT_COMMIT" | cut -c1-80)"
fi
for p in "$HERE"/../patches/mesa/*.patch; do
    [ -e "$p" ] || continue
    # (already in the tree: the patch comes off cleanly in reverse)
    if git apply --reverse --check "$p" 2>/dev/null; then
        echo "already there: $(basename "$p")"
    else
        git am -q "$p" && echo "applied: $(basename "$p")"
    fi
done
git log --oneline "$KIT_COMMIT"~1..HEAD | cut -c1-110
