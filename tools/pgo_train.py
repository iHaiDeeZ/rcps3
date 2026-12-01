"""pgo_train.py <console ip> <output folder> [scene ...]

The training run for a profile-guided build (docs/pgo.md): with the instrumented build installed and RPCS3 running,
starts the games below one after the other, plays each into a scene that is typical for it, and has the emulator write
its counts ("pgo-dump <scene>" -> /data/rpcs3/pgo/<scene>.profraw) before the next start - a game start is a new
process, and the counts live in the process. The .profraw files are fetched into <output folder> and deleted on the
console. Merge them afterwards:  llvm-profdata-21 merge -o rpcs3.profdata <output folder>/*.profraw

Scenes (default: all, about 30 minutes; PGO_TRAIN_VERBOSE=1 prints every 5 s report):
  tekken    Tekken 6: Offline Mode menu, then a Practice fight (RSX FIFO Fast, the fast path, SPU heavy)
  infamous  inFamous: its title scene, 10,000 draws a frame (the RSX thread at its limit, FIFO Atomic)
  gta       Grand Theft Auto IV: intro skipped, the first game scene (SPU jobs, call lists, 2,000 draws)
  sonic     Sonic the Hedgehog: title, menus, a 3D scene (blind Start / Cross presses)
  ttt2      Tekken Tag Tournament 2: notice, film, menu, the title's demo fight
  dmc4      Devil May Cry 4: start-up and logos, nothing pressed (on v02.91 it then sat at a static screen: its
            loading and menu code only. No blind presses here - a New Game could write over the save data)
The games' disc images are expected in /data/rpcs3/games under the names in ISO below.
"""
import ftplib, os, re, socket, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook

ISO = {
    "tekken": "Tekken 6 (USA) (En,Ja,Fr,De,Es,It,Ko,Ru).iso",
    "infamous": "Infamous (USA) (En,Fr,Es) (v02.00).iso",
    "gta": "Grand Theft Auto IV (USA) (En,Fr,De,Es,It).iso",
    "sonic": "Sonic the Hedgehog (USA) (En,Ja,Fr,De,Es,It).iso",
    "ttt2": "Tekken Tag Tournament 2 (USA) (En,Ja,Fr,De,Es,It,Ko,Ru).iso",
    "dmc4": "Devil May Cry 4 (USA).iso",
}


VERBOSE = bool(os.environ.get("PGO_TRAIN_VERBOSE"))  # every 5 s report on its own line: the timeline of a start


class Lost(Exception):
    pass


def boot(ip, iso, exe=None):
    """boot-direct restarts the process: send it on a plain socket, then wait for the hook to come back.
    exe: "twin" / "main" - the package's second or first executable (the hook's boot-exe, tools/ab_twin.py)"""
    s = socket.create_connection((ip, ps4hook.PORT), timeout=30)
    try:
        s.recv(4096)
    except OSError:
        pass
    s.sendall((("boot-exe %s " % exe if exe else "boot-direct ") + "/data/rpcs3/games/" + iso + "\n").encode())
    time.sleep(3)
    s.close()
    t0 = time.time()
    while time.time() - t0 < 180:
        time.sleep(3)
        try:
            h = ps4hook.Hook(ip, timeout=60)
        except OSError:
            continue
        m = re.search(r"^uptime +(\d+)", h.cmd("info"), re.M)
        if m and int(m.group(1)) < 120:
            return h
        h.close()
    raise Lost("the app did not come back after boot-direct")


def _uptime(ip):
    h = ps4hook.Hook(ip, timeout=20)
    try:
        info = h.cmd("info")
    finally:
        h.close()
    m = re.search(r"^uptime +(\d+)", info, re.M)
    return (int(m.group(1)) if m else None), info


