"""ds3_live.py <console ip> <seconds per phase> <rounds> "<hook line for A>" "<hook line for B>"

A live A/B of two hook commands in Dead Space 3's title scene (tools/ds3_perf.py says what the scene is): the game is
started once, and from 140 s the two lines are sent in turn (A, B, B, A, ...), each followed by a phase whose 5 s perf
reports are averaged (the first one dropped). Example - a thread's priority:
    ds3_live.py 192.168.0.90 30 2 "prio SPU[0x0000200] 700" "prio SPU[0x0000200] 690"
At the end line A is sent again and the app goes back to the game list.
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook
import pgo_train


def hook(ip, line):
    h = ps4hook.Hook(ip, timeout=30)
    try: return h.cmd(line)
    finally: h.close()


def uptime(ip):
    m = re.search(r"^uptime +(\d+)", hook(ip, "info"), re.M)
    return int(m.group(1)) if m else -1


def main():
    ip, secs, rounds, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
    try:
        h = pgo_train.boot(ip, "Dead Space 3.iso")
        h.cmd("pad on"); h.close()
        while uptime(ip) < 140:
            time.sleep(10)
        marks = []
        order = []
        for r in range(rounds):
            order += [a, b] if r % 2 == 0 else [b, a]
        for line in order:
            reply = hook(ip, line).strip().splitlines()
            marks.append((uptime(ip), line, reply[0][:70] if reply else ""))
            time.sleep(secs)
        marks.append((uptime(ip), "end", ""))
        trace = hook(ip, "trace 3000")
        perf = []
        for l in trace.splitlines():
            m = re.match(r"\[ *([\d.]+)\] perf: ([\d.]+) frames/s.*?\| (.*)$", l.strip())
            if m:
                perf.append((float(m.group(1)), float(m.group(2)), m.group(3)))
        for i in range(len(marks) - 1):
            t0, line, reply = marks[i]
            t1 = marks[i + 1][0]
            rows = [p for p in perf if t0 + 6 <= p[0] <= t1 + 1]
            fps = [p[1] for p in rows]
            jm = [int(m.group(1)) for p in rows for m in [re.search(r"Job Manager - Jo\w* (\d+)%", p[2])] if m]
            print("%-34s fps %.2f %s | Job Manager SPU %s%% | reply: %s" % (line[:34], sum(fps) / max(len(fps), 1), fps, jm, reply), flush=True)
    finally:
        try:
            hook(ip, a)
        except Exception:
            pass
        try:
            print("back at the game list: " + pgo_train.to_menu(ip), flush=True)
        except Exception as e:
            print("NOT at the game list (%s: %s)" % (type(e).__name__, e), flush=True)


if __name__ == "__main__":
    main()
