# liveab.py <ip> <seconds per phase> <rounds> "<command A>" "<command B>" [label]: a live A/B in the running game.
# In turn: send A, drop the first 6 s, watch the reports for <seconds>; then the same with B. Per phase: frame rate,
# draws per frame, SPU writer locks per second, the busiest threads. At the end the averages of each side.
import re, sys, time
import ps4hook
ip, secs, rounds, cmd_a, cmd_b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
label = sys.argv[6] if len(sys.argv) > 6 else "ab"
h = ps4hook.Hook(ip, timeout=secs + 60)
res = {"A": [], "B": []}


def phase(side, cmd):
    print("  -> %s: %s | %s" % (side, cmd, h.cmd(cmd).strip().replace("\n", " / ")[:100]), flush=True)
    h.cmd("watch 6")
    lines = h.cmd("watch %d" % secs).splitlines()
    fps = [float(m.group(1)) for l in lines for m in [re.search(r"\] perf: ([\d.]+) frames/s", l)] if m]
    draws = [int(m.group(1)) for l in lines for m in [re.search(r"draws/frame median (\d+)", l)] if m]
    locks = [int(m.group(1)) for l in lines for m in [re.search(r"writer locks per second.*?SPU (\d+)", l)] if m]
    putllc = [int(m.group(1)) for l in lines for m in [re.search(r"spu: PUTLLC (\d+)/s", l)] if m]
    busy = ""
    for l in lines:
        m = re.search(r"\] perf: .*?\| (.*)", l)
        if m: busy = m.group(1)[:150]
    avg = lambda x: sum(x) / len(x) if x else 0.0
    res[side].append((avg(fps), avg(draws), avg(locks), avg(putllc)))
    print("%s %s: fps %s -> %.2f | draws %.0f | writer locks/s %.0f | PUTLLC/s %.0f | %s" % (
        label, side, " ".join("%.1f" % f for f in fps), avg(fps), avg(draws), avg(locks), avg(putllc), busy), flush=True)


for r in range(rounds):
    phase("A", cmd_a)
    phase("B", cmd_b)
for side in "AB":
    n = len(res[side])
    print("%s %s average: fps %.2f, draws %.0f, writer locks/s %.0f, PUTLLC/s %.0f (%d phases)" % (
        label, side, sum(x[0] for x in res[side]) / n, sum(x[1] for x in res[side]) / n,
        sum(x[2] for x in res[side]) / n, sum(x[3] for x in res[side]) / n, n))
h.close()
