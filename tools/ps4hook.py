#!/usr/bin/env python3
"""ps4hook.py - talk to RPCS3 for PS4's hook (TCP 9520; on with /data/rpcs3/hook.txt or
Miscellaneous > "PS4 Hook" in config.yml). Modelled on Dolphin for PS4's tools/ps4hook.py.

  ps4hook.py [--ip IP] <command ...>        one command, e.g. "status", "threads", "press cross"
  ps4hook.py [--ip IP]                      interactive ("help" lists the console's commands)
  ps4hook.py [--ip IP] top [thread] [--elf F] [--lines N]
                                            where each sampled thread's time goes, by function: RPCS3's
                                            own code (named from the build's ELF), the recompiled PPU/SPU
                                            functions, system libraries (mostly waiting)
  ps4hook.py [--ip IP] gaps [seconds]       watch the game, then say which thread limits it and where
                                            that thread's time goes
  ps4hook.py [--ip IP] bench [seconds]      averages of the perf lines over that time (fps, speed,
                                            per-thread busy %, the RSX thread's per-frame work)
  ps4hook.py [--ip IP] ab <opt|all> [seconds] [rounds]
                                            A/B of a PS4 optimization: switched on and off in turn
                                            (each phase `seconds`, its first report dropped), averages
  ps4hook.py [--ip IP] record <file.csv> [seconds]   the perf numbers, one row per 5 s report
  ps4hook.py [--ip IP] script <file>        commands from a file ("#" comments)

RPCS3 code is named with the build's ELF: ~/rpcs3-build/oelf/v<version>.elf (package-rpcs3.sh keeps
one per version), or --elf. Needs llvm-nm-21 (in WSL; called through wsl.exe from Windows).
Speed = frame rate / --target (60 by default: Tekken 6 and most PS3 games pace their logic to 60).
"""
import bisect, collections, os, pickle, re, socket, subprocess, sys, time

DEFAULT_IP = os.environ.get("PS4_IP", "192.168.0.90")
PORT = 9520


class Hook:
    def __init__(self, ip, timeout=30):
        self.ip, self.timeout = ip, timeout
        self._connect()

    def _connect(self):
        self.sock = socket.create_connection((self.ip, PORT), timeout=10)
        self.sock.settimeout(self.timeout)
        self.buf = b""
        self.banner = self._reply()

    def _line(self):
        while b"\n" not in self.buf:
            data = self.sock.recv(65536)
            if not data:
                raise ConnectionError("the console closed the connection")
            self.buf += data
        line, self.buf = self.buf.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def _reply(self, on_line=None):
        lines = []
        while True:
            line = self._line()
            if line == ".":
                return "\n".join(lines)
            if on_line:
                on_line(line)
            else:
                lines.append(line)

    def cmd(self, text, on_line=None):
        # v02.33's hook dropped an idle client when a signal interrupted its poll (fixed in v02.34): the
        # command never ran then, so connect again and send it once more
        for attempt in (0, 1):
            try:
                self.sock.sendall((text + "\n").encode())
                return self._reply(on_line)
            except (ConnectionError, OSError):
                if attempt:
                    raise
                try:
                    self.sock.close()
                except OSError:
                    pass
                self._connect()

    def close(self):
        try:
            self.sock.sendall(b"bye\n")
        except OSError:
            pass
        self.sock.close()


# --- symbols -------------------------------------------------------------------------------------

def wsl_path(path):
    m = re.match(r"^\\\\wsl(?:\.localhost|\$)\\[^\\]+(\\.*)$", path)
    return m.group(1).replace("\\", "/") if m else path


def find_elf(version, build=""):
    """the symbols of the running build: v<version>-<build>.elf where a package has two executables (its twin,
    docs/pgo.md; <build> as the hook's info says it: plain, profile-guided), else v<version>.elf"""
    v = version.strip().lstrip("v")
    base = r"\\wsl.localhost\Ubuntu\home\shiro\rpcs3-build\oelf" if os.name == "nt" else \
        os.path.expanduser("~/rpcs3-build/oelf")
    for name in ("v%s-%s.elf" % (v, build.strip()), "v%s.elf" % v):
        if os.path.exists(os.path.join(base, name)):
            return os.path.join(base, name)
    return None


