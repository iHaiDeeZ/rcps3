#!/usr/bin/env python3
# SPU program -> C++ (RPCS3 SPUHLE.cpp), instruction for instruction with the semantics of RPCS3's
# SPU interpreter (so the verifier can compare exactly). Constants loaded with LQR from the job's
# data (shuffle masks) are folded into a "spec" variant, guarded at entry; a "gen" variant without
# them runs when the guard fails.
#   spu2cpp.py <name> <entry hex> <cache.dat> <cache offset> <words> <ls dump> > out.inc
import struct, sys

name, entry, cache, off, nwords, lsfile = sys.argv[1], int(sys.argv[2], 16), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
data = open(cache, 'rb').read()[off:off + nwords * 4]
words = [struct.unpack('>I', data[i:i + 4])[0] for i in range(0, len(data), 4)]
LS = open(lsfile, 'rb').read()
assert LS[entry:entry + len(data)] == data, 'LS dump does not hold this program'
lo, hi = entry, entry + 4 * len(words)

# --- decoding (RPCS3 SPUOpcodes.h table) ---
import re
import os
H = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dante', 'SPUOpcodes.h')).read()
tab = {}
for m, v, n in re.findall(r'\{ (\d+), (0x[0-9a-f]+), GET\((\w+)\) \}', H):
    m = int(m); v = int(v, 16)
    for i in range(1 << m): tab[(v << m) | i] = n

def sx(x, b): return x - (1 << b) if x & (1 << (b - 1)) else x

class Op:
    def __init__(s, pc, w):
        s.pc, s.w = pc, w
        s.n = tab.get(w >> 21, 'UNK')
        s.rt, s.ra, s.rb, s.rc, s.rt4 = w & 0x7f, (w >> 7) & 0x7f, (w >> 14) & 0x7f, w & 0x7f, (w >> 21) & 0x7f
        s.i7, s.i8, s.i10, s.i16, s.i18 = (w >> 14) & 0x7f, (w >> 14) & 0xff, (w >> 14) & 0x3ff, (w >> 7) & 0xffff, (w >> 7) & 0x3ffff
        s.si10, s.si16 = sx(s.i10, 10), sx(s.i16, 16)
        s.de = (w >> 18) & 3  # BI d/e bits (bits 12/13 of the RR instruction: (w>>18)&3 for ra field? checked below)

ops = [Op(lo + 4 * i, w) for i, w in enumerate(words)]

def btarget(op): return (op.pc + op.si16 * 4) & 0x3fffc

RRR = {'SHUFB', 'SELB', 'FMA', 'FNMS', 'FMS', 'MPYA'}
NOPS = {'NOP', 'LNOP', 'HBR', 'HBRR', 'HBRA', 'SYNC', 'DSYNC'}
COND = {'BRZ': 'w0({}) == 0', 'BRNZ': 'w0({}) != 0', 'BRHZ': 'h0({}) == 0', 'BRHNZ': 'h0({}) != 0'}

def dst(op):
    n = op.n
    if n in NOPS or n in COND or n in ('BR', 'BRA', 'BI', 'STQD', 'STQX', 'STQR', 'STQA'): return None
    if n in RRR: return op.rt4
    return op.rt

def srcs(op):
    n = op.n
    if n in RRR: return [op.ra, op.rb, op.rc]
    if n in COND: return [op.rt]
    if n in ('STQD',): return [op.rt, op.ra]
    if n in ('STQX',): return [op.rt, op.ra, op.rb]
    if n in ('STQR', 'STQA'): return [op.rt]
    if n == 'IOHL': return [op.rt]
    if n in ('IL', 'ILH', 'ILHU', 'ILA', 'FSMBI', 'LQR', 'LQA', 'BR', 'BRA') or n in NOPS: return []
    if n in ('BI',): return [op.ra]
    if n in ('LQD', 'AI', 'AHI', 'ANDI', 'ORI', 'XORI', 'SFI', 'CEQI', 'CGTI', 'CLGTI', 'CLGTBI', 'CEQBI', 'ANDBI', 'MPYUI',
             'ROTQBYI', 'SHLQBYI', 'ROTQMBYI', 'ROTI', 'ROTMAI', 'ROTMI', 'ROTHMI', 'SHLI', 'CWD', 'CHD', 'CBD',
             'XSBH', 'XSHW', 'GB', 'GBH', 'FSM', 'CNTB', 'FREST', 'CFLTS', 'CUFLT', 'CSFLT', 'CFLTU'):
        return [op.ra]
    return [op.ra, op.rb]

