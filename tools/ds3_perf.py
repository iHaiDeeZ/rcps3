"""ds3_perf.py <console ip> <variant> [<variant> ...]

Dead Space 3's title scene as a frame-rate test (base PS4): no save, no presses. The game is started for each
variant in turn (boot-direct, the installed executable), the scene's second part - 3D, music, 21-22 fps, six SPU
threads busy as in gameplay - runs from about 110 s, and the 5 s perf reports from 140 s to 230 s are taken.

A variant is "own" (the game's settings) or settings for /data/rpcs3/test-settings.txt separated by ";":
    "Core/SPU loop detection = true"   "Core/Max SPURS Threads = 5; Core/SPU loop detection = true"
or "opt:<switch>=on|off" for a PS4 optimization switch set right after the start,
or "file:<name>=<text>" for a file /data/rpcs3/<name> a test build reads at its start (removed at the end).
--exe <name> starts the game in /data/rpcs3/exe/<name>.bin (tools/push_exe.py) instead of the installed build.
Test settings are read and removed by the next game start and never saved. One start a side is not a result.
At the end the app goes back to the installed executable's game list.
"""
import ftplib, io, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook
import pgo_train

ISO = "Dead Space 3.iso"
FILE = "/data/rpcs3/test-settings.txt"
FROM, TO = 140, 230


def ftp(ip):
    f = ftplib.FTP(); f.connect(ip, 2121, timeout=60); f.login(); return f


def set_file(ip, lines):
    f = ftp(ip)
    try:
        if lines:
            f.storbinary("STOR " + FILE, io.BytesIO(("\n".join(lines) + "\n").encode()))
        else:
            try: f.delete(FILE)
            except ftplib.all_errors: pass
    finally:
        f.quit()


def hook(ip, line):
    h = ps4hook.Hook(ip, timeout=30)
    try: return h.cmd(line)
    finally: h.close()


def uptime(ip):
    m = re.search(r"^uptime +(\d+)", hook(ip, "info"), re.M)
    return int(m.group(1)) if m else -1


FILES = set()


def put(ip, name, text):
    f = ftp(ip)
    try:
        if text is None:
            try: f.delete("/data/rpcs3/" + name)
            except ftplib.all_errors: pass
        else:
            f.storbinary("STOR /data/rpcs3/" + name, io.BytesIO((text + "\n").encode()))
    finally:
        f.quit()


def measure(ip, variant, exe=None):
    parts = [v.strip() for v in variant.split(";") if v.strip()]
    opts = [v[4:] for v in parts if v.startswith("opt:")]
    files = dict(v[5:].split("=", 1) for v in parts if v.startswith("file:"))
    sets = [v for v in parts if v != "own" and not v.startswith("opt:") and not v.startswith("file:")]
    set_file(ip, sets or None)
    for name in FILES - set(files):
        put(ip, name, None)
    for name, text in files.items():
        put(ip, name, text)
        FILES.add(name)
    h = pgo_train.boot(ip, ISO, "/data/rpcs3/exe/%s.bin" % exe if exe else None)
    try:
        h.cmd("pad on")
        for o in opts:
            name, state = o.split("=")
            h.cmd("opt %s %s" % (name.strip(), state.strip()))
        info = h.cmd("info")
    finally:
        h.close()
    got = re.search(r"^test settings (.*)$", info, re.M)
    while uptime(ip) < TO + 3:
        time.sleep(10)
    trace = hook(ip, "trace 3000")
    fps, busy, draws = [], {}, []
    n = 0
    for l in trace.splitlines():
        m = re.match(r"\[ *([\d.]+)\] perf: ([\d.]+) frames/s.*?\| (.*)$", l.strip())
        if m and FROM <= float(m.group(1)) <= TO:
            fps.append(float(m.group(2)))
            n += 1
            for part in m.group(3).split(", "):
                pm = re.match(r"(.+?) (\d+)%$", part.strip())
                if pm:
                    name = re.sub(r"\[0x[0-9a-f]+\] ?", " ", pm.group(1)).strip()
                    busy[name] = busy.get(name, 0) + int(pm.group(2))
        m = re.match(r"\[ *([\d.]+)\] rsx: \d+ frames, draws/frame median (\d+)", l.strip())
        if m and FROM <= float(m.group(1)) <= TO:
            draws.append(int(m.group(2)))
    fps.sort()
    top = sorted(busy.items(), key=lambda kv: -kv[1])[:8]
    print("%-58s fps %.2f (median %.1f, n %d) draws %s | %s%s" % (
        variant[:58], sum(fps) / max(len(fps), 1), fps[len(fps) // 2] if fps else 0, len(fps),
        sorted(draws)[len(draws) // 2] if draws else "?",
        ", ".join("%s %d%%" % (k[:22], v / max(n, 1)) for k, v in top),
        "" if not sets else " | applied: %s" % (got.group(1).strip()[:60] if got else "NOT APPLIED")), flush=True)


def main():
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        i = args.index("--exe")
        exe = args[i + 1]
        del args[i:i + 2]
    ip = args[0]
    try:
        for v in args[1:]:
            try:
                measure(ip, v, exe)
            except Exception as e:
                print("%s: %s: %s" % (v, type(e).__name__, e), flush=True)
    finally:
        try:
            set_file(ip, None)
            for name in FILES:
                put(ip, name, None)
        except Exception:
            pass
        try:
            print("back at the game list: " + pgo_train.to_menu(ip), flush=True)
        except Exception as e:
            print("NOT at the game list (%s: %s)" % (type(e).__name__, e), flush=True)


if __name__ == "__main__":
    main()
