"""sample_scenes.py <console ip> [scene ...]     where the threads' time goes, scene by scene (the installed build)

Starts each game, plays it into its scene as tools/ab_twin.py does, turns the hook's sampler on for 15 s and prints,
for the game's main thread, the RSX thread and every other thread that is busy: what share of its samples is
recompiled game code, the emulator's own code by area, and waiting in system libraries - and the functions on top.
For the main thread also the recompiled PPU functions it ran most ("jit").

Scenes: sonic (the first 3D scene), tekken (Offline Mode menu, then the Practice fight), infamous (title).
Default: all three, about 12 minutes. The symbols are the installed version's (~/rpcs3-build/oelf/v<version>.elf).
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook
from pgo_train import Lost, Run, tekken_to_offline_menu

SECONDS = int(os.environ.get("SAMPLE_SECONDS", "15"))  # the sampler's own log gets a window every 10 s


def sample(r, label):
    r.cmd("profiler on")
    time.sleep(SECONDS)
    st = r.cmd("status")
    perf = [l for l in st.splitlines() if " perf: " in l]
    busy = ps4hook.parse_perf(perf[-1])["busy"] if perf else {}
    print("\n######## %s" % label, flush=True)
    if perf:
        print(perf[-1].strip()[:400], flush=True)
    rep = ps4hook.top(r.h, "all", quiet=True)
    jit = r.cmd("jit main_thread 22")
    r.cmd("profiler off")
    shown = 0
    for tname, (total, funcs, groups) in rep.items():
        b = max([v for k, v in busy.items() if k in tname or tname in k] or [0])
        main = "main_thread" in tname
        rsx = tname.startswith("rsx::thread")
        if not (main or rsx or b >= 25):
            continue
        shown += 1
        print("\n== %s: %d samples%s" % (tname, total, ", busy %d%%" % b if b else ""), flush=True)
        for g, c in groups.most_common():
            print("  %5.1f%%  %s" % (100.0 * c / total, g), flush=True)
        print("  -- functions", flush=True)
        for f, c in funcs.most_common(26 if (main or rsx) else 8):
            print("  %5.1f%%  %s" % (100.0 * c / total, f[:150]), flush=True)
    print("\n-- the recompiled PPU functions the main thread ran most", flush=True)
    for l in jit.splitlines()[:26]:
        print("  " + l.rstrip()[:160], flush=True)


def scene_sonic(r):
    r.wait_up(85)
    if r.until(1040, 1100, 240, "the 3D scene", presses=("start", "cross")):
        sample(r, "Sonic the Hedgehog, the first 3D scene")


def scene_tekken(r):
    if tekken_to_offline_menu(r):
        sample(r, "Tekken 6, Offline Mode menu")
        for k in range(6):
            r.press("down", 0.5)
        for k in range(4):
            r.press("cross", 3)
        time.sleep(50)
        if r.until(850, 1150, 80, "the Practice fight"):
            sample(r, "Tekken 6, Practice fight")


def scene_infamous(r):
    if r.until(9900, 10500, 300, "the title"):
        sample(r, "inFamous, title")


SCENES = {"sonic": scene_sonic, "tekken": scene_tekken, "infamous": scene_infamous}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ip = sys.argv[1]
    scenes = sys.argv[2:] or list(SCENES)
    t0 = time.time()
    for scene in scenes:
        print("\n== %s (%.0f min in)" % (scene, (time.time() - t0) / 60), flush=True)
        r = None
        try:
            r = Run(ip, scene)
            info = r.cmd("info")
            print("  " + " | ".join(l for l in info.splitlines() if l.split(" ")[0] in ("version", "build")), flush=True)
            SCENES[scene](r)
        except Lost as e:
            print("  LOST: %s" % e, flush=True)
        finally:
            if r:
                r.close()
    print("\ndone in %.0f min" % ((time.time() - t0) / 60), flush=True)


if __name__ == "__main__":
    main()
