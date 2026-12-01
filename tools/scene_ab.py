"""scene_ab.py <console ip> <exe> <scene> <seconds per phase> <rounds> "<hook line A>" "<hook line B>"

A live A/B of two hook lines (an optimization switch on and off, mostly) inside one of ab_twin.py's scenes, in one
start of the game - so nothing that differs from start to start is in the comparison:
  exe     main (the installed executable), twin, or a test build's name (tools/push_exe.py)
  scene   infamous (its title: 10,000 draws a frame, the RSX thread at its limit), tekken (the Practice fight),
          sonic (the first 3D scene)
The game is played into the scene as ab_twin.py does; then the two lines are sent in turn (A, B, B, A, ...), each
followed by a phase whose 5 s reports are averaged, the first one dropped. Per phase: frame rate, draws a frame, how
busy the RSX thread was, and from those the RSX thread's time per draw (busy share / frames / draws) - the number
that still moves when something else limits the frame rate. At the end the means of both sides, line A is sent
again and the app goes back to the game list.
    scene_ab.py 192.168.0.90 kit1 infamous 30 3 "opt radv-pipeline-switch on" "opt radv-pipeline-switch off"
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pgo_train
from ab_twin import exe_arg
from pgo_train import Lost, Run, tekken_to_offline_menu


def to_scene(r, scene):
    if scene == "infamous":
        return r.until(9000, 99999, 300, "the title")
    if scene == "tekken":
        if not tekken_to_offline_menu(r):
            return False
        for k in range(6):
            r.press("down", 0.5)
        for k in range(4):
            r.press("cross", 3)
        time.sleep(50)
        return r.until(600, 1400, 80, "the Practice fight")
    if scene == "sonic":
        r.wait_up(85)
        return r.until(1040, 1100, 240, "the 3D scene", presses=("start", "cross"))
    sys.exit("scene: infamous, tekken or sonic")


def rsx_busy(threads):
    m = re.search(r"rsx::thread\S* (\d+)%", threads) or re.search(r"\bRSX\S* (\d+)%", threads)
    return int(m.group(1)) if m else 0


def main():
    if len(sys.argv) < 8:
        sys.exit(__doc__)
    ip, exe, scene, secs, rounds, a, b = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6], sys.argv[7]
    res = {a: [], b: []}
    r = None
    try:
        r = Run(ip, scene, exe_arg(exe))
        info = r.cmd("info")
        v = re.search(r"^version +(.*)$", info, re.M)
        m = re.search(r"^build +(.*)$", info, re.M)
        print("%s: version %s, build %s" % (exe, v.group(1).strip() if v else "?", m.group(1).strip() if m else "?"), flush=True)
        if not to_scene(r, scene):
            return
        order = []
        for k in range(rounds):
            order += [a, b] if k % 2 == 0 else [b, a]
        for line in order:
            reply = r.cmd(line).strip().splitlines()
            r.report()  # the report the line fell into
            r.report()
            rows = []
            t0 = time.time()
            while time.time() - t0 < secs:
                up, fps, draws, thr = r.report()
                rows.append((fps, draws, rsx_busy(thr)))
            n = max(len(rows), 1)
            fps = sum(x[0] for x in rows) / n
            draws = sum(x[1] for x in rows) / n
            busy = sum(x[2] for x in rows) / n
            per = busy * 10000.0 / (fps * draws) if fps and draws else 0.0  # us of the RSX thread per draw
            res[line].append((fps, draws, busy, per))
            print("%-34s fps %6.2f | draws %6.0f | RSX thread %5.1f%% | %6.2f us/draw | %s" % (
                line[:34], fps, draws, busy, per, reply[0][:60] if reply else ""), flush=True)
        print()
        means = {}
        for line in (a, b):
            x = res[line]
            n = max(len(x), 1)
            means[line] = [sum(v[i] for v in x) / n for i in range(4)]
            print("%-34s fps %6.2f | draws %6.0f | RSX thread %5.1f%% | %6.2f us/draw  (%d phases)" % (
                (line[:34],) + tuple(means[line]) + (len(x),)), flush=True)
        if means[b][0] and means[b][3]:
            print("A against B: frame rate %+.1f%%, RSX time per draw %+.1f%%" % (
                (means[a][0] / means[b][0] - 1) * 100, (means[a][3] / means[b][3] - 1) * 100), flush=True)
    except Lost as e:
        print("LOST: %s" % e, flush=True)
    finally:
        if r:
            try:
                r.cmd(a)
            except Exception:
                pass
            r.close()
        try:
            print("back at the game list: " + pgo_train.to_menu(ip), flush=True)
        except Exception as e:
            print("NOT at the game list (%s: %s)" % (type(e).__name__, e), flush=True)


if __name__ == "__main__":
    main()
