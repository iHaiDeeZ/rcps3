"""samples_log.py <samples.log> [--elf <file>] [--threads <text>[,<text>...]] [--window <n>] [--top <n>]

Reads the sampler's own log (/data/rpcs3/samples.log on the console: written while the hook's "profiler on" runs,
one window every 10 s; a new process starts it afresh) and names what is in it with the build's symbols:

  per thread and window   the busiest places: the emulator's own functions ("elf"), system calls ("sys": named with
                          the table of tools/libkernel_stubs.py), recompiled code ("jit")
  "waits"                 for the samples inside a system call or a copy routine (memcpy, memmove, memset): the
                          emulator code addresses found on the stack, nearest first - who called. For a copy
                          routine the routine comes first, then its caller. Further out the chain may hold stale
                          values: trust the first one or two.
  "incl"                  for the RSX thread: the share of samples with a function on the call chain (frame pointers)

--threads rsx,main_thread   only threads whose name contains one of these (default: rsx::thread, main_thread)
--window 1                  only that window (0 = the first; default: all)
The symbols default to ~/rpcs3-build/oelf/v<version>.elf of the newest version there; --elf names another.
"""
import collections, glob, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ps4hook


def newest_elf():
    base = r"\\wsl.localhost\Ubuntu\home\shiro\rpcs3-build\oelf" if os.name == "nt" else os.path.expanduser("~/rpcs3-build/oelf")
    files = [f for f in glob.glob(os.path.join(base, "v*.elf")) if re.search(r"v\d\d\.\d\d\.elf$", f)]
    return max(files, key=os.path.getmtime) if files else None


class Code:
    """the executable segment of the ELF: is an address a return address (does a CALL end right before it)?
    The sampler takes every stack word inside the emulator's 128 MiB as code; data pointers and stale values
    are among them."""

    def __init__(self, elf):
        import struct
        data = open(elf, "rb").read()
        phoff, = struct.unpack_from("<Q", data, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
        self.vaddr = self.size = 0
        self.bytes = b""
        for i in range(phnum):
            p_type, p_flags, p_offset, p_vaddr, _pa, p_filesz, _ms, _al = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
            if p_type == 1 and (p_flags & 1):
                self.vaddr, self.size, self.bytes = p_vaddr, p_filesz, data[p_offset:p_offset + p_filesz]
                break

    def after_call(self, a):
        o = a - self.vaddr
        if o < 8 or o >= self.size:
            return False
        c = self.bytes
        if c[o - 5] == 0xe8:                                    # call rel32
            return True
        for n in (2, 3, 6, 7):                                  # call r/m (ff /2), with or without a REX prefix
            if c[o - n] == 0xff and (c[o - n + 1] & 0x38) == 0x10:
                return True
            if c[o - n - 1] in (0x41, 0x48, 0x49) and c[o - n] == 0xff and (c[o - n + 1] & 0x38) == 0x10:
                return True
        return False


def main():
    args = sys.argv[1:]
    opt = {"--elf": None, "--threads": "rsx::thread,main_thread", "--window": None, "--top": "14"}
    for k in list(opt):
        if k in args:
            i = args.index(k)
            opt[k] = args[i + 1]
            del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    elf = opt["--elf"] or newest_elf()
    syms = ps4hook.Symbols(elf) if elf else None
    code = Code(elf) if elf else None
    waits = collections.OrderedDict()  # (thread, window) -> [(percent, [addresses])]
    want = [t for t in opt["--threads"].split(",") if t]
    top = int(opt["--top"])
    print("symbols: %s" % elf)

    def fn(a):
        if not a:
            return "-"
        return (syms.name(a) if syms else "0x%x" % a)[:88]

    window = -1
    seen_first = None
    show = False
    kind = None
    shown = 0
    for line in open(args[0], encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        m = re.match(r"== (\d+) s, (.+?): (\d+) samples, (\d+) in eboot code", line)
        if m:
            if seen_first is None or m.group(2) == seen_first:
                seen_first = seen_first or m.group(2)
                window += 1
            show = any(w in m.group(2) for w in want) and (opt["--window"] is None or int(opt["--window"]) == window)
            kind = "top"
            shown = 0
            if show:
                print("\n== window %d (%s s), %s: %s samples, %s in the emulator's own code" % (
                    window, m.group(1), m.group(2), m.group(3), m.group(4)))
            continue
        m = re.match(r"-- waits of (.+?): (\d+) samples", line)
        if m:
            show = any(w in m.group(1) for w in want) and (opt["--window"] is None or int(opt["--window"]) == window)
            kind = "wait"
            shown = 0
            wkey = (m.group(1), window, int(m.group(2)))
            if show:
                waits[wkey] = []
            continue
        if not show:
            continue
        m = re.match(r"\s+([\d.]+)% (elf|sys|jit|incl|wait) (.*)", line)
        if not m:
            continue
        pct, k, rest = m.group(1), m.group(2), m.group(3)
        if k == "incl":
            if kind != "incl":
                kind = "incl"
                shown = 0
                print("-- on the call chain (inclusive)")
            if shown < top + 10:
                print("  %5s%%  %s" % (pct, fn(int(rest.split()[0], 16))))
            shown += 1
            continue
        if shown >= top and k != "wait":
            continue
        shown += 1
        if k == "elf":
            print("  %5s%%  %s" % (pct, fn(int(rest, 16))))
        elif k == "sys":
            print("  %5s%%  %s" % (pct, ps4hook.syscall_name(rest.split()[0])[0]))
        elif k == "jit":
            print("  %5s%%  recompiled code %s" % (pct, rest))
        else:
            waits[wkey].append((float(pct), [int(x, 16) for x in rest.split()]))

    copies = ("memcpy", "memmove", "memset")
    for (thread, win, n), rows in waits.items():
        merged = collections.Counter()
        for pct, pcs in rows:
            chain = []
            for k, a in enumerate(pcs):
                if not a:
                    continue
                name = fn(a)
                if k == 0 and name in copies:       # the copy routine itself comes first
                    chain.append(name)
                elif code and code.after_call(a):   # a return address: a real caller
                    chain.append(name)
            merged[tuple(chain[:3]) or ("(no caller found on the stack)",)] += pct
        print()
        print("-- window %d, %s: who is behind its %d samples inside a system call or a copy routine" % (win, thread, n))
        for chain, pct in merged.most_common(top + 4):
            print("  %5.1f%%  %s" % (pct, "  <-  ".join(chain)))


if __name__ == "__main__":
    main()
