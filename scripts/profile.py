# Reads the profiler's samples.log (port/ps4_sampler.cpp; Crema: Diagnostics > Profiler) and
# prints, per sampled thread, where its time went over the whole run: eboot functions (named by
# llvm-symbolizer from the build's ELF), translated game code ("JIT") and system libraries.
#   python3 profile.py samples.log app.elf [top] [jit.map]
# rpcs3: jit.map (written while profiling: "address size name" per compiled function) names the
# translated game code - PPU functions by their PS3 address (__0x...).
import collections
import re
import subprocess
import sys

log, elf = sys.argv[1], sys.argv[2]
top = int(sys.argv[3]) if len(sys.argv) > 3 else 25

jit_funcs = []  # (start, end, name), sorted
if len(sys.argv) > 4:
    import bisect
    for line in open(sys.argv[4], errors="replace"):
        parts = line.split(None, 2)
        if len(parts) == 3:
            try:
                start, size = int(parts[0], 16), int(parts[1], 16)
            except ValueError:
                continue
            jit_funcs.append((start, start + size, parts[2].strip()))
    jit_funcs.sort()
    jit_starts = [f[0] for f in jit_funcs]

def jit_name(address):
    if not jit_funcs:
        return "[translated game code]"
    a = int(address, 16)
    i = bisect.bisect_right(jit_starts, a) - 1
    if i >= 0 and a < jit_funcs[i][1]:
        return "jit " + jit_funcs[i][2]
    return "[translated game code, unnamed]"

threads = collections.OrderedDict()  # name -> Counter of keys, total samples
waits = collections.OrderedDict()    # name -> Counter of call chains (samples in system libraries)
current = None
wait_thread = None
# PROFILE_WINDOW=from-to (seconds): only the samples taken then
import os
window = [float(x) for x in os.environ.get("PROFILE_WINDOW", "0-1e9").split("-")]
in_window = True
for line in open(log, errors="replace"):
    m = re.match(r"== ([\d.]+) s, ", line)
    if m:
        in_window = window[0] <= float(m.group(1)) <= window[1]
    if not in_window:
        current = wait_thread = None
        continue
    m = re.match(r"-- waits of (.+?): (\d+) samples", line)
    if m:
        wait_thread = m.group(1)
        wait_total = int(m.group(2))
        waits.setdefault(wait_thread, collections.Counter())
        continue
    m = re.match(r"\s+([\d.]+)% wait (.+)", line)
    if m and wait_thread:
        waits[wait_thread][tuple(m.group(2).split())] += float(m.group(1)) * wait_total / 100.0
        continue
    m = re.match(r"== ([\d.]+) s, (.+?): (\d+) samples", line)
    if m:
        current = m.group(2)
        entry = threads.setdefault(current, [collections.Counter(), 0])
        entry[1] += int(m.group(3))
        continue
    m = re.match(r"\s+([\d.]+)% (jit|sys|elf) (0x[0-9a-f]+)", line)
    if m and current:
        # the window's percentage back to a sample count
        entry = threads[current]
        kind, address = m.group(2), m.group(3)
        threads[current][0][(kind, address)] += float(m.group(1))

# name every eboot address once
addresses = sorted({a for t in threads.values() for (k, a) in t[0] if k == "elf"} |
                   {a for c in waits.values() for chain in c for a in chain if a != "0x0"})
names = {}
if addresses:
    out = subprocess.run(["llvm-symbolizer-21", "--obj=" + elf, "--functions=linkage", "--demangle", "--no-inlines"],
                         input="\n".join(addresses), capture_output=True, text=True).stdout
    blocks = [b.split("\n") for b in out.strip().split("\n\n")]
    for address, block in zip(addresses, blocks):
        names[address] = block[0] if block and block[0] else "??"

for name, (counter, total) in threads.items():
    functions = collections.Counter()
    for (kind, address), percent in counter.items():
        key = names.get(address, "??") if kind == "elf" else (jit_name(address) if kind == "jit" else "[system library]")
        functions[re.sub(r"\(.*", "", key)[:110]] += percent
    weight = sum(functions.values())
    print("== %s: %d samples" % (name, total))
    for function, percent in functions.most_common(top):
        print("  %5.1f%%  %s" % (100.0 * percent / weight, function))
    print()

for name, chains in waits.items():
    total = sum(chains.values())
    if not total:
        continue
    print("== %s: what its waits / sleeps were called from (%d samples)" % (name, total))
    for chain, count in chains.most_common(top):
        named = [re.sub(r"\(.*", "", names.get(a, "??"))[:60] for a in chain if a != "0x0"]
        print("  %5.1f%%  %s" % (100.0 * count / total, "  <-  ".join(named)))
    print()