class Symbols:
    def __init__(self, elf):
        cache = os.path.join(os.path.expanduser("~"), ".cache", "ps4hook-rpcs3")
        os.makedirs(cache, exist_ok=True)
        key = os.path.join(cache, re.sub(r"[^A-Za-z0-9.]", "_", elf) + "-%d.pkl" % os.path.getmtime(elf))
        if os.path.exists(key):
            self.syms = pickle.load(open(key, "rb"))
        else:
            if os.name == "nt":
                args = ["wsl.exe", "-d", "Ubuntu", "--", "llvm-nm-21", "-n", "--demangle", wsl_path(elf)]
            else:
                args = ["llvm-nm-21", "-n", "--demangle", elf]
            out = subprocess.run(args, capture_output=True, text=True, errors="replace").stdout
            syms = []
            for line in out.splitlines():
                p = line.split(" ", 2)
                if len(p) == 3 and p[1] in "tTwW" and p[0].strip():
                    syms.append((int(p[0], 16), p[2]))
            syms.sort()
            self.syms = syms
            pickle.dump(syms, open(key, "wb"))
        self.addrs = [a for a, _ in self.syms]

    def name(self, address):
        i = bisect.bisect_right(self.addrs, address) - 1
        if i < 0:
            return "0x%x" % address
        n = self.syms[i][1]
        return re.sub(r"\(.*$", "", n) if len(n) > 100 else n


GROUPS = [
    ("radv / vulkan driver", r"^radv_|^vk_common|^ac_|^si_|^ws_|^amdgpu|^nir_|^aco|^util_"),
    ("RSX FIFO / methods", r"^rsx::FIFO|run_FIFO|^rsx::nv[0-9]|^rsx::method|rsx_state::decode|^rsx::thread::(?:run|on_|do_local|sync|begin|end)"),
    ("RSX vertex / draw", r"vertex|draw_command|^VKGSRender::(?:end|emit_geometry|upload)|index_array|restart_untouched|interleaved"),
    ("RSX shaders / programs", r"program|Program|pipeline|Pipeline|shader|Shader"),
    ("RSX textures / surfaces", r"texture|Texture|surface|Surface|render_target|image|sampler|dma"),
    ("Vulkan backend", r"^vk::|^VKGSRender"),
    ("PPU emulation", r"^ppu_|PPUThread|ppu_thread|^lv2_|^sys_"),
    ("SPU emulation", r"^spu_|SPUThread|spu_thread|SPURS|spurs|^mfc"),
    ("memory / copies", r"^memcpy|^memset|^memmove|^bcmp|^memcmp|^vm::|^utils::memory"),
    ("audio", r"cellAudio|audio_|Audio|cell_audio"),
    ("threads / sync", r"atomic_wait|thread_ctrl|cond_|mutex|^lf_queue|shared_mutex"),
]


def group(name):
    for g, pat in GROUPS:
        if re.search(pat, name):
            return g
    return "other RPCS3 code"


def parse_samples(text):
    """samples reply -> {thread: (total, [(count, kind, value)])}"""
    threads, cur = collections.OrderedDict(), None
    for line in text.splitlines():
        m = re.match(r"thread (\d+) (.+) samples (\d+)$", line)
        if m:
            cur = m.group(2)
            if cur in threads:
                cur = "%s #%s" % (cur, m.group(1))
            threads[cur] = (int(m.group(3)), [])
            continue
        p = line.split(" ", 2)
        if cur is None or len(p) < 3 or not p[0].isdigit():
            continue
        threads[cur][1].append((int(p[0]), p[1], p[2]))
    return threads


_SYSCALLS = None
# what a thread in the kernel is doing there, by the system call its sample names (tools/libkernel_stubs.py)
SYSCALL_GROUPS = {
    "sched_yield": "yielding in a loop (spinning, not waiting)",
    "kevent": "waiting (blocked in the kernel)", "_umtx_op": "waiting (blocked in the kernel)",
    "nanosleep": "waiting (blocked in the kernel)", "osem_wait": "waiting (blocked in the kernel)",
    "evf_wait": "waiting (blocked in the kernel)", "select": "waiting (blocked in the kernel)",
    "poll": "waiting (blocked in the kernel)", "sigwait": "waiting (blocked in the kernel)",
    "ioctl": "device calls (ioctl: the GPU driver)",
    "mprotect": "page protection / mapping", "mtypeprotect": "page protection / mapping",
    "mmap": "page protection / mapping", "munmap": "page protection / mapping", "batch_map": "page protection / mapping",
    "read": "file access", "write": "file access", "pread": "file access", "pwrite": "file access",
    "open": "file access", "close": "file access", "lseek": "file access", "fstat": "file access", "stat": "file access",
}


