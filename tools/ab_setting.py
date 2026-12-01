"""ab_setting.py <console ip> <rounds> <scene> "<path> = <value>" ["<path> = <value>" ...] [--exe <executable>]

What a setting that only takes effect at a game's start is worth: the game is started in turn with its own settings
and with the given ones on top (v02.94's test settings: /data/rpcs3/test-settings.txt, read and deleted by the next
game start, never saved, taken back when the game stops - nobody's config file is touched), played into the scene as
tools/ab_twin.py does, and the frame rate, the threads' busy shares and the trace's submit lines are taken there.

  <path>      as in config.yml, e.g. "Video/Multithreaded RSX = true"
  --exe       the executable to start the game in: main (the installed one; default), twin, a test build's name
              (tools/push_exe.py: /data/rpcs3/exe/<name>.bin) or a path. It has to be v02.94 or newer - an older
              one ignores the file; the script sees that in "info" and does not count the start.
  --sample    after each measurement: the sampler for 32 s, and the log (samples.log) fetched to
              out/samples-<scene>-<own|test>-<round>.log (tools/samples_log.py reads it)
  --opt <name>  in the first start with the game's own settings, after the measurement: a live A/B of that
              optimization switch in the scene (ps4hook.py's "ab": 20 s phases, on / off / off / on), the trace's
              "snr:" lines of those phases, and the switch put back as it was
  --skip <n>  leave out the first n starts of the order (to go on with a run that was cut short: the order is
              own, test, test, own, ...)

Scenes: infamous, tekken, sonic (ab_twin.py). The order alternates per round. One start a side is not a result.
At the end, whatever happened: the file is removed, the last game is quit and the app is sent back to the installed
executable's game list (pgo_train.to_menu - "quit" alone leaves the screen blank).
"""
import ftplib, io, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ab_twin
import errhist
import ps4hook
from pgo_train import Lost, Run, to_menu

FILE = "/data/rpcs3/test-settings.txt"
LINES = ("submits:", "submit causes:", "flush requests:", "test settings:")

_sleep = time.sleep


def _sleep_anyway(seconds):
    """Windows fails time.sleep with WinError 1450 while the PC is out of memory - that ended a run in its second
    start (2026-11-30, another program had the PC at its commit limit). The console does not care: wait anyway."""
    try:
        _sleep(seconds)
    except OSError:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            pass


time.sleep = _sleep_anyway  # (for the modules imported above as well: they all call time.sleep)


def ftp(ip):
    f = ftplib.FTP()
    f.connect(ip, 2121, timeout=60)
    f.login()
    return f


def set_file(ip, lines):
    """the file with these lines; None: no file"""
    f = ftp(ip)
    try:
        if lines:
            f.storbinary("STOR " + FILE, io.BytesIO(("\n".join(lines) + "\n").encode()))
        else:
            try:
                f.delete(FILE)
            except ftplib.all_errors:
                pass
    finally:
        f.quit()


def fetch(ip, remote, local):
    f = ftp(ip)
    try:
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as out:
            f.retrbinary("RETR " + remote, out.write)
    finally:
        f.quit()
    return os.path.getsize(local)