def to_menu(ip):
    """Hand the console back at the end of a scripted run: the installed executable at its game list.

    "quit" only stops the game - the app then idles with a blank screen until the next boot. A test run left the base
    PS4 like that (2026-11-30), and the app ended six minutes later with a crash report in the console's error
    history. v02.94 has the hook's "menu" for this; an older executable does not know it and is told to boot a path
    that does not exist instead, which also ends in the list (the app restarts, the boot fails, Big Picture stays).
    Returns the version / build / game / state lines of "info" once the app is back; Lost when it is not.
    Nothing is sent when the app is at a game list already ("info": no game, state running - after a "quit" it is the
    stopped game's ID and state stopped)."""
    def brief(info):
        return " | ".join(l for l in info.splitlines() if l.split(" ")[0] in ("version", "build", "game", "state"))

    def at_list(info):
        return bool(re.search(r"^game\s*$", info, re.M)) and bool(re.search(r"^state running", info, re.M))

    try:
        before, info = _uptime(ip)
    except OSError:
        before, info = None, ""
    if at_list(info):
        return brief(info)
    for line in ("menu", "boot /data/rpcs3/games/-"):
        try:
            s = socket.create_connection((ip, ps4hook.PORT), timeout=30)
        except OSError:
            break
        try:
            s.recv(4096)
        except OSError:
            pass
        s.sendall((line + "\n").encode())
        time.sleep(3)
        s.close()
        t0 = time.time()
        while time.time() - t0 < 45:
            time.sleep(3)
            try:
                up, info = _uptime(ip)
            except OSError:
                continue
            if up is not None and (before is None or up < before):  # a new process
                t1 = time.time()
                while time.time() - t1 < 60:  # (an older executable: the boot that fails, then the list)
                    time.sleep(4)
                    try:
                        info = _uptime(ip)[1]
                    except OSError:
                        continue
                    if at_list(info):
                        return brief(info)
                raise Lost("the app restarted but is not at its game list: " + brief(info))
    raise Lost("the app did not go back to its game list")


class Run:
    def __init__(self, ip, scene, exe=None):
        self.ip = ip
        self.h = boot(ip, ISO[scene], exe)
        try:
            # the stand-in controller: the hook's presses count only while a controller is connected, and the
            # console's own switches itself off after idling (two starts on the Pro sat at Tekken 6's film)
            self.h.cmd("pad on")
        except Exception:
            pass
        self.seen = None
        self.up = 0.0
        self.seen_at = time.time()

    def cmd(self, c):
        try:
            return self.h.cmd(c)
        except Exception as e:
            raise Lost("hook lost (%s)" % type(e).__name__)

    def report(self):
        t0 = time.time()
        while time.time() - t0 < 60:
            time.sleep(1.0)
            st = self.cmd("status")
            m = re.search(r"\[\s*([\d.]+)\] perf: ([\d.]+) frames/s.*?\| (.*)", st)
            if not m or m.group(1) == self.seen:
                continue
            up = float(m.group(1))
            if up < self.up - 20:
                raise Lost("the app restarted (a game thread died?)")
            self.seen = m.group(1); self.up = up; self.seen_at = time.time()
            d = re.search(r"draws/frame median (\d+)", st)
            draws = int(d.group(1)) if d else 0
            if VERBOSE:
                print("    %6.0f s %6.1f fps %6d draws" % (up, float(m.group(2)), draws), flush=True)
            return up, float(m.group(2)), draws, m.group(3)
        raise Lost("no report for 60 s")

    def now(self):
        return self.up + (time.time() - self.seen_at)

    def wait_up(self, t):
        while self.now() < t:
            self.report()

    def until(self, lo, hi, limit, what, presses=()):
        """reports until the draws are within [lo, hi]; the presses given, in turn, one per report meanwhile"""
        t0 = time.time(); k = 0; up = fps = draws = 0
        while time.time() - t0 < limit:
            up, fps, draws, thr = self.report()
            if lo <= draws <= hi:
                print("  %s at %.0f s (%.1f fps, %d draws)" % (what, up, fps, draws), flush=True)
                return True
            if presses:
                self.press(presses[k % len(presses)]); k += 1
        print("  %s: not reached (%d draws, %.1f fps at %.0f s) - going on" % (what, draws, fps, up), flush=True)
        return False

    def press(self, b, pause=0.0):
        self.cmd("press " + b)
        if pause:
            time.sleep(pause)

    def stay(self, seconds, what):
        t0 = time.time(); rows = []
        while time.time() - t0 < seconds:
            up, fps, draws, thr = self.report()
            rows.append((fps, draws))
        if rows:
            print("  %s: %.0f s, %.1f fps at %.0f draws" % (what, seconds, sum(r[0] for r in rows) / len(rows),
                                                          sum(r[1] for r in rows) / len(rows)), flush=True)

    def dump(self, name, out):
        self.cmd("pgo-dump " + name)
        time.sleep(4)
        line = [l for l in self.cmd("trace 40").splitlines() if "pgo:" in l]
        print("  " + (line[-1].strip()[:150] if line else "no pgo: line in the trace - is this the instrumented build?"), flush=True)
        f = ftplib.FTP(); f.connect(self.ip, 2121, timeout=120); f.login()
        path = "/data/rpcs3/pgo/%s.profraw" % name
        local = os.path.join(out, name + ".profraw")
        try:
            with open(local, "wb") as fh:
                f.retrbinary("RETR " + path, fh.write)
            f.delete(path)
            print("  fetched %s (%.1f MiB)" % (local, os.path.getsize(local) / 1048576.0), flush=True)
        except ftplib.all_errors as e:
            print("  fetching %s failed: %s" % (path, e), flush=True)
        f.quit()

    def close(self):
        try:
            self.h.close()
        except Exception:
            pass