def syscall_name(value):
    """a system library sample ("0x800001740") -> (name, group). libkernel_sys is loaded at 0x800000000; without
    the table of its stubs (tools/libkernel_stubs.py makes it from a decrypted copy) the address stays as it is."""
    global _SYSCALLS
    if _SYSCALLS is None:
        _SYSCALLS = {}
        table = os.path.join(os.path.expanduser("~"), ".cache", "ps4hook-rpcs3", "libkernel-stubs.txt")
        if os.path.exists(table):
            for line in open(table):
                p = line.split()
                if len(p) == 3:
                    _SYSCALLS[int(p[0], 16)] = p[2]
    try:
        a = int(value.split()[0], 16)
    except ValueError:
        a = -1
    name = _SYSCALLS.get(a - 0x800000000) if 0x800000000 <= a < 0x800100000 else None
    if name:
        return "[system call] " + name, SYSCALL_GROUPS.get(name, "system calls (other)")
    return "[system library] " + value, "system libraries (waiting, or code of theirs)"


def info_dict(hook):
    return dict(l.split(" ", 1) for l in hook.cmd("info").splitlines() if " " in l)


def top(hook, which, elf=None, lines=25, quiet=False, wait=True):
    info = info_dict(hook)
    if info.get("profiler") != "on":
        if not quiet:
            print("profiler was off: turning it on, sampling 5 s ...")
        hook.cmd("profiler on")
        time.sleep(5.5)
    elf = elf or find_elf(info.get("version", ""), info.get("build", ""))
    syms = Symbols(elf) if elf else None
    if not syms and not quiet:
        print("(no ELF for version %s: --elf <file>)" % info.get("version"))
    threads = parse_samples(hook.cmd("samples %s" % (which or "all")))
    report = collections.OrderedDict()
    for tname, (total, entries) in threads.items():
        if not total:
            continue
        funcs, groups = collections.Counter(), collections.Counter()
        for count, kind, value in entries:
            if kind == "e":
                a = int(value, 16)
                n = syms.name(a) if syms else "elf 0x%x" % a
                funcs[n] += count
                groups[group(n)] += count
            elif kind == "j":
                funcs["[recompiled] " + value] += count
                groups["recompiled game code (PPU)" if value.startswith("ppu") else
                       "recompiled game code (SPU)" if value.startswith("spu") else "recompiled helpers"] += count
            else:
                name, grp = syscall_name(value)
                funcs[name] += count
                groups[grp] += count
        report[tname] = (total, funcs, groups)
        if quiet:
            continue
        print("\n== %s: %d samples" % (tname, total))
        for g, c in groups.most_common():
            print("  %5.1f%%  %s" % (100.0 * c / total, g))
        print("  -- functions")
        for f, c in funcs.most_common(lines):
            print("  %5.1f%%  %s" % (100.0 * c / total, f[:120]))
    return report


# --- the perf lines ------------------------------------------------------------------------------

def parse_perf(line):
    """'perf: 40.6 frames/s, ... | rsx::thread 97%, PPU[0x1000000] main_thread 70%, ...'"""
    m = re.search(r"perf: ([\d.]+) frames/s", line)
    if not m:
        return None
    out = {"fps": float(m.group(1)), "busy": {}}
    if "|" in line:
        for part in line.split("|", 1)[1].split(","):
            m2 = re.match(r"\s*(.+?) (\d+)%\s*$", part)
            if m2:
                out["busy"][m2.group(1)] = int(m2.group(2))
    return out


RSX_FIELDS = {"setup": r"setup ([\d.]+) ms", "vertex": r"vertex upload ([\d.]+)", "texture": r"texture upload ([\d.]+)",
              "draw": r"draw ([\d.]+), flip", "flip": r"flip ([\d.]+);", "draws": r"draws/frame median (\d+)"}


def parse_rsx(line):
    out = {}
    for k, pat in RSX_FIELDS.items():
        m = re.search(pat, line)
        if m:
            out[k] = float(m.group(1))
    return out


