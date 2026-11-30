#!/usr/bin/env python3
# Backward liveness over the translated blocks of one PPU module (RPCS3 PPU LLVM objects, PC build with
# "Use LLVM CPU: btver2"): which register / flag stores at the end of a block could never be read again
# along the block's direct exits, and which blocks could do without the state check.
# Conservative: an indirect jump (blr, bctr, far target), any helper call but fma, or an unknown target
# keeps everything alive. No knowledge of the PowerPC calling convention is used.
# Usage: ppuflow.py <dir with *.obj>
import os, re, subprocess, sys, collections

d = sys.argv[1]
files = sorted(f for f in os.listdir(d) if f.endswith('.obj'))

fn_re = re.compile(r'^[0-9a-f]+ <(.+)>:$')
ins_re = re.compile(r'^\s*[0-9a-f]+:\s+(\S+)\s*(.*)$')
rel_re = re.compile(r'^\s+[0-9a-f]+:\s+IMAGE_REL_\S+\s+(\S+)')
ctx_re = re.compile(r'(-?0x[0-9a-f]+|\d+)?\(%rbp\)')

ALL = (1 << 200) - 1
B_GPR, B_CR, B_FPR, B_VR, B_LR, B_CTR, B_SO, B_OV, B_CA, B_FPSCR = 0, 32, 64, 96, 128, 129, 130, 131, 132, 133

def locs(off, width):
    """bit mask of the guest state touched by an access of `width` bytes at ppu_thread + off; None = not tracked"""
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
    if c == 'b': return 1
    if c == 'w': return 2
    if c == 'l': return 4
    if c == 'q': return 8
    return 16  # unknown: wide

PURE_WRITE = ('mov', 'set', 'vmov')
READ_ONLY = ('cmp', 'test', 'ucomis', 'comis', 'vucomis', 'vcomis', 'bt')

blocks = {}   # addr -> dict
order = []
for f in files:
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
        b = dict(succ=[], all_live=False, reads=0, writes=0, stores=[], hot=0, stack=0, check=0, so_loads=0, call_lr=False, ctx_loads=0)
        cold = False
        for k, (mnem, ops, rel) in enumerate(ins):
            if mnem == 'lock' and k + 1 < len(ins) and ins[k + 1][0].startswith('or') and '0x14(%rbp)' in ins[k + 1][1]:
                cold = True
            if cold:
                if mnem.startswith('ret'):
                    cold = False
                continue
            if mnem.startswith('nop') or mnem in ('int3', 'ud2', 'cs') or mnem.startswith('data16'):
                continue
            b['hot'] += 1
            last = ops.split(',')[-1].strip() if ops else ''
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
                    b['ctx_loads'] += 1
                    if cls == 'so':
                        b['so_loads'] += 1
                elif mnem.startswith(PURE_WRITE) and w >= full_width(cls) and not (cls == 'gpr' and off & 7):
                    b['stores'].append((mask, cls))
                    b['writes'] |= mask
                else:
                    # read-modify-write or a partial store: keeps the location alive
                    b['reads'] |= mask
                    b['stores'].append((0, cls + '_rmw'))
                if cls == 'lr' and is_dst and '$' in ops:
                    b['call_lr'] = True
                continue
            if mnem in ('jmp', 'jmpq'):
                if ops.startswith('*'):
                    b['all_live'] = True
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
        if not b['succ'] and not b['all_live']:
            b['all_live'] = True  # ends in a return to the gateway (syscall, trap...)
        blocks[addr] = b
        order.append(addr)

# backward liveness to a fixed point
preds = collections.defaultdict(list)
for a, b in blocks.items():
    for s in b['succ']:
        if s in blocks:
            preds[s].append(a)
        else:
            b['all_live'] = True
live_in = {a: 0 for a in blocks}
live_out = {a: (ALL if b['all_live'] else 0) for a, b in blocks.items()}
work = collections.deque(sorted(blocks, reverse=True))
inq = set(work)
steps = 0
while work:
    a = work.popleft(); inq.discard(a)
    b = blocks[a]
    steps += 1
    if not b['all_live']:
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