def tekken_to_offline_menu(r):
    """Tekken 6 by its screens' draws (seen with hook screenshots on the Pro, 2026-11-30): the opening film (4)
    -Start-> the battle position dialog (150-205) -Cross-> the main menu, NOW LOADING for 15-20 s (210-260, every
    press ignored) then loaded (680-780) -Down, Cross-> the Offline Mode menu (560-640). By the clock, Down and
    Cross landed at the end of that loading - a second early in some starts, which then idled at the main menu."""
    r.wait_up(80)
    r.press("start", 6)
    t0 = time.time(); pressed = 0
    while True:
        up, fps, draws, thr = r.report()
        # loaded: 680-780 draws on the Pro, 608 on the base PS4 (other save data); everything before it is under 300
        if draws >= 580:
            print("  the main menu at %.0f s (%.1f fps, %d draws)" % (up, fps, draws), flush=True)
            break
        if time.time() - t0 > 120:
            print("  the main menu: not reached (%d draws, %.1f fps at %.0f s)" % (draws, fps, up), flush=True)
            return False
        if draws < 20:
            r.press("start")      # still the film (or the title): Start again
        elif draws <= 205 and time.time() - pressed > 12:
            r.press("cross")      # the dialog: confirm it (once in 12 s: a press during NOW LOADING is lost anyway)
            pressed = time.time()
    main = draws
    time.sleep(1.5)
    r.press("down", 0.6); r.press("cross", 9)
    # the Offline Mode menu: 560-640 draws, and not the main menu's count (596 against 608 on the base PS4)
    t0 = time.time()
    while time.time() - t0 < 45:
        up, fps, draws, thr = r.report()
        if 520 <= draws <= 660 and abs(draws - main) >= 6:
            print("  the Offline Mode menu at %.0f s (%.1f fps, %d draws)" % (up, fps, draws), flush=True)
            return True
    print("  the Offline Mode menu: not reached (%d draws, %.1f fps at %.0f s)" % (draws, fps, up), flush=True)
    return False


def scene_tekken(r):
    if tekken_to_offline_menu(r):
        r.stay(25, "menu")
        for k in range(6):
            r.press("down", 0.5)
        for k in range(4):
            r.press("cross", 3)
        time.sleep(50)
        if r.until(600, 1400, 80, "the Practice fight"):
            r.stay(70, "fight")


def scene_infamous(r):
    if r.until(9000, 99999, 300, "the title"):
        r.stay(60, "title")


def scene_gta(r):
    while True:
        up, fps, draws, thr = r.report()
        if (up >= 150 and draws >= 300) or up > 360:
            break
    r.report()
    for n in range(5):
        r.press("cross")
        ok = False
        for k in range(3):
            up, fps, draws, thr = r.report()
            if (fps >= 20 and draws < 200) or draws >= 1300:
                ok = True
                break
        if ok:
            break
    if r.until(1300, 99999, 120, "the game scene"):
        r.stay(100, "game scene")


def scene_sonic(r):
    r.wait_up(85)
    if r.until(900, 99999, 240, "a 3D scene", presses=("start", "cross")):
        r.stay(60, "3D scene")
    else:
        r.stay(20, "menus")


def scene_ttt2(r):
    # the presses count from the first screen, not from the start: on the instrumented build's first start the
    # game was still loading at 70 s (nothing drawn until ~120 s) and all four presses went nowhere
    r.wait_up(70)
    r.until(1, 99999, 200, "the first screen")
    time.sleep(6)
    r.press("cross", 10); r.press("cross", 10); r.press("cross", 14); r.press("start", 20)
    if r.until(250, 99999, 150, "menu or demo fight"):
        r.stay(110, "menu / demo fight")


def scene_dmc4(r):
    r.wait_up(60)
    r.stay(150, "logos and demo")


SCENES = {"tekken": scene_tekken, "infamous": scene_infamous, "gta": scene_gta, "sonic": scene_sonic,
          "ttt2": scene_ttt2, "dmc4": scene_dmc4}


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ip, out = sys.argv[1], sys.argv[2]
    scenes = sys.argv[3:] or list(SCENES)
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    for scene in scenes:
        print("== %s (%.0f min in)" % (scene, (time.time() - t0) / 60), flush=True)
        r = None
        try:
            r = Run(ip, scene)
            SCENES[scene](r)
            r.dump(scene, out)
        except Lost as e:
            print("  LOST: %s" % e, flush=True)
        finally:
            if r:
                r.close()
    print("done in %.0f min" % ((time.time() - t0) / 60), flush=True)


if __name__ == "__main__":
    main()