# --- constant propagation (SPU byte order, 16 bytes) ---
VAR = 'var'
def be(v): return bytes(v)
def splat32(x): return struct.pack('>I', x & 0xffffffff) * 4
def splat16(x): return struct.pack('>H', x & 0xffff) * 8

def const_eval(op, st, spec):
    n = op.n
    if n == 'LQR' and spec: a = (op.pc + op.si16 * 4) & 0x3fff0; return LS[a:a + 16]
    if n == 'IL': return splat32(op.si16)
    if n == 'ILH': return splat16(op.i16)
    if n == 'ILHU': return splat32(op.i16 << 16)
    if n == 'ILA': return splat32(op.i18)
    if n == 'IOHL':
        c = st.get(op.rt, VAR)
        if c == VAR: return VAR
        return bytes(x | y for x, y in zip(c, splat32(op.i16)))
    if n == 'FSMBI':
        return bytes(0xff if (op.i16 >> (15 - i)) & 1 else 0 for i in range(16))
    if (n == 'ORI' and op.si10 == 0) or (n in ('SHLQBYI', 'ROTQBYI') and op.i7 == 0):
        return st.get(op.ra, VAR)
    return VAR

succ = {}
for i, op in enumerate(ops):
    nxt = [op.pc + 4] if op.pc + 4 < hi else ['exit']
    t = None
    if op.n in COND: t = btarget(op); s = [t, nxt[0]]
    elif op.n == 'BR': t = btarget(op); s = [t]
    elif op.n == 'BRA': t = (op.si16 * 4) & 0x3fffc; s = [t]
    elif op.n == 'BI': s = ['exit']
    elif op.n in ('BRSL', 'BRASL', 'BISL', 'STOP', 'STOPD', 'UNK', 'RDCH', 'WRCH', 'RCHCNT', 'IRET', 'BISLED', 'BIZ', 'BINZ', 'BIHZ', 'BIHNZ'):
        raise SystemExit(f'unsupported {op.n} at {op.pc:#x}')
    else: s = nxt
    succ[op.pc] = [x if x == 'exit' or lo <= x < hi else 'exit' for x in s]

