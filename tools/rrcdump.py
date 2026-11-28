# RSX capture (.rrc.gz from the hook's "capture") inspector: what one frame really contains.
#   rrcdump.py <capture.rrc.gz> [draws to print] [--state] [--consts]
# Prints the memory blocks the frame uses (textures, fragment programs, ...), and per draw the inline vertex data decoded
# with the vertex formats in force, the shader/texture registers and the blocks the draw refers to.
#   --state   the render state at the first draws (surface, viewport, scissor, alpha test, blending, depth, culling)
#   --consts  every vertex program constant upload of the frame (NV4097_SET_TRANSFORM_CONSTANT_LOAD + data)
# Written for Grand Theft Auto IV's black picture (v02.70): the capture showed a complete, valid frame (artwork quads,
# text glyphs, an orthographic matrix at constants 256-259), so the fault was not in what the game sent.
# Note: taking a capture pauses the emulation ("Press and hold the START button to resume"): hold start ~2 s afterwards.
import collections
import gzip
import struct
import sys

args = [a for a in sys.argv[1:] if not a.startswith("--")]
flags = {a for a in sys.argv[1:] if a.startswith("--")}
if not args:
    sys.exit(__doc__ or "rrcdump.py <capture.rrc.gz> [draws to print] [--state] [--consts]")
data = gzip.open(args[0], "rb").read()
show = int(args[1]) if len(args) > 1 else 6
pos = 0


def raw(n):
    global pos
    b = data[pos:pos + n]
    pos += n
    return b


def u32():
    return struct.unpack_from("<I", raw(4))[0]


def u64():
    return struct.unpack_from("<Q", raw(8))[0]


def vle():
    global pos
    r = 0
    s = 0
    while True:
        b = data[pos]
        pos += 1
        r |= (b & 0x7f) << s
        s += 7
        if not b & 0x80:
            return r


def fl(v):
    return struct.unpack(">f", struct.pack(">I", v))[0]


# rsx::frame_capture_data (Emu/RSX/Capture/rsx_replay.h, version 6): maps are (struct, u64 id) pairs
magic, ver, le = u32(), u32(), u32()
print("magic %08x version %d LE %d, %d bytes" % (magic, ver, le, len(data)))
n = vle()
raw(n * (432 + 8))
print("tile states", n)
n = vle()
memory_map = {}
for i in range(n):
    offset, location, data_state = struct.unpack_from("<IIQ", raw(16))
    memory_map[u64()] = (offset, location, data_state)
n = vle()
blocks = {}
total = 0
for i in range(n):
    size = vle()
    b = raw(size)
    total += size
    blocks[u64()] = b
print("memory blocks %d (%d KiB of data in %d pieces)" % (len(memory_map), total >> 10, len(blocks)))
n = vle()
display = raw(n * (132 + 8))
if n:
    count = struct.unpack_from("<I", display, 128)[0]
    print("display buffers:", ", ".join("%ux%u pitch %u at local 0x%x" % struct.unpack_from("<4I", display, k * 16) for k in range(min(count, 8))))
n = vle()
commands = []
for i in range(n):
    first, second = u32(), u32()
    m = vle()
    states = [u64() for _ in range(m)]
    u64()
    u64()
    commands.append((first, second, states))
print("commands", n)

print("\nmemory blocks (location 0 = local, 1 = main; RSX offsets):")
seen = collections.defaultdict(list)
for key, (offset, location, ds) in memory_map.items():
    seen[(location, offset)].append(ds)
for (location, offset), ids in sorted(seen.items()):
    b = blocks.get(ids[0], b"")
    print("  loc %x offset %08x size %7d  nonzero bytes %7d  head %s%s" % (
        location, offset, len(b), sum(1 for x in b if x), b[:16].hex(), "  (%d states)" % len(ids) if len(ids) > 1 else ""))

TYPES = {1: ("s1", 2), 2: ("f", 4), 3: ("sf", 2), 4: ("ub", 1), 5: ("s32k", 2), 6: ("cmp", 4), 7: ("ub256", 1)}
STATE = [(0x200, "surface clip horizontal"), (0x204, "surface clip vertical"), (0x208, "surface format"), (0x20c, "pitch A"),
         (0x210, "color A offset"), (0x214, "zeta offset"), (0x220, "color target"), (0x22c, "pitch Z"), (0x304, "alpha test"),
         (0x308, "alpha func"), (0x30c, "alpha ref"), (0x310, "blend enable"), (0x314, "blend sfactor"), (0x318, "blend dfactor"),
         (0x320, "blend equation"), (0x324, "color mask"), (0x328, "stencil test"), (0x8c0, "scissor horizontal"),
         (0x8c4, "scissor vertical"), (0xa00, "viewport horizontal"), (0xa04, "viewport vertical"), (0xa20, "viewport offset x"),
         (0xa24, "viewport offset y"), (0xa28, "viewport offset z"), (0xa30, "viewport scale x"), (0xa34, "viewport scale y"),
         (0xa38, "viewport scale z"), (0xa6c, "depth func"), (0xa70, "depth mask"), (0xa74, "depth test"), (0x1830, "cull face"),
         (0x1834, "front face"), (0x183c, "cull face enable"), (0x1d88, "shader window"), (0x1d94, "clear surface")]

