#!/usr/bin/env python3
"""spudump.py [--ip IP] <spu id as the hook's "spu" prints it> <start hex> <length hex> [out.bin]

An SPU thread's local storage through the hook's peek-spu, disassembled (read-only). With out.bin the raw bytes are
saved as well. The code at an address can change from one look to the next: SPURS and job managers load modules.
"""
import re
import struct
import sys

import ps4hook
from spu_dis import dis

args = sys.argv[1:]
ip = ps4hook.DEFAULT_IP
if args[:1] == ["--ip"]:
    ip, args = args[1], args[2:]
if len(args) < 3:
    sys.exit(__doc__)
sid, start, length = args[0], int(args[1], 16), int(args[2], 16)
hook = ps4hook.Hook(ip, timeout=60)
raw = b""
pos = start
while pos < start + length:
    n = min(1024, start + length - pos)
    for line in hook.cmd("peek-spu %s 0x%x %d" % (sid, pos, n)).splitlines():
        m = re.match(r"([0-9a-f]{5,8}):(.*)", line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        for i, word in enumerate(m.group(2).split()):
            if word.startswith("-"):
                print("%05x --------" % (addr + i * 4))
                raw += b"\0\0\0\0"
                continue
            w = int(word, 16)
            raw += struct.pack(">I", w)
            print("%05x %08x  %s" % (addr + i * 4, w, dis(addr + i * 4, w)))
    pos += n
hook.close()
if len(args) > 3:
    open(args[3], "wb").write(raw)
