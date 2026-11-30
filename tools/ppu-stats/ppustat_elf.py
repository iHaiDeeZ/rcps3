#!/usr/bin/env python3
# Statistics over RPCS3 PPU LLVM objects (PC build, "Use LLVM CPU: btver2"): how much of the code a
# translated PPU block runs is guest work and how much is keeping the guest registers in ppu_thread.
# Usage: ppustat.py <dir with *.obj> [max files]
import os, re, subprocess, sys, collections

d = sys.argv[1]
maxf = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
files = sorted(f for f in os.listdir(d) if f.endswith('.obj'))[:maxf]

fn_re = re.compile(r'^[0-9a-f]+ <(.+)>:$')
ins_re = re.compile(r'^\s*[0-9a-f]+:\s+(\S+)\s*(.*)$')
rel_re = re.compile(r'^\s+[0-9a-f]+:\s+(?:IMAGE_REL_\S+|R_X86_64_\S+)\s+([^\s+-]+)')
ctx_re = re.compile(r'(-?0x[0-9a-f]+|\d+)?\(%rbp\)')

def region(off):
    if off == 0x14: return 'state'
    if 0x18 <= off < 0x118: return 'gpr'
    if 0x118 <= off < 0x218: return 'fpr'
    if 0x220 <= off < 0x420: return 'vr'
    if 0x420 <= off < 0x440: return 'cr'
    if 0x440 <= off < 0x460: return 'fpscr'
    if off == 0x460: return 'lr'
    if off == 0x468: return 'ctr'
    if off == 0x470: return 'vrsave'
    if off == 0x474: return 'cia'
    if off in (0x478, 0x479, 0x47a): return 'xer'
    return 'other'

tot = collections.Counter()
load = collections.Counter()
store = collections.Counter()
mn = collections.Counter()
calls = collections.Counter()
blocks = 0
guest_ins = 0
guest_blocks = 0
hot_sizes = []
ends = collections.Counter()
per_block = []

def is_store(mnem, ops, m):
    # AT&T: destination is the last operand
    last = ops.split(',')[-1].strip() if ops else ''
    # instructions that only read their memory operand
    if mnem.startswith(('cmp', 'test', 'ucomis', 'comis', 'vucomis', 'vcomis', 'bt')) and not mnem.startswith(('cmpxchg',)):
        return False
    if mnem.startswith(('jmp', 'call', 'push')):
        return False
    return '(%rbp)' in last

for fi, f in enumerate(files):
    out = subprocess.run(['llvm-objdump-21', '-d', '-r', '--no-show-raw-insn', os.path.join(d, f)],
                         capture_output=True, text=True).stdout.splitlines()
    cur = None
    funcs = []  # (name, [ (mnem, ops, reloc) ])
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

    addrs = []
    for name, ins in funcs:
        if not name.startswith('__0x'):
            continue
        try:
            addrs.append(int(name[4:], 16))
        except ValueError:
            pass
    addrs.sort()
    nxt = {a: b for a, b in zip(addrs, addrs[1:])}

    for name, ins in funcs:
        if not name.startswith('__0x'):
            continue
        blocks += 1
        a = int(name[4:], 16)
        g = None
        if a in nxt and 0 < nxt[a] - a <= 0x400:
            g = (nxt[a] - a) // 4
        # cut the cold path: from "lock" / "orl $0x4, 0x14(%rbp)" to the end
        hot = []
        i = 0
        cold = False
        for k, (mnem, ops, rel) in enumerate(ins):
            if mnem == 'lock' and k + 1 < len(ins) and ins[k + 1][0].startswith('or') and '0x14(%rbp)' in ins[k + 1][1]:
                cold = True
            if cold:
                # the cold path ends at retq; code after it (rare) is hot again
                if mnem.startswith('ret') or (mnem.startswith('jmp') and rel == '__check'):
                    cold = False
                continue
            if mnem.startswith('nop') or mnem in ('int3', 'ud2') or mnem.startswith('data16') or mnem == 'cs':
                continue
            hot.append((mnem, ops, rel))
        c = collections.Counter()
        for mnem, ops, rel in hot:
            tot['hot'] += 1
            c['hot'] += 1
            base = mnem
            mn[base] += 1
            if mnem in ('subq', 'addq', 'pushq', 'popq') and '%rsp' in ops.split(',')[-1] or mnem in ('pushq', 'popq'):
                tot['stack'] += 1; c['stack'] += 1
                continue
            m = ctx_re.search(ops)
            if m:
                off = int(m.group(1), 16) if m.group(1) and m.group(1).startswith(('0x', '-0x')) else int(m.group(1) or 0)
                r = region(off)
                if r == 'state':
                    tot['statechk'] += 1; c['statechk'] += 1
                elif is_store(mnem, ops, m):
                    store[r] += 1; tot['ctx_store'] += 1; c['ctx_store'] += 1
                    if mnem.startswith('set'):
                        tot['setcc_mem'] += 1
                else:
                    load[r] += 1; tot['ctx_load'] += 1; c['ctx_load'] += 1
                    if mnem.startswith(('mov', 'vmov')):
                        tot['ctx_load_mov'] += 1
                continue
            if mnem.startswith('j') and mnem != 'jmp' and mnem != 'jmpq':
                # the first jne of a block is the state check
                tot['jcc'] += 1; c['jcc'] += 1
                continue
            if mnem in ('jmp', 'jmpq'):
                if ops.startswith('*'):
                    tot['jmp_ind'] += 1; c['jmp_ind'] += 1
                elif rel and rel.startswith('__0x'):
                    tot['jmp_blk'] += 1; c['jmp_blk'] += 1
                elif rel:
                    tot['jmp_other'] += 1; calls['jmp ' + rel] += 1
                else:
                    tot['jmp_local'] += 1
                continue
            if mnem.startswith('call'):
                tot['call'] += 1; c['call'] += 1
                calls[rel or ops] += 1
                continue
            if '%rbx' in ops and '(' in ops:
                tot['gmem'] += 1; c['gmem'] += 1
                if mnem.startswith('movbe'):
                    tot['gmem_movbe'] += 1
                continue
            if mnem.startswith('bswap'):
                tot['bswap'] += 1
            if 'pshufb' in mnem:
                tot['pshufb'] += 1
            tot['work'] += 1; c['work'] += 1
        hot_sizes.append(c['hot'])
        if g is not None:
            guest_ins += g
            guest_blocks += 1
            per_block.append((g, c['hot'], c['ctx_load'] + c['ctx_store'] + c['statechk'] + c['stack']))
        e = 'ind' if c['jmp_ind'] else ('blk%d' % min(c['jmp_blk'], 3))
        ends[e] += 1

