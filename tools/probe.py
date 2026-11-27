#!/usr/bin/env python3
"""Reads the hook's "probe" file (/data/rpcs3/probe.txt, v02.59+): what the RSX thread, the PPU threads and the SPU
threads were doing at the same moments, and prints where a frame's time goes.

    python tools/probe.py probe.txt [--top N] [--thread main_thread] [--bin MS]

Sections: the RSX thread's states; each followed PPU thread's states (the syscall or function it sleeps in, the lv2
object it waits on, the guest return addresses); what the main thread does while the RSX thread waits, and the other
way round; the SPU threads running; a timeline of the average frame from the RSX thread's flip.
"""
import argparse
import collections
import sys

FIFO_STATES = {0: "busy", 1: "FIFO empty", 2: "FIFO jump to self", 3: "FIFO NOP", 4: "FIFO lock wait", 5: "paused"}
WAIT_KINDS = {1: "semaphore", 2: "GPU fence", 3: "RSX Recorder", 4: "offloader"}


def parse(path):
    funcs, threads, objects, samples = {}, {}, {}, []
    wakes, all_ppu = [], {}
    label = None
    header = ""
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("T "):
            w = line.split()
            s = {"t": int(w[1]), "phase": int(w[2]), "flips": int(w[3]), "draws": int(w[4])}
            r = 5
            if w[5] != "R":  # v02.60: the guest's FIFO PUT and the RSX thread's read position
                s["put"], s["get"] = int(w[5], 16), int(w[6], 16)
                r = 7
            assert w[r] == "R"
            fifo, kind, detail, idle = int(w[r + 1]), int(w[r + 2]), int(w[r + 3]), int(w[r + 4])
            s["rsx"] = (fifo, kind, detail, idle)
            i = r + 5
            ppu = []
            while i < len(w) and w[i].startswith("P"):
                st, fi = w[i + 1], int(w[i + 2])
                a0, a1, asleep = int(w[i + 3], 16), int(w[i + 4], 16), int(w[i + 5])
                cia, lr = int(w[i + 6], 16), int(w[i + 7], 16)
                bt = tuple(int(x, 16) for x in w[i + 8:i + 11])
                ppu.append((st, fi, a0, a1, asleep, cia, lr, bt))
                i += 11
            s["ppu"] = ppu
            spu = []
            if i < len(w) and w[i] == "S":
                for x in w[i + 1:]:
                    spu.append((x[0], int(x[1:], 16)))
            s["spu"] = spu
            samples.append(s)
        elif line.startswith("K "):
            w = line.split()
            wakes.append((int(w[1]), int(w[2], 16), int(w[3], 16), int(w[4], 16), int(w[5])))
        elif line.startswith("M "):
            _, tid, name = line.rstrip("\n").split(" ", 2)
            all_ppu[int(tid, 16)] = name
        elif line.startswith("F "):
            _, idx, name = line.rstrip("\n").split(" ", 2)
            funcs[int(idx)] = name
        elif line.startswith("N "):
            _, key, tid, name = line.rstrip("\n").split(" ", 3)
            threads[key] = (int(tid, 16), name)
        elif line.startswith("O "):
            _, oid, desc = line.rstrip("\n").split(" ", 2)
            objects[int(oid, 16)] = desc
        elif line.startswith("L "):
            label = int(line.split()[1], 16)
        elif line.startswith("# probe:"):
            header = line.strip()
    if wakes or all_ppu:
        parse.extra = (wakes, all_ppu)
    else:
        parse.extra = ([], {})
    return header, funcs, threads, objects, label, samples


def rsx_state(s):
    fifo, kind, detail, idle = s["rsx"]
    if kind:
        name = WAIT_KINDS.get(kind, "wait %d" % kind)
        if kind == 1:
            name += " label %d" % detail if detail != 0xffffff else " (not a label)"
        return "wait " + name
    return FIFO_STATES.get(fifo, "FIFO state %d" % fifo)


def ppu_state(p, funcs, objects, with_lr=True):
    st, fi, a0, a1, asleep, cia, lr, bt = p
    if st == "R":
        return "running"
    func = funcs.get(fi, "?") if fi else "(no call)"
    if a0 in objects:
        what = objects[a0]
    elif func == "sys_timer_usleep":
        what = "%d us" % a0
    else:
        what = "0x%x" % a0
    key = "%s %s %s" % ("asleep" if st == "S" else "in", func, what)
    if with_lr:
        key += " | lr %x" % lr
    return key


