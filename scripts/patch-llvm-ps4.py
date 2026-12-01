#!/usr/bin/env python3
"""PS4 changes to LLVM's Support library (scripts/build-llvm.sh runs this on the source tree).

The PS4 runs a FreeBSD kernel, but its userland has none of the FreeBSD headers or sysctl
interfaces LLVM's FreeBSD code paths use (osreldate.h, sys/cpuset.h, sys/user.h, statvfs flags,
terminal ioctls). Those paths are switched to LLVM's generic Unix code for __PS4__, the same way
the toolchain treats libc++. Idempotent: a file that already mentions __PS4__ is left alone.

    patch-llvm-ps4.py <llvm-project source dir>
"""
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "llvm" / "lib" / "Support" / "Unix"


def patch(name, edits):
    path = root / name
    text = path.read_text()
    if "__PS4__" in text:
        print(f"{name}: already patched")
        return
    for old, new, count in edits:
        found = text.count(old)
        if found != count and not (count == 0 and found > 0):
            sys.exit(f"{name}: expected {count or 'some'} of {old!r}, found {found}")
        text = text.replace(old, new)
    path.write_text(text)
    print(f"{name}: patched")


NOT_PS4 = "(defined(__FreeBSD__) && !defined(__PS4__))"

patch("Path.inc", [
    # is_local(): no mount table to ask; the PS4's own storage is local
    ("#elif defined(__MVS__)\n  // The file system can have an arbitrary structure on z/OS",
     "#elif defined(__PS4__)\n  return true;\n#elif defined(__MVS__)\n  // The file system can have an arbitrary structure on z/OS", 1),
    ("defined(__FreeBSD__)", NOT_PS4, 0),  # 0: every one
])

patch("Threading.inc", [
    # FreeBSD's condvar.h problem doesn't apply: <sys/user.h> isn't included on the PS4
    ("#ifndef __FreeBSD__\n", "#if !defined(__FreeBSD__) || defined(__PS4__)\n", 1),
    # thread names through sysctl(KERN_PROC), CPU counts through cpuset_getaffinity
    ("#if defined(__FreeBSD__) || defined(__FreeBSD_kernel__)\n",
     f"#if {NOT_PS4} || defined(__FreeBSD_kernel__)\n", 2),
    ("#if defined(__FreeBSD__)\n", f"#if {NOT_PS4}\n", 1),
])

patch("Process.inc", [
    # no terminals: TIOCGWINSZ isn't defined by the PS4 headers
    ("#if defined(HAVE_SYS_IOCTL_H) && !defined(__sun__)\n",
     "#if defined(HAVE_SYS_IOCTL_H) && !defined(__sun__) && defined(TIOCGWINSZ) && !defined(__PS4__)\n", 1),
])


def patch_once(rel, old, new, marker):
    """One replacement in a file outside Support/Unix; `marker` (part of `new`) says it is done."""
    path = Path(sys.argv[1]) / rel
    text = path.read_text()
    if marker in text:
        print(f"{path.name}: already patched")
        return
    if text.count(old) != 1:
        sys.exit(f"{path.name}: expected one {old!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new))
    print(f"{path.name}: patched")


# RuntimeDyld, the JIT's linker (v03.00). While an object is loaded it keeps a list of relocations for every symbol
# another object defines, and each list had room for 64 entries inside it: 2,600 bytes a symbol. RPCS3's PPU
# compile makes one module per JIT instance that names every function of the instance (the symbol resolver's
# table): 484,074 and 443,103 symbols in Dark Sector's two, 981,498 functions in ASURA'S WRATH. Linking that object
# took 1.2 GiB for three seconds - on a console whose heap is 1 GiB - and v02.94 ended in "out of memory" 16 minutes
# into Dark Sector's first compile (docs/hook.md). Nearly every symbol has one relocation; the rest grow as any
# vector does.
patch_once("llvm/lib/ExecutionEngine/RuntimeDyld/RuntimeDyldImpl.h",
           "  typedef SmallVector<RelocationEntry, 64> RelocationList;\n",
           "  // rpcs3 (PS4): 1 entry inline, was 64 - 2,600 bytes for every symbol another object defines, 1.2 GiB\n"
           "  // while the object with RPCS3's symbol resolver table is loaded (scripts/patch-llvm-ps4.py)\n"
           "  typedef SmallVector<RelocationEntry, 1> RelocationList;\n",
           "rpcs3 (PS4): 1 entry inline")