hot = sum(b['hot'] for b in blocks.values())
stack = sum(b['stack'] for b in blocks.values())
tot_stores = collections.Counter()
dead_stores = collections.Counter()
so_loads_dead = 0
so_loads = 0
ctx_loads = 0
for a, b in blocks.items():
    lo = live_out[a]
    dead_so = 0
    for mask, cls in b['stores']:
        tot_stores[cls] += 1
        if mask and not (mask & lo):
            dead_stores[cls] += 1
            # the SO copy of a flag field (4th byte of a CR field)
            if cls == 'cr' and mask.bit_length() - 1 - B_CR in range(3, 32, 4) and mask.bit_count() == 1:
                dead_so += 1
    so_loads += b['so_loads']
    ctx_loads += b['ctx_loads']
    if b['so_loads'] and dead_so and not (b['writes'] & ~0):
        pass
    # a block's one SO load feeds every flag field it sets: gone only if every SO copy it stores is dead
    n_so_stores = sum(1 for mask, cls in b['stores'] if cls == 'cr' and mask.bit_count() == 1 and (mask.bit_length() - 1 - B_CR) % 4 == 3)
    if b['so_loads'] and n_so_stores and dead_so == n_so_stores:
        so_loads_dead += b['so_loads']

# state checks: a block whose every exit is a forward direct jump and that is no call needs none (every cycle of
# control flow passes a backward branch, an indirect jump or a call)
chk_blocks = sum(1 for b in blocks.values() if b['check'])
elig = 0
for a, b in blocks.items():
    if b['check'] and not b['all_live'] and not b['call_lr'] and b['succ'] and all(s > a for s in b['succ']):
        elig += 1

ps4 = hot - stack
print('module: %d objects, %d blocks, %d hot-path host instructions (%d without the Windows-only stack adjustments = the PS4 form, %.1f per block)' % (len(files), len(blocks), hot, ps4, ps4 / len(blocks)))
print('liveness: %d block visits; blocks whose exits keep everything alive (indirect jump, helper call, unknown target): %d (%.1f%%)' % (steps, sum(1 for b in blocks.values() if b['all_live']), 100.0 * sum(1 for b in blocks.values() if b['all_live']) / len(blocks)))
print()
print('%-10s %10s %10s %8s' % ('stores', 'all', 'dead', 'dead %'))
td = ta = 0
for cls in ('gpr', 'cr', 'lr', 'ctr', 'fpr', 'vr', 'fpscr', 'so', 'ov', 'ca'):
    a_, d_ = tot_stores[cls], dead_stores[cls]
    ta += a_; td += d_
    print('%-10s %10d %10d %7.1f%%' % (cls, a_, d_, 100.0 * d_ / a_ if a_ else 0))
print('%-10s %10d %10d %7.1f%%' % ('together', ta, td, 100.0 * td / ta))
print('read-modify-write / partial stores (kept alive):', sum(v for k, v in tot_stores.items() if k.endswith('_rmw')))
print()
print('XER.SO loads: %d of %d context loads; removable with their dead flag fields: %d' % (so_loads, ctx_loads, so_loads_dead))
print('blocks with a state check: %d of %d; of those with only forward direct exits and no call: %d (%.1f%%)' % (chk_blocks, len(blocks), elig, 100.0 * elig / chk_blocks))
print()
rem_dead = td + so_loads_dead
rem_chk = 2 * elig
print('PS4-form hot-path instructions: %d' % ps4)
print('  dead stores + their SO loads:        %9d  %.1f%%' % (rem_dead, 100.0 * rem_dead / ps4))
print('  state checks not needed (cmp + jne): %9d  %.1f%%' % (rem_chk, 100.0 * rem_chk / ps4))
print('  both:                                %9d  %.1f%%' % (rem_dead + rem_chk, 100.0 * (rem_dead + rem_chk) / ps4))