def pct(n, total):
    return 100.0 * n / total if total else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--thread", default="main_thread", help="the PPU thread the cross tables follow")
    ap.add_argument("--bin", type=float, default=2.0, help="timeline bin in ms")
    a = ap.parse_args()

    header, funcs, threads, objects, label, samples = parse(a.path)
    wakes, all_ppu = parse.extra
    n = len(samples)
    if not n:
        sys.exit("no samples")
    span_s = (samples[-1]["t"] - samples[0]["t"]) / 1e6
    flips = samples[-1]["flips"] - samples[0]["flips"]
    frame_ms = 1000.0 * span_s / flips if flips else 0.0
    print(header)
    print("%d samples over %.2f s, %d flips: %.1f fps, %.2f ms a frame" % (n, span_s, flips, flips / span_s if span_s else 0, frame_ms))
    print("(ms a frame = share of samples x frame time)\n")

    ppu_names = {k: v[1] for k, v in threads.items() if k.startswith("P")}
    spu_count = sum(1 for k in threads if k.startswith("S"))

    # RSX thread
    c = collections.Counter(rsx_state(s) for s in samples)
    print("== RSX thread")
    for k, v in c.most_common():
        print("  %5.1f%%  %5.2f ms  %s" % (pct(v, n), pct(v, n) * frame_ms / 100, k))

    # each PPU thread
    for k in sorted(ppu_names, key=lambda x: int(x[1:])):
        idx = int(k[1:])
        c = collections.Counter()
        bts = collections.defaultdict(collections.Counter)
        sleeps = collections.defaultdict(list)
        for s in samples:
            if idx >= len(s["ppu"]):
                continue
            p = s["ppu"][idx]
            key = ppu_state(p, funcs, objects)
            c[key] += 1
            if p[0] != "R":
                bts[key][p[7]] += 1
                if p[4] >= 0:
                    sleeps[key].append(p[4])
        if c.get("running", 0) == n:
            continue
        busy = [x for x in c if x != "running"]
        if not c.get("running") and len(busy) == 1:
            print("\n== %s: always %s" % (ppu_names[k], busy[0]))
            continue
        print("\n== %s" % ppu_names[k])
        for key, v in c.most_common(a.top):
            extra = ""
            if key in bts:
                bt = bts[key].most_common(1)[0][0]
                extra = "  up the stack %s" % " ".join("%x" % x for x in bt if x)
            if sleeps.get(key):
                sl = sorted(sleeps[key])
                extra += "  (asleep so far: median %.2f ms)" % (sl[len(sl) // 2] / 1000.0)
            print("  %5.1f%%  %5.2f ms  %s%s" % (pct(v, n), pct(v, n) * frame_ms / 100, key, extra))

    # cross tables: the followed PPU thread vs the RSX thread
    follow = next((int(k[1:]) for k, name in ppu_names.items() if name == a.thread), None)
    if follow is not None:
        print("\n== while the RSX thread is ..., %s is" % a.thread)
        by_rsx = collections.defaultdict(collections.Counter)
        for s in samples:
            by_rsx[rsx_state(s)][ppu_state(s["ppu"][follow], funcs, objects)] += 1
        for r, cc in sorted(by_rsx.items(), key=lambda x: -sum(x[1].values())):
            tot = sum(cc.values())
            print("  RSX %s (%.1f%%, %.2f ms a frame):" % (r, pct(tot, n), pct(tot, n) * frame_ms / 100))
            for key, v in cc.most_common(4):
                print("      %5.1f%%  %s" % (pct(v, tot), key))

        print("\n== while %s is ..., the RSX thread is" % a.thread)
        by_ppu = collections.defaultdict(collections.Counter)
        for s in samples:
            by_ppu[ppu_state(s["ppu"][follow], funcs, objects)][rsx_state(s)] += 1
        for key, cc in sorted(by_ppu.items(), key=lambda x: -sum(x[1].values()))[:a.top]:
            tot = sum(cc.values())
            print("  %s (%.1f%%):" % (key, pct(tot, n)))
            print("      " + ", ".join("%s %.0f%%" % (r, pct(v, tot)) for r, v in cc.most_common(5)))

    # SPU threads running
    if spu_count:
        c = collections.Counter(sum(1 for st, pc in s["spu"] if st == "R") for s in samples)
        avg = sum(k * v for k, v in c.items()) / n
        print("\n== SPU threads running (of %d): average %.2f" % (spu_count, avg))
        print("  " + ", ".join("%d: %.1f%%" % (k, pct(v, n)) for k, v in sorted(c.items())))
        if follow is not None:
            by = collections.defaultdict(list)
            for s in samples:
                by[ppu_state(s["ppu"][follow], funcs, objects)].append(sum(1 for st, pc in s["spu"] if st == "R"))
            print("  by %s state:" % a.thread)
            for key, v in sorted(by.items(), key=lambda x: -len(x[1]))[:a.top]:
                print("      %.2f running  while %s" % (sum(v) / len(v), key))

    # timeline of the average frame, from the RSX thread's flip
    if frame_ms and follow is not None:
        bin_us = a.bin * 1000
        bins = collections.defaultdict(list)
        for s in samples:
            if 0 <= s["phase"] < 3 * frame_ms * 1000:
                bins[int(s["phase"] // bin_us)].append(s)
        top_waits = collections.Counter(ppu_state(s["ppu"][follow], funcs, objects, with_lr=False)
                                        for s in samples if s["ppu"][follow][0] != "R")
        cols = [w for w, _ in top_waits.most_common(4)]
        draw_idx = next((int(k[1:]) for k, name in ppu_names.items() if name.startswith("NU::Draw")), None)
        print("\n== the average frame, from the RSX thread's flip (%.1f ms bins; columns are shares of the samples in the bin)" % a.bin)
        print("   wait columns (%s): " % a.thread + "; ".join("w%d = %s" % (i + 1, w) for i, w in enumerate(cols)))
        print("   ms    samples  rsx busy  empty  sema  gpu  rec | main run  " + "  ".join("w%d " % (i + 1) for i in range(len(cols))) +
              " | draw run | spu run | draws")
        for b in sorted(bins):
            ss = bins[b]
            m = len(ss)
            rs = collections.Counter(rsx_state(s) for s in ss)
            sema = sum(v for k, v in rs.items() if k.startswith("wait semaphore"))
            line = "  %5.1f  %6d   %5.0f%%  %4.0f%% %4.0f%% %4.0f%% %4.0f%% |  %5.0f%%  " % (
                b * a.bin, m, pct(rs.get("busy", 0), m), pct(rs.get("FIFO empty", 0) + rs.get("FIFO jump to self", 0), m),
                pct(sema, m), pct(rs.get("wait GPU fence", 0), m), pct(rs.get("wait RSX Recorder", 0), m),
                pct(sum(1 for s in ss if s["ppu"][follow][0] == "R"), m))
            mw = collections.Counter(ppu_state(s["ppu"][follow], funcs, objects, with_lr=False) for s in ss)
            line += "  ".join("%3.0f%%" % pct(mw.get(w, 0), m) for w in cols)
            if draw_idx is not None:
                line += " |  %5.0f%%" % pct(sum(1 for s in ss if s["ppu"][draw_idx][0] == "R"), m)
            line += " |  %5.2f" % (sum(sum(1 for st, pc in s["spu"] if st == "R") for s in ss) / m)
            line += " | %5.0f" % (sum(s["draws"] for s in ss) / m)
            print(line)

    wake_report(samples, wakes, all_ppu, funcs, threads, objects, frame_ms, a.top)


def thread_name(tid, threads, all_ppu):
    if tid == 0:
        return "a host thread (timer, RSX vblank...)"
    if tid == 0x55555555:
        return "the RSX thread"
    if tid in all_ppu:
        return all_ppu[tid]
    for k, (i, name) in threads.items():
        if i == tid:
            return name
    return "0x%x" % tid


def wake_report(samples, wakes, all_ppu, funcs, threads, objects, frame_ms, top):
    if not wakes:
        return
    span_s = (samples[-1]["t"] - samples[0]["t"]) / 1e6
    flips = sorted({s["flips"]: s["t"] - s["phase"] for s in samples}.items())
    flip_times = [t for _, t in flips]
    import bisect
    print("\n== who wakes whom (v02.60 wake log: %d wakes, %.0f a second)" % (len(wakes), len(wakes) / span_s if span_s else 0))
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for t, waker, woken, obj, fi in wakes:
        i = bisect.bisect_right(flip_times, t) - 1
        phase = (t - flip_times[i]) / 1000.0 if i >= 0 else -1
        by[(woken, obj)][(waker, fi)].append(phase)
    followed = {i for i, _ in threads.values()}
    rows = sorted(by.items(), key=lambda x: -sum(len(v) for v in x[1].values()))
    for (woken, obj), wk in rows:
        if woken not in followed and len(rows) > top:
            continue
        tot = sum(len(v) for v in wk.values())
        what = objects.get(obj, "0x%x" % obj)
        print("  %s woken from %s: %.1f a frame" % (thread_name(woken, threads, all_ppu), what, tot / max(span_s * 1000 / frame_ms, 1) if frame_ms else 0))
        for (waker, fi), ph in sorted(wk.items(), key=lambda x: -len(x[1]))[:4]:
            ph.sort()
            print("      %5.1f%% by %s%s, at %.1f ms after the flip (p10 %.1f, p90 %.1f)" % (
                100.0 * len(ph) / tot, thread_name(waker, threads, all_ppu), (" in " + funcs[fi]) if fi in funcs else "",
                ph[len(ph) // 2], ph[len(ph) // 10], ph[9 * len(ph) // 10]))


if __name__ == "__main__":
    main()
