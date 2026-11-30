"""push_exe.py <console ip> <name> <build folder>     put a build's executable on the console as a test build
push_exe.py <console ip> --list                     what is there
push_exe.py <console ip> --remove <name> [...]      take test builds away again

A test build needs no install (docs/pgo.md, "Test builds without an install"): its executable goes to
/data/rpcs3/exe/<name>.bin by FTP, and the hook's "boot-exe /data/rpcs3/exe/<name>.bin <game path>" starts a game
in it (tools/ab_twin.py --exe <name> does that). The installed package is not touched; a start from the PS4's menu
is the installed build as before.

<build folder> is a folder under ~/rpcs3-build/build (rpcs3, rpcs3-x1, ...) or a full path. The build's symbols are
kept as ~/rpcs3-build/oelf/v<version>-<label>.elf, where <version> is the installed package's (asked from the hook,
if the app runs) and <label> what the build calls itself (PS4_BUILD_LABEL, else plain / profile-guided), so that
ps4hook.py's "top" finds them for the running build.
"""
import ftplib, os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook

WSL = r"\\wsl.localhost\Ubuntu\home\shiro\rpcs3-build" if os.name == "nt" else os.path.expanduser("~/rpcs3-build")
DIR = "/data/rpcs3/exe"


def ftp(ip):
    f = ftplib.FTP()
    f.connect(ip, 2121, timeout=120)
    f.login()
    return f


def listing(ip):
    f = ftp(ip)
    rows = []
    try:
        f.retrlines("LIST " + DIR, rows.append)
    except ftplib.all_errors:
        pass
    f.quit()
    return [r for r in rows if r.split()[-1] not in (".", "..")]


def label_of(build):
    cache = open(os.path.join(build, "CMakeCache.txt"), encoding="utf-8", errors="replace").read()
    m = re.search(r"^PS4_BUILD_LABEL:[A-Z]*=(.*)$", cache, re.M)
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = re.search(r"^PS4_PGO:[A-Z]*=(.*)$", cache, re.M)
    kind = {"use": "profile-guided", "generate": "instrumented"}.get(m.group(1).strip() if m else "", "plain")
    lto = re.search(r"^PS4_LTO:[A-Z]*=thin$", cache, re.M)
    return kind + "+lto" if lto and kind != "instrumented" else kind


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ip = sys.argv[1]
    if sys.argv[2] == "--list":
        for r in listing(ip):
            print(r)
        return
    if sys.argv[2] == "--remove":
        f = ftp(ip)
        for name in sys.argv[3:]:
            try:
                f.delete("%s/%s.bin" % (DIR, name))
                print("removed %s/%s.bin" % (DIR, name))
            except ftplib.all_errors as e:
                print("%s: %s" % (name, e))
        left = []
        try:
            f.retrlines("NLST " + DIR, left.append)
        except ftplib.all_errors:
            pass
        if not [x for x in left if os.path.basename(x) not in (".", "..")]:
            try:
                f.rmd(DIR)
                print("removed the empty %s" % DIR)
            except ftplib.all_errors:
                pass
        f.quit()
        return
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    name, build = sys.argv[2], sys.argv[3]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        sys.exit("the name: letters, digits, - _ . only")
    if not os.path.isdir(build):
        build = os.path.join(WSL, "build", build)
    eboot = os.path.join(build, "rpcs3", "ps4", "rpcs3_ps4_eboot", "eboot.bin")
    elf = os.path.join(build, "bin", "rpcs3_ps4")
    if not os.path.isfile(eboot):
        sys.exit("no %s" % eboot)
    label = label_of(build)
    f = ftp(ip)
    try:
        f.mkd(DIR)
    except ftplib.all_errors:
        pass
    with open(eboot, "rb") as fh:
        f.storbinary("STOR %s/%s.bin" % (DIR, name), fh, blocksize=1 << 20)
    f.quit()
    # (the size from the listing: this server's SIZE answers with a text-mode count, larger than the file)
    size = [r.split()[4] for r in listing(ip) if r.split()[-1] == name + ".bin"]
    local = os.path.getsize(eboot)
    print("%s/%s.bin: %s bytes on the console, %d here%s; the build calls itself '%s'" % (
        DIR, name, size[0] if size else "?", local, "" if size and int(size[0]) == local else " - NOT THE SAME", label))
    version = ""
    try:
        h = ps4hook.Hook(ip, timeout=15)
        version = ps4hook.info_dict(h).get("version", "").strip()
        h.close()
    except Exception:
        pass
    if version:
        # a build without a name of its own says "profile-guided" / "plain" like the installed package's: its symbols
        # must not take the place of the package's (v<version>-profile-guided.elf), so they go by the pushed name
        own = label not in ("plain", "profile-guided", "instrumented", "plain+lto", "profile-guided+lto")
        dst = os.path.join(WSL, "oelf", "v%s-%s.elf" % (version, label if own else name))
        shutil.copyfile(elf, dst)
        print("symbols: %s%s" % (dst, "" if own else "  (no PS4_BUILD_LABEL: for ps4hook.py top, pass --elf with this file)"))
    else:
        print("symbols not kept: the app is not running, so the installed version is unknown (%s)" % elf)


if __name__ == "__main__":
    main()
