"""ab_twin.py <console ip> <rounds> <scene> [scene ...] [--exe <executable> ...]

Builds of the same source compared on one install (docs/pgo.md), start after start. Without --exe: the package's
first executable (eboot.bin) and its twin (eboot-twin.bin). With --exe, two or more of:
  main      the installed package's executable
  twin      the package's second one
  <name>    a test build put on the console by tools/push_exe.py: /data/rpcs3/exe/<name>.bin
  <path>    any executable on the console
Per scene and round each is started once, in turn - in the order given, then backwards in the next round, so that
whatever drifts between starts falls on all - each played into the scene by the pad, and the 5 s reports there are
taken.

Scenes (the disc images as in pgo_train.py):
  infamous  inFamous: its title scene, 10,000 draws a frame - the RSX thread at its limit (8 reports)
  tekken    Tekken 6: the Offline Mode menu (6 reports), then a Practice fight (8 reports)
  sonic     Sonic the Hedgehog: the first 3D scene, reached by blind Start / Cross presses (8 reports)
Per start: mean frame rate, spread, draws. At the end, per scene part: the means of the starts of every build and
the difference to the first one. One start a side is not a result: two rounds at least. From start to start the
same build differs by 0.2-0.3% in Tekken 6's fight, 0.5-1% in Sonic's scene and Tekken 6's menu, up to 2.5% in
inFamous' title (v02.92): what is to be seen decides the scene.

Only the reports whose draws are the scene's count (inFamous' title 9,900-10,500, Tekken's menu 560-640, its fight
850-1,150, Sonic's scene 1,040-1,100): a late press or the game itself can move on in the middle, and a start can
take another way through the menus altogether (3 of 24 starts on v02.92 did one or the other, and a mean came out
5 fps too high). The line says how many reports were counted; a start with fewer than half does not count at all.
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pgo_train import Lost, Run


def measure(r, n, lo, hi):
    """n reports; only those whose draws are within [lo, hi] are the scene. None when fewer than half of them are:
    the start took another way (a press landed elsewhere, the game moved on) and does not count."""
    r.report()  # the report the last press fell into
    rows = [r.report() for k in range(n)]
    kept = [x for x in rows if lo <= x[2] <= hi]
    if len(kept) * 2 < n:
        print("  not the scene: %d of %d reports within %d-%d draws (%s) - this start does not count" % (
            len(kept), n, lo, hi, ", ".join(str(x[2]) for x in rows)), flush=True)
        return None
    f = [x[1] for x in kept]
    mean = sum(f) / len(f)
    sd = (sum((v - mean) ** 2 for v in f) / (len(f) - 1)) ** 0.5 if len(f) > 1 else 0.0
    return mean, sd, min(f), max(f), sum(x[2] for x in kept) / len(kept), kept[-1][3], len(kept), len(rows)


def scene_infamous(r, out):
    if r.until(9000, 99999, 300, "the title"):
        out("infamous title", measure(r, 8, 9900, 10500))


def scene_tekken(r, out):
    r.wait_up(80)
    r.press("start", 6); r.press("start", 6); r.press("cross", 10)
    r.press("down", 0.6); r.press("cross", 9)
    if r.until(520, 720, 45, "the Offline Mode menu"):
        out("tekken menu", measure(r, 6, 560, 640))
        for k in range(6):
            r.press("down", 0.5)
        for k in range(4):
            r.press("cross", 3)
        time.sleep(50)
        if r.until(600, 1400, 80, "the Practice fight"):
            out("tekken fight", measure(r, 8, 850, 1150))  # 958-1,040 draws in every fight report so far


def scene_sonic(r, out):
    # blind Start / Cross presses, one per report, until the first 3D scene is up (1,066-1,069 draws, steady)
    r.wait_up(85)
    if r.until(1040, 1100, 240, "the 3D scene", presses=("start", "cross")):
        out("sonic 3D scene", measure(r, 8, 1040, 1100))


SCENES = {"infamous": scene_infamous, "tekken": scene_tekken, "sonic": scene_sonic}


def exe_arg(exe):
    """what pgo_train.boot sends: None = the plain boot-direct (the installed executable)"""
    if exe == "main":
        return None
    if exe == "twin" or "/" in exe:
        return exe
    return "/data/rpcs3/exe/%s.bin" % exe


def main():
    args = sys.argv[1:]
    exes = []
    while "--exe" in args:
        i = args.index("--exe")
        exes.append(args[i + 1])
        del args[i:i + 2]
    exes = exes or ["main", "twin"]
    if len(args) < 3 or len(exes) < 2:
        sys.exit(__doc__)
    ip, rounds, scenes = args[0], int(args[1]), args[2:]
    results = {}  # part -> "build (exe)" -> [means]
    order = []    # the builds in the order given, as they named themselves
    t0 = time.time()
    for scene in scenes:
        for rnd in range(rounds):
            for exe in (exes if rnd % 2 == 0 else exes[::-1]):
                print("== %s, round %d, %s (%.0f min in)" % (scene, rnd + 1, exe, (time.time() - t0) / 60), flush=True)
                r = None
                try:
                    r = Run(ip, scene, exe_arg(exe))
                    info = r.cmd("info")
                    m = re.search(r"^build +(.*)$", info, re.M)
                    build = m.group(1).strip() if m else "?"
                    v = re.search(r"^version +(.*)$", info, re.M)
                    print("  %s: version %s, build %s" % (exe, v.group(1).strip() if v else "?", build), flush=True)
                    key = "%s (%s)" % (build, exe)
                    if key not in order:
                        order.append(key)

                    def out(part, res, build=build, key=key):
                        if res is None:
                            return
                        mean, sd, lo, hi, draws, threads, kept, taken = res
                        print("  %-15s %-15s %6.2f fps (sd %.2f, %.1f-%.1f) at %.0f draws%s | %s" % (
                            part, build, mean, sd, lo, hi, draws,
                            "" if kept == taken else " - %d of %d reports, the scene moved on" % (kept, taken),
                            threads[:110]), flush=True)
                        results.setdefault(part, {}).setdefault(key, []).append(mean)

                    SCENES[scene](r, out)
                except Lost as e:
                    print("  LOST: %s" % e, flush=True)
                finally:
                    if r:
                        r.close()
    print("\n== summary (%.0f min)" % ((time.time() - t0) / 60), flush=True)
    for part, by in results.items():  # (order: as first seen, and round 1 goes through the executables as given)
        names = [k for k in order if k in by]
        for n in names:
            v = by[n]
            print("%-15s %-34s %6.2f fps  (starts: %s)" % (part, n, sum(v) / len(v), ", ".join("%.2f" % x for x in v)), flush=True)
        if len(names) >= 2:
            a = sum(by[names[0]]) / len(by[names[0]])
            for n in names[1:]:
                b = sum(by[n]) / len(by[n])
                print("%-15s %s over %s: %+.1f%%" % (part, n, names[0], (b / a - 1) * 100), flush=True)


if __name__ == "__main__":
    main()