def live_opt(r, name, seconds=20, rounds=2):
    """a live A/B of one optimization switch in the scene the game is in; the switch as it was afterwards"""
    was = re.search(r"^\s+%s\s+(on|off)\b" % re.escape(name), r.cmd("opt"), re.M)
    if not was:
        print("  no switch '%s' in this executable" % name, flush=True)
        return
    print("  -- live A/B of %s (it was %s)" % (name, was.group(1)), flush=True)
    try:
        ps4hook.ab(r.h, name, seconds, rounds, 60.0)
    finally:
        r.cmd("opt %s %s" % (name, was.group(1)))  # (ab leaves it on)
    lines = [l.strip() for l in r.cmd("trace 400").splitlines() if " snr:" in l or " opt: " + name in l]
    for l in lines[-(4 * rounds * (seconds // 5) + 2 * rounds + 2):]:
        print("    " + l[:330], flush=True)


def main():
    args = sys.argv[1:]
    exe = "main"
    if "--exe" in args:
        i = args.index("--exe")
        exe = args[i + 1]
        del args[i:i + 2]
    opt = None
    if "--opt" in args:
        i = args.index("--opt")
        opt = args[i + 1]
        del args[i:i + 2]
    skip = 0
    if "--skip" in args:
        i = args.index("--skip")
        skip = int(args[i + 1])
        del args[i:i + 2]
    sample = "--sample" in args
    args = [a for a in args if a != "--sample"]
    if len(args) < 4 or any(" = " not in a for a in args[3:]):
        sys.exit(__doc__)
    ip, rounds, scene, settings = args[0], int(args[1]), args[2], args[3:]
    wanted = "; ".join(settings)
    # the console's own error history: a crashed application leaves a crash report there (tools/errhist.py)
    try:
        before = [e["name"] for e in errhist.entries(ip)]
    except ftplib.all_errors as e:
        before = None
        print("error history not read (%s)" % e, flush=True)
    results = {}  # part -> variant -> [means]
    busy = {}     # part -> variant -> the threads' line of the last start
    t0 = time.time()
    try:
        for rnd in range(rounds):
            for variant in (("own", "test") if rnd % 2 == 0 else ("test", "own")):
                if skip > 0:
                    skip -= 1
                    continue
                set_file(ip, settings if variant == "test" else None)
                print("== round %d, %s (%.0f min in)" % (rnd + 1, "with " + wanted if variant == "test" else "the game's own settings",
                                                         (time.time() - t0) / 60), flush=True)
                r = None
                try:
                    r = Run(ip, scene, ab_twin.exe_arg(exe))
                    info = r.cmd("info")
                    got = re.search(r"^test settings (.*)$", info, re.M)
                    ver = " | ".join(l for l in info.splitlines() if l.split(" ")[0] in ("version", "build"))
                    print("  %s | test settings: %s" % (ver, got.group(1).strip() if got else "none"), flush=True)
                    if (variant == "test") != bool(got):
                        print("  NOT AS WANTED (an executable older than v02.94 ignores the file) - this start does not count", flush=True)
                        continue

                    def out(part, res, variant=variant):
                        if res is None:
                            return
                        mean, sd, lo, hi, draws, threads, kept, taken = res
                        print("  %-15s %6.2f fps (sd %.2f, %.1f-%.1f) at %.0f draws, %d of %d reports | %s" % (
                            part, mean, sd, lo, hi, draws, kept, taken, threads[:150]), flush=True)
                        results.setdefault(part, {}).setdefault(variant, []).append(mean)
                        busy.setdefault(part, {})[variant] = threads

                    ab_twin.SCENES[scene](r, out)
                    tr = r.cmd("trace 160")
                    for key in LINES:
                        lines = [l.strip() for l in tr.splitlines() if " " + key in l]
                        if lines:
                            print("  " + lines[-1][:700], flush=True)
                    if opt and variant == "own" and rnd == 0:
                        live_opt(r, opt)
                    if sample:
                        r.cmd("profiler on")
                        time.sleep(32)
                        r.cmd("profiler off")
                        local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "out",
                                             "samples-%s-%s-%d.log" % (scene, variant, rnd + 1))
                        r.h.close()  # (the hook serves one client; the fetch is FTP, but nothing else may wait on it)
                        print("  samples.log: %d bytes -> %s" % (fetch(ip, "/data/rpcs3/samples.log", local), os.path.normpath(local)), flush=True)
                except Lost as e:
                    print("  LOST: %s" % e, flush=True)
                finally:
                    if r:
                        try:
                            r.close()
                        except Exception:
                            pass
    finally:
        set_file(ip, None)
        print("%s is removed" % FILE, flush=True)
        # the last game is still up, maybe with the test settings: quit it - they are taken back as it stops - and
        # hand the console back at the installed executable's game list ("quit" alone leaves a blank screen)
        try:
            h = ps4hook.Hook(ip, timeout=20)
            h.cmd("quit")
            h.close()
            time.sleep(8)
            print("the game is quit; back at the game list: %s" % to_menu(ip), flush=True)
        except Lost as e:
            print("NOT at the game list: %s" % e, flush=True)
        except Exception as e:
            print("quit not sent (%s)" % type(e).__name__, flush=True)
        if before is not None:
            try:
                new = [e for e in errhist.entries(ip) if e["name"] not in before]
                for e in new:
                    print("error history: %s UTC %s %s %s%s" % (e["time"], e["code"], e["title"], "CRASH REPORT " if e["crash"] else "", e["text"]), flush=True)
                if not new:
                    print("error history: nothing new - no application crashed during the run", flush=True)
            except ftplib.all_errors as e:
                print("error history not read (%s)" % e, flush=True)
    print("\n== summary (%.0f min)" % ((time.time() - t0) / 60), flush=True)
    for part, by in results.items():
        for v in ("own", "test"):
            if v in by:
                print("%-15s %-5s %6.2f fps  (starts: %s) | %s" % (part, v, sum(by[v]) / len(by[v]), ", ".join("%.2f" % x for x in by[v]),
                                                              busy[part][v][:120]), flush=True)
        if "own" in by and "test" in by:
            a = sum(by["own"]) / len(by["own"]); b = sum(by["test"]) / len(by["test"])
            print("%-15s with %s: %+.1f%%" % (part, wanted, (b / a - 1) * 100), flush=True)


if __name__ == "__main__":
    main()