def pct(a, b):
    return '%5.1f%%' % (100.0 * a / b if b else 0)

H = tot['hot']
print('objects: %d, blocks (LLVM functions): %d' % (len(files), blocks))
print('hot-path host instructions: %d (%.1f per block)' % (H, H / blocks))
hg = sum(h for g, h, o in per_block)
og = sum(o for g, h, o in per_block)
print('blocks with a known guest size: %d, guest instructions: %d (%.2f per block)' % (guest_blocks, guest_ins, guest_ins / guest_blocks))
print('host instructions per guest instruction (those blocks): %.2f' % (hg / guest_ins))
print('  of which context/state/stack bookkeeping: %.2f per guest instruction (%s of the host instructions)' % (og / guest_ins, pct(og, hg)))
print()
print('hot-path instruction classes:')
for k, label in (('ctx_load', 'loads from ppu_thread (registers)'), ('ctx_store', 'stores to ppu_thread (registers)'),
                 ('statechk', 'state check (cmpl $0, state)'), ('stack', 'stack adjust (sub/add rsp, push/pop)'),
                 ('jcc', 'conditional jumps (incl. the state check one)'), ('jmp_blk', 'direct jumps to another block'),
                 ('jmp_ind', 'indirect jumps (blr/bctr, far targets)'), ('call', 'calls to helpers'),
                 ('gmem', 'guest memory accesses'), ('work', 'everything else (the guest work)')):
    print('  %-48s %9d %s' % (label, tot[k], pct(tot[k], H)))
print('  guest memory accesses that are MOVBE: %d of %d; separate BSWAP instructions: %d; (V)PSHUFB: %d' % (tot['gmem_movbe'], tot['gmem'], tot['bswap'], tot['pshufb']))
print('  SETcc written straight to ppu_thread: %d' % tot['setcc_mem'])
print()
print('context loads by register class:', ', '.join('%s %d (%s)' % (k, v, pct(v, tot['ctx_load']).strip()) for k, v in load.most_common()))
print('context stores by register class:', ', '.join('%s %d (%s)' % (k, v, pct(v, tot['ctx_store']).strip()) for k, v in store.most_common()))
print()
print('how blocks end:', ', '.join('%s %d (%s)' % (k, v, pct(v, blocks).strip()) for k, v in ends.most_common()))
print('helper calls / jumps:', ', '.join('%s %d' % kv for kv in calls.most_common(14)))
print()
hs = sorted(hot_sizes)
print('hot-path instructions per block: median %d, 25%% %d, 75%% %d, 90%% %d' % (hs[len(hs) // 2], hs[len(hs) // 4], hs[3 * len(hs) // 4], hs[9 * len(hs) // 10]))
gs = sorted(g for g, h, o in per_block)
print('guest instructions per block: median %d, 25%% %d, 75%% %d, 90%% %d' % (gs[len(gs) // 2], gs[len(gs) // 4], gs[3 * len(gs) // 4], gs[9 * len(gs) // 10]))
print('top mnemonics:', ', '.join('%s %d' % kv for kv in mn.most_common(28)))
