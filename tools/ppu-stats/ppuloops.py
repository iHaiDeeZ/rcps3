#!/usr/bin/env python3
# How many translated PPU blocks are loops on themselves or belong to a short cycle of direct jumps (2 or 3 blocks),
# and how much of their code is carrying registers. ELF objects of the PS4 build. Usage: ppuloops.py <dir with *.obj>
import os, re, subprocess, sys, collections

d = sys.argv[1]
files = sorted(f for f in os.listdir(d) if f.endswith('.obj'))
fn_re = re.compile(r'^[0-9a-f]+ <(.+)>:$')
ins_re = re.compile(r'^\s*[0-9a-f]+:\s+(\S+)\s*(.*)$')
rel_re = re.compile(r'^\s+[0-9a-f]+:\s+(?:IMAGE_REL_\S+|R_X86_64_\S+)\s+([^\s+-]+)')

blocks = {}
for f in files:
    out = subprocess.run(['llvm-objdump-21', '-d', '-r', '--no-show-raw-insn', os.path.join(d, f)], capture_output=True, text=True).stdout.splitlines()
    cur = None
    for line in out:
        m = fn_re.match(line)
        if m:
            name = m.group(1)
            cur = None
            if name.startswith('__0x'):
                try:
                    cur = dict(succ=set(), hot=0, ctx=0, ind=False, cold=False)
                    blocks[int(name[4:], 16)] = cur
                except ValueError:
                    cur = None
            continue
        if cur is None:
            continue
        m = rel_re.match(line)
        if m:
            t = m.group(1)
            if t.startswith('__0x') and not cur['cold']:
                try:
                    cur['succ'].add(int(t[4:], 16))
                except ValueError:
                    pass
            continue
        m = ins_re.match(line)
        if not m:
            continue
        mnem, ops = m.group(1), m.group(2)
        if mnem == 'lock':
            cur['cold'] = True
        if cur['cold'] or mnem.startswith('nop') or mnem in ('int3', 'ud2', 'cs') or mnem.startswith('data16'):
            continue
        cur['hot'] += 1
        if '(%rbp)' in ops:
            cur['ctx'] += 1
        if mnem in ('jmp', 'jmpq') and ops.startswith('*'):
            cur['ind'] = True

n = len(blocks)
hot = sum(b['hot'] for b in blocks.values())
selfl = [a for a, b in blocks.items() if a in b['succ']]
two = set()
three = set()
for a, b in blocks.items():
    for s in b['succ']:
        if s == a or s not in blocks:
            continue
        if a in blocks[s]['succ']:
            two.add(a); two.add(s)
        for t in blocks[s]['succ']:
            if t != a and t != s and t in blocks and a in blocks[t]['succ']:
                three.update((a, s, t))
def share(addrs):
    h = sum(blocks[a]['hot'] for a in addrs)
    c = sum(blocks[a]['ctx'] for a in addrs)
    return '%d blocks (%.1f%%), %d instructions (%.1f%% of all), %.0f%% of them touch ppu_thread, %.1f instructions a block' % (
        len(addrs), 100.0 * len(addrs) / n, h, 100.0 * h / hot, 100.0 * c / max(h, 1), h / max(len(addrs), 1))
print('%d blocks, %d hot-path instructions' % (n, hot))
print('loops on themselves:      ', share(selfl))
print('in a cycle of two blocks: ', share(two - set(selfl)))
print('in a cycle of three:      ', share(three - two - set(selfl)))
back = [a for a, b in blocks.items() if any(s <= a for s in b['succ'])]
print('with a direct jump back:  ', share(back))
