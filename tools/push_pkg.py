"""push_pkg.py <console ip> <package file> [--keep-old]

Puts a package of this line (rpcs3-vXX.YY.pkg) into the console's /data/pkg, where GoldHEN's Package Installer
lists it, and removes the packages of this line it supersedes there. Nothing else in the folder is touched: not
the user's other packages, not another line's (rpcs3-ppu-*.pkg).

The upload goes to <name>.part (the installer lists *.pkg only), is read back and compared by MD5, and only then
gets its name - a transfer that broke leaves no package that looks whole. scripts/package-rpcs3.sh has an "upload"
of its own, but WSL's curl does not reach the console from here; this runs on Windows.

    python -B tools/push_pkg.py 192.168.0.90 out/rpcs3-v02.94.pkg
"""
import ftplib
import hashlib
import os
import re
import sys
import time

PORT = 2121
FOLDER = "/data/pkg"
OURS = re.compile(r"^(rpcs3-v\d\d\.\d\d(-neo)?\.pkg|IV0000-RPCS00001_00-.*\.pkg)$")


def connect(ip):
    f = ftplib.FTP()
    f.connect(ip, PORT, timeout=120)
    f.login()
    return f


def listing(f):
    """{name: size} of the folder"""
    rows = []
    f.retrlines("LIST " + FOLDER, rows.append)
    out = {}
    for r in rows:
        p = r.split(None, 8)
        if len(p) == 9 and not r.startswith("d"):
            out[p[8]] = int(p[4])
    return out


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep_old = "--keep-old" in sys.argv
    if len(args) != 2:
        sys.exit(__doc__)
    ip, path = args
    name = os.path.basename(path)
    if not OURS.match(name):
        sys.exit("%s is not a package name of this line (rpcs3-vXX.YY.pkg)" % name)
    size = os.path.getsize(path)
    local = md5_of(path)
    print("%s: %d bytes, md5 %s" % (name, size, local), flush=True)

    f = connect(ip)
    before = listing(f)
    part = name + ".part"
    if part in before:
        f.delete(FOLDER + "/" + part)
    t0 = time.time()
    with open(path, "rb") as fh:
        f.storbinary("STOR %s/%s" % (FOLDER, part), fh, blocksize=1 << 18)
    took = time.time() - t0
    print("%s: uploaded in %.0f s (%.0f MB/s)" % (ip, took, size / 1e6 / max(took, 0.01)), flush=True)

    # a new connection for the read-back: what the console has on its disk, not what a session remembers
    f.quit()
    f = connect(ip)
    there = listing(f).get(part)
    if there != size:
        sys.exit("%s: %s is %s bytes on the console, %d here - left as .part, nothing removed" % (ip, part, there, size))
    h = hashlib.md5()
    f.retrbinary("RETR %s/%s" % (FOLDER, part), h.update, blocksize=1 << 18)
    if h.hexdigest() != local:
        sys.exit("%s: read back with md5 %s, not %s - left as .part, nothing removed" % (ip, h.hexdigest(), local))
    print("%s: read back, md5 the same" % ip, flush=True)

    if name in before:
        f.delete(FOLDER + "/" + name)
    f.rename(FOLDER + "/" + part, FOLDER + "/" + name)
    if not keep_old:
        for old in sorted(before):
            if OURS.match(old) and old != name:
                f.delete(FOLDER + "/" + old)
                print("%s: removed the package it supersedes: %s" % (ip, old), flush=True)
    after = listing(f)
    f.quit()
    ours = sorted(n for n in after if OURS.match(n) or n.endswith(".part"))
    print("%s: %s now holds of this line: %s" % (ip, FOLDER, ", ".join("%s (%d bytes)" % (n, after[n]) for n in ours)), flush=True)
    others = len(after) - len(ours)
    gone = sorted(n for n in before if n not in after and not (OURS.match(n) or n.endswith(".part")))
    print("%s: %d other files in the folder, %s" % (ip, others, "all as before" if not gone else "MISSING: " + ", ".join(gone)), flush=True)


if __name__ == "__main__":
    main()