def watch_perf(hook, seconds, on_row=None, extra=None):
    """Collects perf rows (each with the rsx line that follows it) for `seconds`."""
    rows = []

    def got(line):
        p = parse_perf(line)
        if p:
            p["t"] = time.time()
            rows.append(p)
            if on_row:
                on_row(p)
            return
        if "] rsx: " in line and rows:
            rows[-1]["rsx"] = parse_rsx(line)
        elif extra is not None:
            for key in ("audio:", "submits:", "gpu waits:"):
                if "] " + key in line:
                    extra.append(line)
    hook.cmd("watch %d" % seconds, got)
    return rows


def thread_key(name):
    """busy-list names -> short keys"""
    if name.startswith("rsx::thread"):
        return "rsx"
    if name.startswith("PPU[0x1000000]"):
        return "ppu main"
    if name.startswith("RSX Offloader"):
        return "offloader"
    return name


def summarize(rows, target):
    if not rows:
        return None
    fps = sum(r["fps"] for r in rows) / len(rows)
    busy = collections.defaultdict(list)
    for r in rows:
        for n, v in r["busy"].items():
            busy[n].append(v)
    spu = [sum(v for n, v in r["busy"].items() if n.startswith("SPU[")) for r in rows]
    rsx = collections.defaultdict(list)
    for r in rows:
        for k, v in r.get("rsx", {}).items():
            rsx[k].append(v)
    return {"fps": fps, "speed": 100.0 * fps / target, "busy": {n: sum(v) / len(rows) for n, v in busy.items()},
            "spu_total": sum(spu) / len(spu), "rsx": {k: sum(v) / len(v) for k, v in rsx.items()}, "n": len(rows)}


def print_summary(s, title=""):
    if not s:
        print("no perf lines (is a game running?)")
        return
    print("%s%.1f fps, speed %.0f%% (%d reports)" % (title, s["fps"], s["speed"], s["n"]))
    for n, v in sorted(s["busy"].items(), key=lambda x: -x[1])[:12]:
        print("    %-40s %5.1f%%" % (n, v))
    print("    %-40s %5.1f%%" % ("all SPU threads together", s["spu_total"]))
    if s["rsx"]:
        r = s["rsx"]
        print("    RSX per frame: setup %.2f ms, vertex %.2f, texture %.2f, draw %.2f, flip %.2f (draws/frame %.0f)" % (
            r.get("setup", 0), r.get("vertex", 0), r.get("texture", 0), r.get("draw", 0), r.get("flip", 0), r.get("draws", 0)))


def bench(hook, seconds, target):
    print("measuring %d s ..." % seconds)
    rows = watch_perf(hook, seconds, lambda r: print("  %.1f fps | %s" % (r["fps"], ", ".join(
        "%s %d%%" % (thread_key(n), v) for n, v in list(r["busy"].items())[:6]))))
    s = summarize(rows, target)
    print_summary(s, "== ")
    return s


def gaps(hook, seconds, elf, target):
    hook.cmd("profiler on")
    s = bench(hook, seconds, target)
    if not s:
        return
    rep = top(hook, "all", elf, quiet=True)
    print("\n=== what limits the game")
    limit = [(n, v) for n, v in s["busy"].items() if v >= 90]
    if limit:
        for n, v in limit:
            print("  - %s is %.0f%% busy: it sets the frame rate (speed %.0f%%)." % (n, v, s["speed"]))
    elif s["speed"] < 97:
        print("  - No thread is saturated but speed is %.0f%%: time is lost waiting (sync, GPU, flips)." % s["speed"])
    else:
        print("  - Full speed.")
    for n, v in sorted(s["busy"].items(), key=lambda x: -x[1])[:4]:
        for tname, (total, funcs, groups) in rep.items():
            if tname.startswith(n) or n.startswith(tname[:20]):
                print("\n  %s (%.0f%% busy, %d samples):" % (tname, v, total))
                for g, c in groups.most_common(6):
                    print("    %5.1f%%  %s" % (100.0 * c / total, g))
                for f, c in funcs.most_common(10):
                    print("      %5.1f%%  %s" % (100.0 * c / total, f[:110]))
                break


