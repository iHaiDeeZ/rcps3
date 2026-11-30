#!/usr/bin/env python3
# Second liveness model over translated PPU blocks (see ppuflow.py), closer to what a pass in the translator can do:
#  - r0, r1, r2 travel in host registers (r14, rsi, rdi) from block to block and are read back from ppu_thread only
#    when the gateway enters a block again (after the state check's cold path). Their ppu_thread copies are needed
#    wherever the register itself is still used: modelled with three register bits.
#  - "per part": an exit to a block in another object file keeps everything alive (each object is compiled alone).
#  - state checks: needed only where an exit is not a forward direct jump (calls forward are fine: the return is an
#    indirect jump, which keeps its check).
# Usage: ppuflow2.py <dir with *.obj>
import os, re, subprocess, sys, collections

d = sys.argv[1]
files = sorted(f for f in os.listdir(d) if f.endswith('.obj'))

fn_re = re.compile(r'^[0-9a-f]+ <(.+)>:$')
ins_re = re.compile(r'^\s*[0-9a-f]+:\s+(\S+)\s*(.*)$')
rel_re = re.compile(r'^\s+[0-9a-f]+:\s+(?:IMAGE_REL_\S+|R_X86_64_\S+)\s+([^\s+-]+)')
ctx_re = re.compile(r'(-?0x[0-9a-f]+|\d+)?\(%rbp\)')

ALL = (1 << 200) - 1
B_GPR, B_CR, B_FPR, B_VR, B_LR, B_CTR, B_SO, B_OV, B_CA, B_FPSCR, B_REG = 0, 32, 64, 96, 128, 129, 130, 131, 132, 133, 170
REGS = [('%r14', '%r14d', '%r14w', '%r14b'), ('%rsi', '%esi', '%si', '%sil'), ('%rdi', '%edi', '%di', '%dil')]
reg_res = [re.compile(r'(?<![\w%])(' + '|'.join(re.escape(n) for n in names) + r')(?!\w)') for names in REGS]
PURE_DEF = ('mov', 'lea', 'set', 'pop', 'vmovd', 'vmovq', 'vpextr', 'cvt', 'vcvt')

