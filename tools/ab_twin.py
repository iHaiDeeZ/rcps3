"""ab_twin.py <console ip> <rounds> <scene> [scene ...]

Two builds of the same source compared on one install (docs/pgo.md): the package's first executable (eboot.bin) and
its twin (eboot-twin.bin, the hook's "boot-exe twin <path>"). Per scene and round both are started once, in turn -
main, twin, then twin, main in the next round, so that whatever drifts between starts falls on both - each played
into the scene by the pad, and the 5 s reports there are taken.

Scenes (the disc images as in pgo_train.py):
  infamous  inFamous: its title scene, 10,000 draws a frame - the RSX thread at its limit (8 reports)
  tekken    Tekken 6: the Offline Mode menu (6 reports), then a Practice fight (8 reports)
  sonic     Sonic the Hedgehog: the first 3D scene, reached by blind Start / Cross presses (8 reports)
Per start: mean frame rate, spread, draws. At the end, per scene part: the means of the starts of either build and
the difference. One start a side is not a result: two rounds at least.

A scene that stands still (inFamous' title, Sonic's scene, Tekken's menu) counts only the reports whose draws stay
within a few percent of the first one's: a late press or the game itself can move on in the middle (Sonic's fourth
start on v02.92 did after four reports, and its mean came out 5 fps too high). The line says how many were counted.
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pgo_train import Lost, Run


def measure(r, n, tol=None):
    """n reports; with tol, only those whose draws are within tol of the first one's are the scene"""
    r.report()  # the report the last press fell into
    rows = [r.report() for k in range(n)]
    kept = rows
    if tol is not None:
        base = rows[0][2]
        kept = [x for x in rows if abs(x[2] - base) <= tol * base]
    f = [x[1] for x in kept]
    mean = sum(f) / len(f)
    sd = (sum((v - mean) ** 2 for v in f) / (len(f) - 1)) ** 0.5 if len(f) > 1 else 0.0
    return mean, sd, min(f), max(f), sum(x[2] for x in kept) / len(kept), kept[-1][3], len(kept), len(rows)


def scene_infamous(r, out):
    if r.until(9000, 99999, 300, "the title"):
        out("infamous title", measure(r, 8, 0.02))


def scene_tekken(r, out):
    r.wait_up(80)
    r.press("start", 6); r.press("start", 6); r.press("cross", 10)
    r.press("down", 0.6); r.press("cross", 9)
    if r.until(520, 720, 45, "the Offline Mode menu"):
        out("tekken menu", measure(r, 6, 0.05))
        for k in range(6):
            r.press("down", 0.5)
        for k in range(4):
            r.press("cross", 3)
        time.sleep(50)
        if r.until(600, 1400, 80, "the Practice fight"):
            out("tekken fight", measure(r, 8))  # the fight's draws move with the fighters: every report counts


def scene_sonic(r, out):
    # blind Start / Cross presses, one per report, until the first 3D scene is up (1,066-1,069 draws, steady)
    r.wait_up(85)
    if r.until(900, 99999, 240, "a 3D scene", presses=("start", "cross")):
        out("sonic 3D scene", measure(r, 8, 0.02))


SCENES = {"infamous": scene_infamous, "tekken": scene_tekken, "sonic": scene_sonic}


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    ip, rounds, scenes = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    results = {}  # part -> build -> [means]
    t0 = time.time()
    for scene in scenes:
        for rnd in range(rounds):
            for exe in (("main", "twin") if rnd % 2 == 0 else ("twin", "main")):
                print("== %s, round %d, %s (%.0f min in)" % (scene, rnd + 1, exe, (time.time() - t0) / 60), flush=True)
                r = None
                try:
                    r = Run(ip, scene, None if exe == "main" else exe)  # main: the plain boot-direct
                    info = r.cmd("info")
                    m = re.search(r"^build +(.*)$", info, re.M)
                    build = m.group(1).strip() if m else "?"
                    v = re.search(r"^version +(.*)$", info, re.M)
                    print("  %s: version %s, build %s" % (exe, v.group(1).strip() if v else "?", build), flush=True)

                    def out(part, res, build=build, exe=exe):
                        mean, sd, lo, hi, draws, threads, kept, taken = res
                        print("  %-15s %-15s %6.2f fps (sd %.2f, %.1f-%.1f) at %.0f draws%s | %s" % (
                            part, build, mean, sd, lo, hi, draws,
                            "" if kept == taken else " - %d of %d reports, the scene moved on" % (kept, taken),
                            threads[:110]), flush=True)
                        results.setdefault(part, {}).setdefault("%s (%s)" % (build, exe), []).append(mean)

                    SCENES[scene](r, out)
                except Lost as e:
                    print("  LOST: %s" % e, flush=True)
                finally:
                    if r:
                        r.close()
    print("\n== summary (%.0f min)" % ((time.time() - t0) / 60), flush=True)
    for part, by in results.items():
        names = sorted(by)
        for n in names:
            v = by[n]
            print("%-15s %-24s %6.2f fps  (starts: %s)" % (part, n, sum(v) / len(v), ", ".join("%.2f" % x for x in v)), flush=True)
        if len(names) == 2:
            a, b = (sum(by[n]) / len(by[n]) for n in names)
            print("%-15s %s over %s: %+.1f%%" % (part, names[1], names[0], (b / a - 1) * 100), flush=True)


if __name__ == "__main__":
    main()