def ab(hook, opt, seconds, rounds, target):
    """A/B of one optimization (or all): phases on/off in turn; each phase's first report dropped"""
    states = {}
    cmd_on = "opt all on" if opt == "all" else "opt %s on" % opt
    cmd_off = "opt all off" if opt == "all" else "opt %s off" % opt
    print(hook.cmd("opt").splitlines()[0])
    for r in range(rounds):
        for state in ("on", "off") if r % 2 == 0 else ("off", "on"):
            print(hook.cmd(cmd_on if state == "on" else cmd_off).strip())
            rows = watch_perf(hook, seconds)
            rows = rows[1:] if len(rows) > 1 else rows
            states.setdefault(state, []).extend(rows)
            s = summarize(rows, target)
            if s:
                print("  round %d %-3s %.1f fps, rsx %.0f%%, ppu main %.0f%%, SPU total %.0f%%" % (
                    r + 1, state, s["fps"], next((v for n, v in s["busy"].items() if n.startswith("rsx::thread")), 0),
                    next((v for n, v in s["busy"].items() if n.startswith("PPU[0x1000000]")), 0), s["spu_total"]))
    hook.cmd(cmd_on)
    print("\n=== %s (%d s phases, %d rounds)" % (opt, seconds, rounds))
    res = {}
    for state in ("off", "on"):
        res[state] = summarize(states.get(state, []), target)
        print_summary(res[state], "%-3s: " % state)
    if res.get("on") and res.get("off"):
        print("\n  on vs off: %+.1f%% fps" % (100.0 * (res["on"]["fps"] / res["off"]["fps"] - 1)))
    return res


def record(hook, path, seconds, target):
    with open(path, "w") as f:
        f.write("t,fps,speed,rsx,ppu_main,offloader,spu_total,setup,vertex,texture,draw,flip\n")

        def row(r):
            b = r["busy"]
            g = lambda p: next((v for n, v in b.items() if n.startswith(p)), "")
            spu = sum(v for n, v in b.items() if n.startswith("SPU["))
            rs = r.get("rsx", {})
            f.write(",".join(str(x) for x in (round(r["t"], 1), r["fps"], round(100 * r["fps"] / target, 1), g("rsx::thread"),
                                                g("PPU[0x1000000]"), g("RSX Offloader"), spu, rs.get("setup", ""),
                                                rs.get("vertex", ""), rs.get("texture", ""), rs.get("draw", ""),
                                                rs.get("flip", ""))) + "\n")
            f.flush()
            print("  %.1f fps" % r["fps"])
        watch_perf(hook, seconds, row)
    print("wrote " + path)


def main():
    args = sys.argv[1:]
    ip, elf, target, lines = DEFAULT_IP, None, 60.0, 25

    def take(flag):
        if flag in args:
            i = args.index(flag)
            value = args[i + 1]
            del args[i:i + 2]
            return value
        return None
    ip = take("--ip") or ip
    elf = take("--elf")
    target = float(take("--target") or target)
    lines = int(take("--lines") or lines)
    try:
        hook = Hook(ip, timeout=900)
    except OSError as e:
        sys.exit("can't reach the hook at %s:%d (%s): RPCS3 v02.33+ with /data/rpcs3/hook.txt (or Miscellaneous > "
                 "PS4 Hook in config.yml) running" % (ip, PORT, e))
    try:
        if not args:
            print(hook.banner)
            while True:
                try:
                    line = input("ps4> ").strip()
                except EOFError:
                    break
                if line in ("quit-hook", "exit", "bye"):
                    break
                if line:
                    print(hook.cmd(line, print) if line.startswith("watch") else hook.cmd(line))
        elif args[0] == "top":
            top(hook, args[1] if len(args) > 1 else "all", elf, lines)
        elif args[0] == "gaps":
            gaps(hook, int(args[1]) if len(args) > 1 else 30, elf, target)
        elif args[0] == "bench":
            bench(hook, int(args[1]) if len(args) > 1 else 30, target)
        elif args[0] == "ab":
            ab(hook, args[1], int(args[2]) if len(args) > 2 else 30, int(args[3]) if len(args) > 3 else 2, target)
        elif args[0] == "record":
            record(hook, args[1], int(args[2]) if len(args) > 2 else 60, target)
        elif args[0] == "script":
            for line in open(args[1]):
                line = line.strip()
                if line and not line.startswith("#"):
                    print("ps4> " + line)
                    print(hook.cmd(line, print) if line.startswith("watch") else hook.cmd(line))
        else:
            cmd = " ".join(args)
            out = hook.cmd(cmd, print if args[0] == "watch" else None)
            if out:
                print(out)
    finally:
        hook.close()


if __name__ == "__main__":
    main()
