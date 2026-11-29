#!/usr/bin/env python3
"""spumix.py <spu cache .dat> [entry addresses hex ...]

The instruction mix of the SPU programs in an RPCS3 SPU cache (/data/rpcs3/cache/cache/<title>/<ppu-...>/
spu-<block size>-v1-tane.dat: records of u16 crc, u16 words, u32 address, the words). With addresses: the mix of the
programs that start there (the profiler's "spu 0x04778" names are entry addresses). Static counts, not run time.
"""
import collections
import struct
import sys

from spu_dis import dis

FP = {"fa", "fs", "fm", "fma", "fnms", "fms", "frest", "frsqest", "fi", "cflts", "cfltu", "csflt", "cuflt", "fceq",
      "fcgt", "fcmeq", "fcmgt", "dfa", "dfs", "dfm", "dfma", "dfms", "dfnms", "dfnma", "fesd", "frds"}

if len(sys.argv) < 2:
    sys.exit(__doc__)
data = open(sys.argv[1], "rb").read()
hot = {int(x, 16) for x in sys.argv[2:]}
pos = 0
records = []
while pos + 8 <= len(data):
    crc, size, addr = struct.unpack_from(">HHI", data, pos)
    if size == 0 or pos + 8 + size * 4 > len(data):
        break
    records.append((addr, data[pos + 8: pos + 8 + size * 4]))
    pos += 8 + size * 4
print("%d programs, %d instructions, read %d of %d bytes" % (len(records), sum(len(w) // 4 for a, w in records), pos, len(data)))


def mix(recs, title):
    count = collections.Counter()
    total = 0
    for addr, words in recs:
        for i in range(0, len(words), 4):
            w = struct.unpack_from(">I", words, i)[0]
            count[dis(addr + i, w).split()[0]] += 1
            total += 1
    fp = sum(v for k, v in count.items() if k in FP)
    print("== %s: %d programs, %d instructions; floating point %.1f%%" % (title, len(recs), total, 100.0 * fp / max(total, 1)))
    print("   " + ", ".join("%s %.1f%%" % (k, 100.0 * v / total) for k, v in count.most_common(34)))
    print("   floating point: " + ", ".join("%s %.2f%%" % (k, 100.0 * count[k] / total) for k in sorted(FP, key=lambda k: -count[k]) if count[k]))


mix(records, "all")
if hot:
    mix([r for r in records if r[0] in hot], "the given entries")
    for a in sorted(hot):
        recs = [r for r in records if r[0] == a]
        if recs:
            mix(recs, "0x%x" % a)