def locs(off, width):
    m = 0
    end = off + width
    if 0x18 <= off < 0x118:
        for o in range(off & ~7, min(end, 0x118), 8):
            m |= 1 << (B_GPR + (o - 0x18) // 8)
        return m, 'gpr'
    if 0x118 <= off < 0x218:
        for o in range(off & ~7, min(end, 0x218), 8):
            m |= 1 << (B_FPR + (o - 0x118) // 8)
        return m, 'fpr'
    if 0x220 <= off < 0x420:
        for o in range(off & ~15, min(end, 0x420), 16):
            m |= 1 << (B_VR + (o - 0x220) // 16)
        return m, 'vr'
    if 0x420 <= off < 0x440:
        for o in range(off, min(end, 0x440)):
            m |= 1 << (B_CR + o - 0x420)
        return m, 'cr'
    if 0x440 <= off < 0x460:
        for o in range(off, min(end, 0x460)):
            m |= 1 << (B_FPSCR + o - 0x440)
        return m, 'fpscr'
    if off == 0x460: return 1 << B_LR, 'lr'
    if off == 0x468: return 1 << B_CTR, 'ctr'
    if off == 0x478: return 1 << B_SO, 'so'
    if off == 0x479: return 1 << B_OV, 'ov'
    if off == 0x47a: return 1 << B_CA, 'ca'
    return None, 'other'

def full_width(cls):
    return {'gpr': 8, 'fpr': 8, 'vr': 16, 'cr': 1, 'fpscr': 1, 'lr': 8, 'ctr': 8, 'so': 1, 'ov': 1, 'ca': 1}.get(cls, 0)

def width_of(mnem, ops):
    if '%ymm' in ops: return 32
    if '%xmm' in ops:
        if mnem.startswith(('vmovsd', 'movsd', 'vmovq', 'movq', 'vcvtsd', 'vaddsd', 'vmulsd', 'vsubsd', 'vdivsd', 'vucomisd', 'vcomisd', 'vsqrtsd', 'vmovlp', 'vmovhp', 'vcvttsd', 'vcvtsi2sd')): return 8
        if mnem.startswith(('vmovss', 'movss', 'vmovd', 'movd', 'vcvtss', 'vaddss', 'vmulss', 'vsubss', 'vdivss', 'vucomiss', 'vcvttss', 'vcvtsi2ss')): return 4
        return 16
    if mnem.startswith('set'): return 1
    if mnem.startswith(('movzb', 'movsb')): return 1
    if mnem.startswith(('movzw', 'movsw')): return 2
    if mnem.startswith('movslq'): return 4
    if mnem.startswith('movbe'):
        return {'w': 2, 'l': 4, 'q': 8}.get(mnem[-1], 8)
    c = mnem[-1]
    return {'b': 1, 'w': 2, 'l': 4, 'q': 8}.get(c, 16)

PURE_WRITE = ('mov', 'set', 'vmov')
READ_ONLY = ('cmp', 'test', 'ucomis', 'comis', 'vucomis', 'vcomis', 'bt')

blocks = {}
for fi, f in enumerate(files):
    out = subprocess.run(['llvm-objdump-21', '-d', '-r', '--no-show-raw-insn', os.path.join(d, f)],
                         capture_output=True, text=True).stdout.splitlines()
    cur = None
    funcs = []
    for line in out:
        m = fn_re.match(line)
        if m:
            cur = (m.group(1), [])
            funcs.append(cur)
            continue
        if cur is None:
            continue
        m = rel_re.match(line)
        if m:
            if cur[1]:
                cur[1][-1][2] = m.group(1)
            continue
        m = ins_re.match(line)
        if m:
            cur[1].append([m.group(1), m.group(2).split('#')[0].strip(), None])

    for name, ins in funcs:
        if not name.startswith('__0x'):
            continue
        try:
            addr = int(name[4:], 16)
        except ValueError:
            continue
        b = dict(part=fi, succ=[], all_live=False, reads=0, writes=0, stores=[], hot=0, stack=0, check=0, so_loads=0, indirect=False)
        cold = False
        regdef = 0
        for k, (mnem, ops, rel) in enumerate(ins):
            if mnem == 'lock' and k + 1 < len(ins) and ins[k + 1][0].startswith('or') and '0x14(%rbp)' in ins[k + 1][1]:
                cold = True
            if cold:
                if mnem.startswith('ret') or (mnem.startswith('jmp') and rel == '__check'):
                    cold = False
                continue
            if mnem.startswith('nop') or mnem in ('int3', 'ud2', 'cs') or mnem.startswith('data16'):
                continue
            b['hot'] += 1
            parts = [p.strip() for p in ops.split(',')] if ops else []
            last = parts[-1] if parts else ''
            # the three registers that carry r0, r1, r2
            for r in range(3):
                if not reg_res[r].search(ops):
                    continue
                bit = 1 << (B_REG + r)
                is_last = bool(reg_res[r].fullmatch(last))
                elsewhere = any(reg_res[r].search(p) for p in parts[:-1]) or (not is_last)
                zero_idiom = mnem.startswith('xor') and len(parts) == 2 and parts[0] == parts[1]
                if is_last and (mnem.startswith(PURE_DEF) or zero_idiom) and (zero_idiom or not elsewhere):
                    regdef |= bit
                else:
                    if not (regdef & bit):
                        b['reads'] |= bit
                    if is_last and not mnem.startswith(READ_ONLY):
                        regdef |= bit
            if (mnem in ('subq', 'addq') and last == '%rsp') or mnem in ('pushq', 'popq'):
                b['stack'] += 1
                continue
            m = ctx_re.search(ops)
            if m:
                g = m.group(1)
                off = int(g, 16) if g and 'x' in g else int(g or 0)
                if off == 0x14:
                    b['check'] += 1
                    continue
                w = width_of(mnem, ops)
                mask, cls = locs(off, w)
                is_dst = '(%rbp)' in last and not mnem.startswith(READ_ONLY) and not mnem.startswith(('jmp', 'call', 'push'))
                if mask is None:
                    continue
                if not is_dst:
                    b['reads'] |= mask
                    if cls == 'so':
                        b['so_loads'] += 1
                elif mnem.startswith(PURE_WRITE) and w >= full_width(cls) and not (cls == 'gpr' and off & 7):
                    b['stores'].append((mask, cls, off))
                    b['writes'] |= mask
                else:
                    b['reads'] |= mask
                    b['stores'].append((0, cls + '_rmw', off))
                continue
            if mnem in ('jmp', 'jmpq'):
                if ops.startswith('*'):
                    b['all_live'] = True; b['indirect'] = True
                elif rel and rel.startswith('__0x'):
                    try:
                        b['succ'].append(int(rel[4:], 16))
                    except ValueError:
                        b['all_live'] = True
                elif rel:
                    b['all_live'] = True
                continue
            if mnem.startswith('j') and rel:
                if rel.startswith('__0x'):
                    b['succ'].append(int(rel[4:], 16))
                else:
                    b['all_live'] = True
                continue
            if mnem.startswith('call'):
                if rel != 'fma':
                    b['all_live'] = True
                continue
        b['writes'] |= regdef
        b['helper'] = b['all_live'] and not b['indirect']
        if not b['succ'] and not b['all_live']:
            b['all_live'] = True
        blocks[addr] = b

def solve(per_part):
    alllive = {}
    preds = collections.defaultdict(list)
    for a, b in blocks.items():
        al = b['all_live']
        for s in b['succ']:
            t = blocks.get(s)
            if t is None or (per_part and t['part'] != b['part']):
                al = True
            else:
                preds[s].append(a)
        alllive[a] = al
    live_in = {a: 0 for a in blocks}
    live_out = {a: (ALL if alllive[a] else 0) for a in blocks}
    work = collections.deque(sorted(blocks, reverse=True))
    inq = set(work)
    while work:
        a = work.popleft(); inq.discard(a)
        b = blocks[a]
        if not alllive[a]:
            lo = 0
            for s in b['succ']:
                lo |= live_in[s]
            live_out[a] = lo
        li = b['reads'] | (live_out[a] & ~b['writes'])
        if li != live_in[a]:
            live_in[a] = li
            for p in preds[a]:
                if p not in inq:
                    work.append(p); inq.add(p)
    return live_out, alllive

hot = sum(b['hot'] for b in blocks.values())
stack = sum(b['stack'] for b in blocks.values())
ps4 = hot - stack

def report(per_part, r012):
    live_out, alllive = solve(per_part)
    tot = collections.Counter(); dead = collections.Counter(); so_dead = 0
    for a, b in blocks.items():
        lo = live_out[a]
        n_so = n_so_dead = 0
        for mask, cls, off in b['stores']:
            tot[cls] += 1
            if not mask:
                continue
            need = mask
            if cls == 'gpr' and off in (0x18, 0x20, 0x28):
                r = (off - 0x18) // 8
                if r012 == 'pinned':
                    continue
                need = mask | (1 << (B_REG + r))
                tot['gpr r0-r2'] += 1
                if not (need & lo):
                    dead['gpr r0-r2'] += 1
            is_so = cls == 'cr' and (off - 0x420) % 4 == 3
            n_so += is_so
            if not (need & lo):
                dead[cls] += 1
                n_so_dead += is_so
        if b['so_loads'] and n_so and n_so_dead == n_so:
            so_dead += b['so_loads']
    ta = sum(v for k, v in tot.items() if not k.endswith('_rmw') and k != 'gpr r0-r2')
    td = sum(v for k, v in dead.items() if k != 'gpr r0-r2')
    print('%-10s %-12s dead stores %7d of %7d (%4.1f%%): gpr %5.1f%% (r0-r2: %d of %d), cr %5.1f%%, fpscr %5.1f%%, fpr %5.1f%% | + SO loads %6d | %4.1f%% of all instructions' % (
        'per part' if per_part else 'module', 'r0-r2 ' + r012, td, ta, 100.0 * td / ta,
        100.0 * dead['gpr'] / tot['gpr'], dead['gpr r0-r2'], tot['gpr r0-r2'], 100.0 * dead['cr'] / tot['cr'],
        100.0 * dead['fpscr'] / max(1, tot['fpscr']), 100.0 * dead['fpr'] / max(1, tot['fpr']), so_dead, 100.0 * (td + so_dead) / ps4))
    return td + so_dead

print('%d objects, %d blocks, %d PS4-form hot-path instructions' % (len(files), len(blocks), ps4))
best = {}
for per_part in (False, True):
    for r012 in ('pinned', 'tracked'):
        best[(per_part, r012)] = report(per_part, r012)

# state checks
chk = sum(1 for b in blocks.values() if b['check'])
need = 0
for a, b in blocks.items():
    if not b['check']:
        continue
    if b['indirect'] or any(s <= a for s in b['succ']) or (b['helper'] and not b['succ']):
        need += 1
print('state checks: %d blocks have one; %d need it (an indirect jump, a backward or self jump, or a return to the gateway); %d (%.1f%%) do not: %.1f%% of all instructions' % (
    chk, need, chk - need, 100.0 * (chk - need) / chk, 100.0 * 2 * (chk - need) / ps4))
for k, v in best.items():
    print('together (%s, r0-r2 %s): %.1f%% of all instructions' % ('per part' if k[0] else 'module', k[1], 100.0 * (v + 2 * (chk - need)) / ps4))
