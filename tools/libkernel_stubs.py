"""libkernel_stubs.py <decrypted libkernel_sys.sprx> [offset hex ...]

Names the system calls behind the sampler's "system library" addresses. A thread that is in the kernel is sampled
at its system call stub in libkernel (mov rax, <number>; mov r10, rcx; syscall), and the sampler keeps system
library addresses to 16 bytes. This lists every stub of the library and writes the table ps4hook.py reads
(~/.cache/ps4hook-rpcs3/libkernel-stubs.txt: "<sample offset hex> <number> <name>"), so that "top" says
sched_yield, kevent, _umtx_op, ioctl instead of 0x800001740.

The app runs with libkernel_sys.sprx (loaded at 0x800000000), not libkernel.sprx - their stubs are at different
offsets. A decrypted copy comes from the console itself (GoldHEN's FTP server: the command DECRYPT switches SELF
decryption on - and off again, it is a toggle kept across sessions: curl -Q DECRYPT ftp://<ip>:2121/system/common/
lib/libkernel_sys.sprx -o <file>, and once more without a file to switch it back). It is Sony's file: keep it out
of the repository; only this table of offsets is kept, and only on this PC.
"""
import os, struct, sys

# FreeBSD 9 numbers, and Sony's own from 532 on
NAMES = {
    1: "exit", 3: "read", 4: "write", 5: "open", 6: "close", 20: "getpid", 37: "kill", 54: "ioctl", 73: "munmap",
    74: "mprotect", 83: "setitimer", 93: "select", 95: "fsync", 116: "gettimeofday", 188: "stat", 189: "fstat",
    202: "sysctl", 203: "mlock", 209: "poll", 232: "clock_gettime", 240: "nanosleep", 253: "issetugid",
    331: "sched_yield", 340: "sigprocmask", 341: "sigsuspend", 362: "kqueue", 363: "kevent", 379: "mtypeprotect",
    416: "sigaction", 429: "sigwait", 431: "thr_exit", 432: "thr_self", 433: "thr_kill", 442: "thr_suspend",
    443: "thr_wake", 454: "_umtx_op", 455: "thr_new", 464: "thr_set_name", 466: "rtprio_thread", 475: "pread",
    476: "pwrite", 477: "mmap", 478: "lseek", 480: "ftruncate", 481: "thr_kill2", 487: "cpuset_getaffinity",
    488: "cpuset_setaffinity", 533: "jitshm_create", 534: "jitshm_alias", 538: "evf_create", 542: "evf_wait",
    543: "evf_trywait", 544: "evf_set", 545: "evf_clear", 547: "query_memory_protection", 548: "batch_map",
    549: "osem_create", 553: "osem_wait", 554: "osem_trywait", 555: "osem_post", 572: "virtual_query",
    588: "mname", 591: "dynlib_dlsym", 612: "get_cpu_usage_all", 628: "mmap_dmem",
}


def stubs(path):
    data = open(path, "rb").read()
    if data[:4] != b"\x7fELF":
        sys.exit("%s is not a decrypted ELF (a SELF starts with 4f 15 3d 1d: switch DECRYPT on)" % path)
    phoff, = struct.unpack_from("<Q", data, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    out = []
    for i in range(phnum):
        p_type, p_flags, p_offset, p_vaddr, _pa, p_filesz, _ms, _al = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
        if p_type != 1 or not (p_flags & 1):
            continue
        code = data[p_offset:p_offset + p_filesz]
        j = 0
        while True:
            j = code.find(b"\x49\x89\xca\x0f\x05", j)
            if j < 0:
                break
            if j >= 7 and code[j - 7:j - 4] == b"\x48\xc7\xc0":
                out.append((p_vaddr + j - 7, struct.unpack_from("<I", code, j - 4)[0]))
            j += 5
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    found = stubs(sys.argv[1])
    cache = os.path.join(os.path.expanduser("~"), ".cache", "ps4hook-rpcs3")
    os.makedirs(cache, exist_ok=True)
    table = os.path.join(cache, "libkernel-stubs.txt")
    with open(table, "w") as f:
        for a, n in found:
            # a thread in the call rests right after SYSCALL (stub + 0xc); the sampler keeps address & ~0xf
            f.write("%x %d %s\n" % ((a + 0xc) & ~0xf, n, NAMES.get(n, "syscall_%d" % n)))
    print("%d stubs -> %s" % (len(found), table))
    by = {(a + 0xc) & ~0xf: n for a, n in found}
    for arg in sys.argv[2:]:
        s = int(arg, 16) & 0xffffff
        print("  0x%05x: %s" % (s, "%s (%d)" % (NAMES.get(by[s], "?"), by[s]) if s in by else "no stub: other library code"))


if __name__ == "__main__":
    main()