regs = {}
consts = {}
load = 0
uploads = []
draws = []
inline = None
begin = 0
cur_reg = None
cur_inc = 1


def setreg(reg, value, states, index):
    global inline, load, begin
    regs[reg] = value
    a = reg << 2
    if a == 0x1808:
        if value:
            inline = []
            begin = value
        else:
            if inline is not None:
                draws.append((dict(regs), inline, states, begin))
            inline = None
    elif a == 0x1818 and inline is not None:
        inline.append(value)
    elif a == 0x1efc:
        load = value
    elif 0x1f00 <= a < 0x1f80:
        k = (a - 0x1f00) // 4
        consts[load * 4 + k] = value
        if k % 4 == 3:
            c = load + k // 4
            uploads.append((index, len(draws), c, tuple(fl(consts.get(c * 4 + j, 0)) for j in range(4))))


for index, (first, second, states) in enumerate(commands):
    if first == 0:
        if cur_reg is not None:
            setreg(cur_reg, second, states, index)
            if cur_inc:
                cur_reg += 1
        continue
    reg = (first & 0xfffc) >> 2
    cur_inc = 0 if (first & 0x40000000) else 1
    setreg(reg, second, states, index)
    cur_reg = reg + cur_inc

print("\ndraws: %d, with inline vertex data: %d" % (len(draws), sum(1 for d in draws if d[1])))
shown = 0
for di, (r, inl, states, prim) in enumerate(draws):
    if shown >= show and di != len(draws) - 1:
        continue
    shown += 1
    formats = []
    for i in range(16):
        v = r.get((0x1740 >> 2) + i, 0)
        size, typ = (v >> 4) & 0xf, v & 0xf
        if size:
            formats.append((i, size, typ))
    blob = b"".join(struct.pack(">I", w) for w in inl)
    vsize = sum(s * TYPES.get(t, ("?", 4))[1] for _, s, t in formats)
    print("\ndraw %d: primitive %d, %d inline words, formats %s, vertex %d bytes%s" % (
        di, prim, len(inl), [(i, s, TYPES.get(t, ("?",))[0]) for i, s, t in formats], vsize,
        " -> %g vertices" % (len(blob) / vsize) if vsize and inl else ""))
    print("   shader program %08x control %08x | texture 0 offset %08x format %08x size %08x | alpha test %x func %x ref %x, blend %x" % (
        r.get(0x8e4 >> 2, 0), r.get(0x1d60 >> 2, 0), r.get(0x1a00 >> 2, 0), r.get(0x1a04 >> 2, 0), r.get(0x1a18 >> 2, 0),
        r.get(0x304 >> 2, 0), r.get(0x308 >> 2, 0), r.get(0x30c >> 2, 0), r.get(0x310 >> 2, 0)))
    o = 0
    vi = 0
    while inl and vsize and o + vsize <= len(blob) and vi < 4:
        parts = []
        p = o
        for i, s, t in formats:
            name, w = TYPES.get(t, ("?", 4))
            if name == "f":
                parts.append("a%d (%s)" % (i, ", ".join("%.3f" % x for x in struct.unpack_from(">%df" % s, blob, p))))
            else:
                parts.append("a%d %s" % (i, blob[p:p + s * w].hex()))
            p += s * w
        print("   v%d: %s" % (vi, " | ".join(parts)))
        o += vsize
        vi += 1
    toff = r.get(0x1a00 >> 2, 0)
    tloc = (r.get(0x1a04 >> 2, 0) & 3) - 1
    for key in states:
        if key in memory_map:
            off, loc, ds = memory_map[key]
            b = blocks.get(ds, b"")
            tag = "(texture 0)" if (off == toff and loc == tloc) else ("(fragment program)" if off == (r.get(0x8e4 >> 2, 0) & ~3) else "")
            print("   uses block loc %x offset %08x size %d nonzero %d %s" % (loc, off, len(b), sum(1 for x in b if x), tag))

if "--state" in flags and draws:
    for di in sorted({0, min(4, len(draws) - 1)}):
        r = draws[di][0]
        print("\nstate at draw %d:" % di)
        for a, name in STATE:
            v = r.get(a >> 2)
            if v is not None:
                print("  %04x %-24s %08x%s" % (a, name, v, "  (%.4f)" % fl(v) if 0xa20 <= a < 0xa40 else ""))

if "--consts" in flags:
    print("\nvertex constant uploads: %d" % len(uploads))
    for index, d, c, vals in uploads[:64]:
        print("  command %6d (before draw %d): c[%d] = (%s)" % (index, d, c, ", ".join("%.5f" % x for x in vals)))
    if len(uploads) > 64:
        print("  ... %d more" % (len(uploads) - 64))