def propagate(spec):
    # IN[pc]: {reg: constant} for registers holding the same constant on every path (absent = varying)
    IN = {op.pc: None for op in ops}
    IN[lo] = {}
    work = [lo]
    while work:
        pc = work.pop()
        op = ops[(pc - lo) // 4]
        st = dict(IN[pc])
        d = dst(op)
        if d is not None:
            v = const_eval(op, IN[pc], spec)
            if v == VAR: st.pop(d, None)
            else: st[d] = v
        for s in succ[pc]:
            if s == 'exit': continue
            if IN[s] is None:
                IN[s] = st; work.append(s); continue
            new = {r: v for r, v in IN[s].items() if st.get(r) == v}
            if new != IN[s]:
                IN[s] = new; work.append(s)
    return IN

# --- emission ---
def raw(c):  # SPU bytes -> RPCS3 v128 (byte-reversed) literal
    r = c[::-1]
    return f'v128::from64(0x{int.from_bytes(r[0:8], "little"):016x}ull, 0x{int.from_bytes(r[8:16], "little"):016x}ull)'

def shufb_const(op, c):
    a, b = f'r{op.ra}', f'r{op.rb}'
    r = c[::-1]  # raw order
    ctlA, ctlB, orc = [], [], []
    for i in range(16):
        cb = r[i]
        if cb & 0x80:
            ctlA.append(0x80); ctlB.append(0x80)
            orc.append(0x00 if (cb & 0xc0) == 0x80 else 0xff if (cb & 0xe0) == 0xc0 else 0x80)
            continue
        x = (~cb) & 0x1f
        orc.append(0)
        if op.ra == op.rb:
            ctlB.append(x & 15); ctlA.append(0x80)
        elif x < 16: ctlB.append(x); ctlA.append(0x80)
        else: ctlA.append(x - 16); ctlB.append(0x80)
    def lit(v): return raw(bytes(v)[::-1])
    parts = []
    if any(x != 0x80 for x in ctlB): parts.append(f'pshufb({b}, {lit(ctlB)})')
    if any(x != 0x80 for x in ctlA): parts.append(f'pshufb({a}, {lit(ctlA)})')
    if any(orc): parts.append(lit(orc))
    if not parts: return 'v128{}'
    e = parts[0]
    for p in parts[1:]: e = f'vor({e}, {p})'
    return e

def expr(op, st, spec):
    n, rt, ra, rb, rc = op.n, op.rt, f'r{op.ra}', f'r{op.rb}', f'r{op.rc}'
    c = const_eval(op, st, spec)
    if c != VAR: return raw(c)
    if n == 'LQR': return f'lsq(ls, 0x{(op.pc + op.si16 * 4) & 0x3fff0:x})'
    if n == 'LQA': return f'lsq(ls, 0x{(op.si16 * 4) & 0x3fff0:x})'
    if n == 'LQD': return f'lsq(ls, (w0({ra}) + {op.si10 * 16}) & 0x3fff0)'
    if n == 'LQX': return f'lsq(ls, (w0({ra}) + w0({rb})) & 0x3fff0)'
    if n == 'SHUFB':
        mc = st.get(op.rc, VAR)
        if mc != VAR: return shufb_const(op, mc)
        return f'shufb({ra}, {rb}, {rc})'
    simple = {
        'SELB': f'selb({ra}, {rb}, {rc})', 'FMA': f'fma({ra}, {rb}, {rc})', 'FNMS': f'fnms({ra}, {rb}, {rc})',
        'A': f'vadd32({ra}, {rb})', 'AH': f'vadd16({ra}, {rb})', 'SF': f'vsub32({rb}, {ra})',
        'AI': f'vadd32({ra}, splat32({op.si10}))', 'SFI': f'vsub32(splat32({op.si10}), {ra})',
        'AND': f'vand({ra}, {rb})', 'OR': f'vor({ra}, {rb})', 'XOR': f'vxor({ra}, {rb})', 'ORC': f'vor({ra}, vnot({rb}))',
        'ANDI': f'vand({ra}, splat32({op.si10}))', 'ORI': f'vor({ra}, splat32({op.si10}))',
        'ANDBI': f'vand({ra}, splat8({op.i8}))',
        'CEQI': f'ceq32({ra}, splat32({op.si10}))', 'CEQH': f'ceq16({ra}, {rb})', 'CEQBI': f'ceq8({ra}, splat8({op.i8}))',
        'CGT': f'cgt32({ra}, {rb})', 'CLGT': f'clgt32({ra}, {rb})',
        'CLGTI': f'clgt32({ra}, splat32({op.si10}))', 'CLGTBI': f'clgt8({ra}, splat8({op.i8}))',
        'MPYUI': f'mpyui({ra}, {op.si10 & 0xffff})',
        'ROTQBYI': f'rotqby_c<{op.i7 & 0xf}>({ra})', 'SHLQBYI': f'shlqby_c<{op.i7 & 0x1f}>({ra})',
        'ROTQMBYI': f'rotqmby_c<{(0 - op.i7) & 0x1f}>({ra})', 'ROTQMBY': f'rotqmby({ra}, (0 - w0({rb})) & 0x1f)',
        'ROTQBY': f'rotqby({ra}, w0({rb}) & 0xf)',
        'ROTI': f'roti({ra}, {op.i7 & 0x1f})', 'ROTMAI': f'_mm_srai_epi32({ra}, {(0 - op.i7) & 0x3f})',
        'ROTHMI': f'_mm_srli_epi16({ra}, {(0 - op.i7) & 0x1f})', 'SHLI': f'_mm_slli_epi32({ra}, {op.i7 & 0x3f})',
        'GB': f'v128::from32r(_mm_movemask_ps(_mm_castsi128_ps(_mm_slli_epi32({ra}, 31))))',
        'GBH': f'v128::from32r(_mm_movemask_epi8(_mm_packs_epi16(_mm_slli_epi16({ra}, 15), _mm_setzero_si128())))',
        'FSM': f'fsm({ra})', 'XSBH': f'_mm_srai_epi16(_mm_slli_epi16({ra}, 8), 8)', 'CNTB': f'cntb({ra})',
        'CWD': f'cwd(w0({ra}) + {op.i7})', 'CHD': f'chd(w0({ra}) + {op.i7})',
        'FM': f'fm({ra}, {rb})', 'FS': f'_mm_sub_ps({ra}, {rb})', 'FA': f'_mm_add_ps({ra}, {rb})',
        'FCGT': f'fcgt({ra}, {rb})', 'FCMEQ': f'fcmeq({ra}, {rb})', 'FREST': f'frest({ra})', 'FI': f'fi({ra}, {rb})',
        'CFLTS': f'cflts({ra}, {173 - op.i8})', 'CUFLT': f'cuflt({ra}, {op.i8 - 155})',
    }
    if n in simple: return simple[n]
    raise SystemExit(f'no emitter for {n} at {op.pc:#x}')

def gen(variant, spec):
    IN = propagate(spec)
    used = sorted({r for op in ops for r in srcs(op) + ([dst(op)] if dst(op) is not None else [])})
    written = sorted({dst(op) for op in ops if dst(op) is not None})
    targets = {s for op in ops for s in succ[op.pc] if s != 'exit'} | {lo}
    out = [f'\tvoid {name}_{variant}(spu_thread& spu, u8* ls)', '\t{', '\t\tauto& g = spu.gpr;']
    out.append('\t\t' + ' '.join(f'v128 r{r} = g[{r}];' for r in used))
    out.append('\t\tu32 pc;')
    for op in ops:
        st = IN[op.pc] or {}
        lbl = f'L{op.pc:05x}:' if op.pc in targets else ''
        n = op.n
        if IN[op.pc] is None:
            continue  # unreachable from the entry
        if n in NOPS: line = ';'
        elif n == 'STQD': line = f'stq(ls, (w0(r{op.ra}) + {op.si10 * 16}) & 0x3fff0, r{op.rt});'
        elif n == 'STQX': line = f'stq(ls, (w0(r{op.ra}) + w0(r{op.rb})) & 0x3fff0, r{op.rt});'
        elif n == 'STQR': line = f'stq(ls, 0x{(op.pc + op.si16 * 4) & 0x3fff0:x}, r{op.rt});'
        elif n in COND:
            t = succ[op.pc][0]
            go = f'goto L{t:05x};' if t != 'exit' else f'{{ pc = 0x{btarget(op):05x}; goto out; }}'
            line = f'if ({COND[n].format("r%d" % op.rt)}) {go}'
        elif n in ('BR', 'BRA'):
            t = succ[op.pc][0]
            tgt = btarget(op) if n == 'BR' else (op.si16 * 4) & 0x3fffc
            line = f'goto L{t:05x};' if t != 'exit' else f'{{ pc = 0x{tgt:05x}; goto out; }}'
        elif n == 'BI':
            if (op.w >> 18) & 3: raise SystemExit(f'BI with interrupt flags at {op.pc:#x}')
            line = f'{{ pc = w0(r{op.ra}) & 0x3fffc; goto out; }}'
        else:
            line = f'r{dst(op)} = {expr(op, st, spec)};'
        out.append(f'\t{lbl}\t{line} // {op.pc:05x} {n.lower()}')
        if succ[op.pc] == ['exit'] and n not in ('BI', 'BR', 'BRA'):
            out.append(f'\t\tpc = 0x{op.pc + 4:05x}; goto out;')
    out.append('\tout:')
    out.append('\t\t' + ' '.join(f'g[{r}] = r{r};' for r in written))
    out.append('\t\tspu.pc = pc;')
    out.append('\t}')
    return '\n'.join(out)

consts = sorted({(op.pc + op.si16 * 4) & 0x3fff0 for op in ops if op.n == 'LQR'})
print(f'\t// {name}: SPU 0x{lo:05x}-0x{hi:05x}, generated by scripts/spu2cpp.py')
print(gen('gen', False))
print()
print(gen('spec', True))
print()
print(f'\tvoid {name}(spu_thread& spu, u8* ls)')
print('\t{')
print('\t\tstatic constexpr struct { u32 at; u8 bytes[16]; } c_data[]')
print('\t\t{')
for a in consts:
    print(f'\t\t\t{{0x{a:05x}, {{{", ".join(f"0x{x:02x}" for x in LS[a:a + 16])}}}}},')
print('\t\t};')
print('\t\tfor (const auto& c : c_data)')
print('\t\t{')
print(f'\t\t\tif (std::memcmp(ls + c.at, c.bytes, 16) != 0) return {name}_gen(spu, ls);')
print('\t\t}')
print(f'\t\t{name}_spec(spu, ls);')
print('\t}')
