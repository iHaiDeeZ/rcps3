// Sampling profiler for PS4 test builds.
//
// PS4 has no perf/Razor access for homebrew, so the app samples itself: a helper thread sends
// SIGPROF to each registered thread every millisecond, and the handler records the interrupted
// instruction pointer. Every 10 seconds the samples are aggregated and appended to
// /data/rpcs3/samples.log: per thread, the busiest eboot addresses (ELF virtual addresses,
// symbolize with `llvm-symbolizer --obj=<oelf> 0x...`), system module addresses ("sys") and JIT
// code addresses ("jit", 16-byte buckets). Every 60 s the busiest JIT code (64 KiB chunks) is
// copied to /data/rpcs3/jitcode.bin and the emulated MEM1 to mem1.bin, so the generated x86
// and the guest code behind it can be disassembled offline (blocks: the jit-perf map written by
// Common/JitRegister).
//
// Started by ps4_sampler_start() (DolphinNoGUI, ps4.ini profile=on); threads register
// themselves with ps4_sampler_register_thread().

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>

extern "C" char __text_start[];  // defined by the OpenOrbis link.x at the start of .text
extern "C" int pthread_getthreadid_np(void);  // libkernel (FreeBSD libthr)
extern "C" void ps4_boot_trace(const char* stage);
// libkernel: another thread's priority (256 highest .. 767 lowest; applications run at 700)
extern "C" int32_t scePthreadGetprio(pthread_t thread, int32_t* priority);
extern "C" int32_t scePthreadSetprio(pthread_t thread, int priority);
extern "C" int32_t scePthreadGetschedparam(pthread_t thread, int* policy, struct sched_param* param);
extern "C" int32_t scePthreadSetschedparam(pthread_t thread, int policy, const struct sched_param* param);

namespace {

constexpr int kSigProf = 27;    // FreeBSD value
constexpr int kSaSiginfo = 0x40, kSaRestart = 0x0002;
constexpr int kMcontextOffset = 0x40;  // measured on hardware (see ps4_crashlog.cpp)
constexpr int kRipIndex = 20, kRspIndex = 23;
// Samples in system libraries (libkernel/libc at 0x800000000+) are attributed to the eboot
// function that called into them: the first eboot code address on the stack, tagged.
constexpr uint64_t kSystemLibs = 0x800000000ULL, kCallerTag = 1ULL << 62;
constexpr uintptr_t kTextWindow = 0x8000000;  // rpcs3: its code is 67 MiB
// Crema: the GPU thread, the 3 emulated cores, the recompiler; rpcs3: + SPU threads, and since v02.33
// every PPU thread and the RSX offloader (slots of threads that ended are reused)
constexpr int kMaxThreads = 24;
constexpr int kMaxSamples = 16384;  // per thread and window (10 s at 1 kHz fits)

// rpcs3: for samples inside a system library (a wait, a sleep), the first eboot code addresses on
// the stack too - who is waiting, and for what. RPCS3's busy threads spent most samples in
// libkernel's _umtx_op (God of War, v01.37), which alone says nothing.
constexpr int kWaitPcs = 4;
constexpr int kMaxWaitStacks = 4096;

// rpcs3 (v02.33): each thread's latest samples, as the handler took them, for the live hook
// (rpcs3/ps4/ps4_hook.cpp "samples", "top", "jit"): ~8 s at the sampler's real rate
constexpr uint32_t kRing = 4096;

// rpcs3: inclusive profile of one thread (the RSX thread): every sample's call chain through the
// frame pointers (the eboot keeps them: push rbp; mov rsp, rbp), so time is charged to the callers
// too ("  P% incl 0x..." lines: share of samples with that return address on the stack)
constexpr int kRbpIndex = 9;  // FreeBSD mcontext: onstack, rdi, rsi, rdx, rcx, r8, r9, rax, rbx, rbp
constexpr int kInclDepth = 16;
// rpcs3 (v02.94): the same chains kept whole - "  N fold <kind> <leaf> <caller> <its caller> ..." lines (N
// samples; the leaf as in the lines above, callers as return addresses relative to .text, nearest first).
// The "incl" lines say how much time is under a function, not through whom it got there: memcpy was 20% of
// the graphics thread in Sonic the Hedgehog (v02.93) with a tenth of it attributed, because the "wait" lines
// keep exact four-address chains of raw stack words and print the top 20
constexpr int kFoldDepth = 6;
constexpr int kMaxFoldLines = 6000;

struct ThreadSamples {
    std::atomic<pthread_t> thread{};
    const char* name = nullptr;
    // its stack: the scan stays inside it (0: unknown, current page only). A slot whose thread
    // ended can match a new thread with the same pthread_t: then rsp is outside and nothing is read.
    uintptr_t stack_start = 0, stack_end = 0;
    uint64_t samples[kMaxSamples];
    std::atomic<int> count{0};
    uint64_t wait_stacks[kMaxWaitStacks][kWaitPcs];
    std::atomic<int> wait_count{0};
    uint64_t ring[kRing];
    std::atomic<uint32_t> ring_pos{0};
    std::atomic<uint32_t> generation{0};  // a new thread in the slot
};

ThreadSamples g_threads[kMaxThreads];
std::atomic<int> g_thread_count{0};

// the inclusive-profile thread and its samples' call chains (return addresses relative to .text)
std::atomic<ThreadSamples*> g_incl_owner{nullptr};
uint64_t g_incl[kMaxSamples][kInclDepth];
// the owner changed (ps4_sampler_chain_thread): the window it is in still holds the previous thread's chains
std::atomic<bool> g_incl_skip{false};

// Return addresses through the frame-pointer chain, nearest first, while the frames stay inside the
// thread's stack and move up it (anything else ends the walk: no stray reads)
void walkFrames(ThreadSamples& t, const uint64_t* regs, uint64_t* out) {
    const uintptr_t text = reinterpret_cast<uintptr_t>(__text_start);
    uintptr_t fp = regs[kRbpIndex];
    const uintptr_t lo = regs[kRspIndex];
    int d = 0;
    // rpcs3 (v02.94): a system library's call stub pushes nothing - the word at the stack pointer is its
    // return address, and when the emulator itself made the call (sched_yield, ioctl) that is the nearest
    // caller; the frame pointer is still that caller's own and names the caller's caller next. Anywhere else
    // in a system library the word may be anything: offline, only addresses that follow a CALL count
    // (tools/samples_log.py)
    const uint64_t rip = regs[kRipIndex];
    if (rip >= kSystemLibs && rip < 2 * kSystemLibs && t.stack_end && lo >= t.stack_start && lo + 8 <= t.stack_end && !(lo & 7)) {
        const uint64_t top = *reinterpret_cast<const uint64_t*>(lo);
        if (top >= text && top < text + kTextWindow)
            out[d++] = top - text;
    }
    while (d < kInclDepth && t.stack_end && fp >= lo && fp >= t.stack_start && fp + 16 <= t.stack_end && !(fp & 7)) {
        const uint64_t ret = reinterpret_cast<const uint64_t*>(fp)[1];
        const uintptr_t next = reinterpret_cast<const uint64_t*>(fp)[0];
        if (ret >= text && ret < text + kTextWindow)
            out[d++] = ret - text;
        if (next <= fp)
            break;
        fp = next;
    }
    for (; d < kInclDepth; d++)
        out[d] = 0;
}

// rpcs3: the start of the copy routine (port/ps4_string.c) an address is in, else 0 - by distance
// from each routine's start (each is shorter than these windows)
uintptr_t copyRoutine(uint64_t rip) {
    const uintptr_t fns[3][2] = {{reinterpret_cast<uintptr_t>(&memcpy), 0x100},
                                 {reinterpret_cast<uintptr_t>(&memmove), 0x200},
                                 {reinterpret_cast<uintptr_t>(&memset), 0x100}};
    for (const auto& f : fns) {
        if (rip - f[0] < f[1])
            return f[0];
    }
    return 0;
}

void profHandler(int, siginfo_t*, void* context) {
    const pthread_t self = pthread_self();
    for (int i = 0; i < g_thread_count.load(std::memory_order_acquire); i++) {
        ThreadSamples& t = g_threads[i];
        if (t.thread.load(std::memory_order_relaxed) != self)
            continue;
        const auto* regs =
            reinterpret_cast<const uint64_t*>(static_cast<char*>(context) + kMcontextOffset);
        // rpcs3 (v02.33): the live hook's ring - every sample, whether or not the window has room
        {
            uint64_t raw = regs[kRipIndex];
            if (raw >= kSystemLibs && raw < 2 * kSystemLibs)
                raw |= kCallerTag;
            const uint32_t pos = t.ring_pos.load(std::memory_order_relaxed);
            t.ring[pos % kRing] = raw;
            t.ring_pos.store(pos + 1, std::memory_order_release);
        }
        const int n = t.count.load(std::memory_order_relaxed);
        if (n < kMaxSamples) {
            uint64_t sample = regs[kRipIndex];
            // rpcs3: inside a copy routine (port/ps4_string.c) the callers are recorded too, the
            // routine first: memcpy was 10% of the RSX thread with nobody to blame (Tekken 6, v02.24)
            const uintptr_t copy_fn = copyRoutine(sample);
            // Inside a system module: keep the exact address (tagged). The module list at the
            // top of samples.log maps it to a module offset, which the decrypted modules' symbol
            // tables name. (Blaming "the first eboot address on the stack" picked up stale
            // values and named the wrong callers.)
            if ((sample >= kSystemLibs && sample < 2 * kSystemLibs) || copy_fn) {
                if (!copy_fn)
                    sample |= kCallerTag;
                // rpcs3: and who called into the system library (eboot addresses on the stack,
                // nearest first, relative to .text; may include stale values)
                const int w = t.wait_count.load(std::memory_order_relaxed);
                if (w < kMaxWaitStacks) {
                    const uintptr_t text = reinterpret_cast<uintptr_t>(__text_start);
                    const auto* stack = reinterpret_cast<const uint64_t*>(regs[kRspIndex]);
                    // not past the stack's end: reading there crashed rpcs3 as DMC4 stopped (v01.51)
                    const uintptr_t rsp = regs[kRspIndex];
                    const uintptr_t end = t.stack_end ? t.stack_end : (rsp | 0xfff) + 1;
                    const bool inside = !t.stack_end || (rsp >= t.stack_start && rsp < t.stack_end);
                    const int words = inside && end > rsp ? static_cast<int>(std::min<uintptr_t>(256, (end - rsp) / 8)) : 0;
                    int found = 0;
                    if (copy_fn)
                        t.wait_stacks[w][found++] = copy_fn - text;
                    for (int k = 0; k < words && found < kWaitPcs; k++) {
                        if (stack[k] >= text && stack[k] < text + kTextWindow)
                            t.wait_stacks[w][found++] = stack[k] - text;
                    }
                    for (; found < kWaitPcs; found++)
                        t.wait_stacks[w][found] = 0;
                    t.wait_count.store(w + 1, std::memory_order_release);
                }
            }
            if (g_incl_owner.load(std::memory_order_relaxed) == &t)
                walkFrames(t, regs, g_incl[n]);
            t.samples[n] = sample;
            t.count.store(n + 1, std::memory_order_release);
        }
        return;
    }
}

void writeLine(int fd, const char* text) {
    size_t length = strlen(text);
    while (length > 0) {
        const ssize_t written = write(fd, text, length);
        if (written <= 0)
            return;
        text += written;
        length -= static_cast<size_t>(written);
    }
}

void noteHotJit(uint64_t address, int count);

// rpcs3: the window's samples inside system libraries, grouped by the eboot call chain that led
// there: "  P% wait A B C D" (percent of those samples; addresses relative to .text)
void reportWaits(int fd, ThreadSamples& t) {
    struct Chain { uint64_t pcs[kWaitPcs]; };
    static Chain chains[kMaxWaitStacks];
    const int n = std::min(t.wait_count.load(std::memory_order_acquire), kMaxWaitStacks);
    memcpy(chains, t.wait_stacks, sizeof(Chain) * n);
    t.wait_count.store(0, std::memory_order_release);
    if (n == 0)
        return;
    auto less = [](const Chain& a, const Chain& b) { return memcmp(a.pcs, b.pcs, sizeof(a.pcs)) < 0; };
    std::sort(chains, chains + n, less);
    struct Entry { int first; int count; };
    static Entry entries[kMaxWaitStacks];
    int unique = 0;
    for (int i = 0; i < n;) {
        int j = i;
        while (j < n && memcmp(chains[j].pcs, chains[i].pcs, sizeof(chains[i].pcs)) == 0)
            j++;
        entries[unique++] = {i, j - i};
        i = j;
    }
    std::sort(entries, entries + unique, [](const Entry& a, const Entry& b) { return a.count > b.count; });
    char line[256];
    snprintf(line, sizeof(line), "-- waits of %s: %d samples\n", t.name, n);
    writeLine(fd, line);
    for (int i = 0; i < unique && i < 20 && entries[i].count >= 2; i++) {
        const uint64_t* pcs = chains[entries[i].first].pcs;
        snprintf(line, sizeof(line), "  %5.1f%% wait 0x%llx 0x%llx 0x%llx 0x%llx\n", 100.0 * entries[i].count / n,
                 static_cast<unsigned long long>(pcs[0]), static_cast<unsigned long long>(pcs[1]),
                 static_cast<unsigned long long>(pcs[2]), static_cast<unsigned long long>(pcs[3]));
        writeLine(fd, line);
    }
}

// Aggregates one thread's window: sorts the samples in place and prints the top entries.
void report(int fd, ThreadSamples& t, double window_start) {
    // Copy first: the handler keeps writing into t.samples once count is reset.
    static uint64_t s[kMaxSamples];
    const int n = std::min(t.count.load(std::memory_order_acquire), kMaxSamples);
    memcpy(s, t.samples, sizeof(uint64_t) * n);
    // rpcs3: the call chains too, before the handler may write new samples' chains over them
    bool incl = g_incl_owner.load(std::memory_order_relaxed) == &t;
    static uint64_t chains[kMaxSamples * kInclDepth];
    if (incl)
        memcpy(chains, g_incl, sizeof(uint64_t) * kInclDepth * n);
    t.count.store(0, std::memory_order_release);
    // v02.94: the thread got the chains during this window - its earlier samples have another thread's
    if (incl && g_incl_skip.exchange(false))
        incl = false;
    if (n == 0)
        return;
    const uintptr_t text = reinterpret_cast<uintptr_t>(__text_start);

    // Eboot and JIT code: bucket by 16 bytes (eboot addresses relative to .text; JIT addresses
    // tagged with bit 63).
    for (int i = 0; i < n; i++) {
        if (s[i] & kCallerTag) {
            s[i] &= ~0xFULL;  // system module address (see the module list)
            continue;
        }
        const bool eboot = s[i] >= text && s[i] < text + kTextWindow;
        s[i] = eboot ? ((s[i] - text) & ~0xFULL) : (s[i] | (1ULL << 63)) & ~0xFULL;
    }
    // v02.94: each sample's bucket with its nearest callers, while the samples are still in the chains' order
    struct Fold { uint64_t pcs[1 + kFoldDepth]; };
    static Fold folds[kMaxSamples];
    if (incl) {
        for (int i = 0; i < n; i++) {
            folds[i].pcs[0] = s[i];
            memcpy(&folds[i].pcs[1], &chains[static_cast<size_t>(i) * kInclDepth], sizeof(uint64_t) * kFoldDepth);
        }
    }
    std::sort(s, s + n);
    struct Entry { uint64_t key; int count; };
    static Entry entries[kMaxSamples];
    int unique = 0, eboot_samples = 0;
    for (int i = 0; i < n;) {
        int j = i;
        while (j < n && s[j] == s[i])
            j++;
        entries[unique++] = {s[i], j - i};
        if (!(s[i] >> 62))
            eboot_samples += j - i;
        i = j;
    }
    std::sort(entries, entries + unique, [](const Entry& a, const Entry& b) { return a.count > b.count; });

    char line[256];
    snprintf(line, sizeof(line), "== %.0f s, %s: %d samples, %d in eboot code (%.0f%%)\n",
             window_start, t.name, n, eboot_samples, 100.0 * eboot_samples / n);
    writeLine(fd, line);
    // Every bucket seen at least twice (up to 1500): a function spread over many 16-byte buckets
    // fell below a top-60 cut, hiding about half of a busy thread. Aggregated per function
    // offline (symbolizer, JIT block map).
    for (int i = 0; i < unique && i < 1500 && entries[i].count >= 2; i++) {
        if (entries[i].key >> 63) {
            const uint64_t address = entries[i].key & ~(1ULL << 63);
            snprintf(line, sizeof(line), "  %5.1f%% jit 0x%llx\n", 100.0 * entries[i].count / n,
                     static_cast<unsigned long long>(address));
            noteHotJit(address, entries[i].count);
        }
        else if (entries[i].key & kCallerTag)
            snprintf(line, sizeof(line), "  %5.1f%% sys 0x%llx\n",
                     100.0 * entries[i].count / n,
                     static_cast<unsigned long long>(entries[i].key & ~kCallerTag));
        else
            snprintf(line, sizeof(line), "  %5.1f%% elf 0x%llx\n", 100.0 * entries[i].count / n,
                     static_cast<unsigned long long>(entries[i].key));
        writeLine(fd, line);
    }

    // rpcs3: inclusive profile - each return address (16-byte bucket) once per sample, counted over
    // the window: the share of samples spent in a call from there
    if (incl) {
        static uint64_t buckets[kMaxSamples * kInclDepth];
        int m = 0;
        for (int i = 0; i < n; i++) {
            const uint64_t* c = &chains[static_cast<size_t>(i) * kInclDepth];
            for (int d = 0; d < kInclDepth && c[d]; d++) {
                const uint64_t bucket = c[d] & ~0xFULL;
                bool seen = false;
                for (int e = 0; e < d; e++)
                    seen |= (c[e] & ~0xFULL) == bucket;
                if (!seen)
                    buckets[m++] = bucket;
            }
        }
        std::sort(buckets, buckets + m);
        static Entry incl_entries[kMaxSamples * kInclDepth];
        int u = 0;
        for (int i = 0; i < m;) {
            int j = i;
            while (j < m && buckets[j] == buckets[i])
                j++;
            incl_entries[u++] = {buckets[i], j - i};
            i = j;
        }
        std::sort(incl_entries, incl_entries + u, [](const Entry& a, const Entry& b) { return a.count > b.count; });
        for (int i = 0; i < u && i < 600 && incl_entries[i].count >= 3; i++) {
            snprintf(line, sizeof(line), "  %5.1f%% incl 0x%llx\n", 100.0 * incl_entries[i].count / n,
                     static_cast<unsigned long long>(incl_entries[i].key));
            writeLine(fd, line);
        }

        // v02.94: whole chains - equal ones counted, the most frequent first; written in blocks (a line each
        // was a write() each)
        std::sort(folds, folds + n, [](const Fold& a, const Fold& b) { return memcmp(a.pcs, b.pcs, sizeof(a.pcs)) < 0; });
        struct FoldEntry { int first; int count; };
        static FoldEntry fold_entries[kMaxSamples];
        int fu = 0;
        for (int i = 0; i < n;) {
            int j = i;
            while (j < n && memcmp(folds[j].pcs, folds[i].pcs, sizeof(folds[i].pcs)) == 0)
                j++;
            fold_entries[fu++] = {i, j - i};
            i = j;
        }
        std::sort(fold_entries, fold_entries + fu, [](const FoldEntry& a, const FoldEntry& b) { return a.count > b.count; });
        static char block[1 << 16];
        size_t used = 0;
        for (int i = 0; i < fu && i < kMaxFoldLines; i++) {
            const uint64_t* p = folds[fold_entries[i].first].pcs;
            const char* kind = (p[0] >> 63) ? "jit" : (p[0] & kCallerTag) ? "sys" : "elf";
            const uint64_t leaf = (p[0] >> 63) ? p[0] & ~(1ULL << 63) : p[0] & ~kCallerTag;
            used += snprintf(block + used, 64, "  %d fold %s 0x%llx", fold_entries[i].count, kind, static_cast<unsigned long long>(leaf));
            for (int d = 1; d <= kFoldDepth && p[d]; d++)
                used += snprintf(block + used, 24, " 0x%llx", static_cast<unsigned long long>(p[d]));
            block[used++] = '\n';
            if (used > sizeof(block) - 512) {
                block[used] = 0;
                writeLine(fd, block);
                used = 0;
            }
        }
        block[used] = 0;
        writeLine(fd, block);
    }
}

// 64 KiB chunks of JIT code sampled since the last dump (dumpJitCode).
constexpr int kMaxHotChunks = 96;
uint64_t g_hot_chunks[kMaxHotChunks];
int g_hot_chunk_count = 0;

void noteHotJit(uint64_t address, int count) {
    if (count < 3)
        return;
    const uint64_t chunk = address & ~0xFFFFULL;
    for (int i = 0; i < g_hot_chunk_count; i++) {
        if (g_hot_chunks[i] == chunk)
            return;
    }
    if (g_hot_chunk_count < kMaxHotChunks)
        g_hot_chunks[g_hot_chunk_count++] = chunk;
}

double now() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<double>(ts.tv_sec) + static_cast<double>(ts.tv_nsec) / 1e9;
}

// Loaded modules and their segments, so "sys" samples can be mapped to module offsets.
struct ModuleSegment {
    void* address;
    uint32_t size;
    int32_t prot;
};
struct ModuleInfo {
    size_t size;
    char name[256];
    ModuleSegment segments[4];
    uint32_t segment_count;
    uint8_t fingerprint[20];
};
extern "C" int32_t sceKernelGetModuleList(int32_t* handles, size_t count, size_t* available);
extern "C" int32_t sceKernelGetModuleInfo(int32_t handle, ModuleInfo* info);

void writeModuleList(int fd) {
    int32_t handles[256];
    size_t count = 0;
    static size_t s_listed = 0;  // relisted when modules get loaded (e.g. RADV's GnmDriver)
    if (sceKernelGetModuleList(handles, 256, &count) != 0 || count == s_listed)
        return;
    s_listed = count;
    char line[512];
    for (size_t m = 0; m < count && m < 256; m++) {
        ModuleInfo info;
        memset(&info, 0, sizeof(info));
        info.size = sizeof(info);
        if (sceKernelGetModuleInfo(handles[m], &info) != 0)
            continue;
        int len = snprintf(line, sizeof(line), "module %s", info.name);
        for (uint32_t g = 0; g < info.segment_count && g < 4; g++)
            len += snprintf(line + len, sizeof(line) - len, " seg %p+0x%x/%d",
                            info.segments[g].address, info.segments[g].size, info.segments[g].prot);
        snprintf(line + len, sizeof(line) - len, "\n");
        writeLine(fd, line);
    }
}

}  // namespace

extern "C" int32_t sceKernelQueryMemoryProtection(void* address, void** start, void** end,
                                                  uint32_t* protection);
// Emulated MEM1 (set by Core/HW/Memmap.cpp), dumped with the JIT code.
extern "C" void* ps4_profile_guest_ram;
extern "C" uint32_t ps4_profile_guest_ram_size;
extern "C" {
void* ps4_profile_guest_ram = nullptr;
uint32_t ps4_profile_guest_ram_size = 0;
}

namespace {

bool isReadable(uint64_t address, uint64_t size) {
    void* start = nullptr;
    void* end = nullptr;
    uint32_t protection = 0;
    return sceKernelQueryMemoryProtection(reinterpret_cast<void*>(address), &start, &end,
                                          &protection) == 0 &&
           (protection & 1) && address + size <= reinterpret_cast<uintptr_t>(end);
}

// jitcode.bin: records of {u64 address, u64 size, bytes}. Copied through a buffer first so the
// kernel never reads JIT memory for the file write.
void dumpJitCode() {
    const int fd = open("/data/rpcs3/jitcode.bin", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) {
        static uint8_t buffer[0x10000];
        for (int i = 0; i < g_hot_chunk_count; i++) {
            if (!isReadable(g_hot_chunks[i], sizeof(buffer)))
                continue;
            memcpy(buffer, reinterpret_cast<const void*>(g_hot_chunks[i]), sizeof(buffer));
            const uint64_t header[2] = {g_hot_chunks[i], sizeof(buffer)};
            write(fd, header, sizeof(header));
            write(fd, buffer, sizeof(buffer));
        }
        close(fd);
    }
    g_hot_chunk_count = 0;
    if (ps4_profile_guest_ram && ps4_profile_guest_ram_size) {
        const int ram = open("/data/rpcs3/mem1.bin", O_WRONLY | O_CREAT | O_TRUNC, 0666);
        if (ram >= 0) {
            static uint8_t copy[0x100000];
            for (uint32_t offset = 0; offset < ps4_profile_guest_ram_size; offset += sizeof(copy)) {
                const uint32_t size =
                    std::min<uint32_t>(sizeof(copy), ps4_profile_guest_ram_size - offset);
                memcpy(copy, static_cast<const uint8_t*>(ps4_profile_guest_ram) + offset, size);
                write(ram, copy, size);
            }
            close(ram);
        }
    }
}

std::atomic<bool> g_sampler_on{false};

}  // namespace
extern "C" void ps4_watch_thread(const char* name);
namespace {

void* samplerThread(void*) {
    // by name in the busy report (it was one of the "(unnamed)" threads: ~13% of a core while sampling)
    ps4_watch_thread("Profiler");
    const int fd = open("/data/rpcs3/samples.log", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0)
        return nullptr;
    writeModuleList(fd);
    const double start = now();
    double window_start = start, last_dump = start;
    const timespec period = {0, 1000000}, paused = {0, 100000000};
    for (;;) {
        // Profiler switched off in the menus: no signals, no new windows until it is back on.
        if (!g_sampler_on.load(std::memory_order_relaxed)) {
            nanosleep(&paused, nullptr);
            window_start = now();
            continue;
        }
        nanosleep(&period, nullptr);
        const int threads = g_thread_count.load(std::memory_order_acquire);
        for (int i = 0; i < threads; i++) {
            // rpcs3: a slot whose thread ended is free (thread 0) until a new thread takes it
            if (const pthread_t thread = g_threads[i].thread.load(std::memory_order_relaxed); thread != pthread_t{})
                pthread_kill(thread, kSigProf);
        }
        if (now() - window_start >= 10.0) {
            writeModuleList(fd);
            for (int i = 0; i < threads; i++) {
                if (g_threads[i].thread.load(std::memory_order_relaxed) == pthread_t{} && !g_threads[i].count.load())
                    continue;
                report(fd, g_threads[i], window_start - start);
                reportWaits(fd, g_threads[i]);
            }
            window_start = now();
            if (window_start - last_dump >= 60.0) {
                dumpJitCode();
                last_dump = window_start = now();
                writeLine(fd, "(jitcode.bin and mem1.bin updated)\n");
            }
        }
    }
    return nullptr;
}

}  // namespace

// ---------------------------------------------------------------------------------------------
// Hang dumps: every thread that matters registers here (ps4_watch_thread, also done by
// ps4_sampler_register_thread). ps4_dump_thread_stacks() signals each one; the handler records
// its instruction pointer and every eboot code address on its stack (return addresses, newest
// first). Used by DolphinNoGUI's watchdog when emulation stops advancing.
namespace {
constexpr int kSigDump = 30;  // SIGUSR1 (FreeBSD)
constexpr int kMaxWatched = 96, kMaxFrames = 48;  // every thread of the app (pthread_create wrap)
// A thread away from its registered stack (Cemu's CPU threads run the emulated threads on fiber
// stacks): this much above rsp is scanned, within its mapping.
constexpr uintptr_t kForeignStackScan = 16 * 1024;

struct WatchedThread {
    std::atomic<pthread_t> thread{};
    char name[32] = {};  // copied: some callers pass temporaries
    // Highest stack address the dump may read: the thread's stack position when it registered
    // (plus its caller's frame). Reading a fixed amount above rsp ran off the top of small thread
    // stacks (the Wiimote scanner's) and crashed the app in the middle of a hang dump.
    uintptr_t stack_limit = 0;
    int tid = 0;  // kernel thread id (pthread_getthreadid_np): mutex objects record their owner's
    uint64_t rip = 0;
    uint64_t frames[kMaxFrames];
    int frame_count = 0;
    // Blocked in _umtx_op (the kernel's wait for mutexes, condition variables, semaphores): its
    // arguments - object, operation, value, second object (condition variable waits: the mutex) -
    // and the first 16 bytes of both objects (a FreeBSD mutex starts with its owner's thread id).
    bool in_umtx = false;
    uint64_t umtx_obj = 0, umtx_op = 0, umtx_val = 0, umtx_obj2 = 0;
    uint32_t umtx_words[4] = {}, umtx_words2[4] = {};
    std::atomic<int> done{0};
};
WatchedThread g_watched[kMaxWatched];
std::atomic<int> g_watched_count{0};
// Self-reported CPU time per slot (ps4_thread_cpu_tick, below)
std::atomic<uint64_t> g_watched_cpu_ns[kMaxWatched];

// rpcs3: a slot is cleared when its thread exits (a pthread key destructor) and reused by the next
// thread. RPCS3 starts a thread per compiled module - hundreds - and the 96 slots were full long
// before the game's own threads started; the busy report also signals every watched thread, which
// must never reach one that is gone. The generation tells the report a slot has a new thread.
std::atomic<uint32_t> g_watched_gen[kMaxWatched];
pthread_key_t g_unwatch_key;
std::atomic<int> g_unwatch_key_state{0};  // 0 none, 1 creating, 2 ready

void unwatchThread(void* value) {
    const int i = static_cast<int>(reinterpret_cast<uintptr_t>(value)) - 1;
    if (i < 0 || i >= kMaxWatched)
        return;
    g_watched_cpu_ns[i].store(0, std::memory_order_relaxed);
    g_watched_gen[i].fetch_add(1, std::memory_order_release);
    g_watched[i].thread.store(pthread_t{}, std::memory_order_release);
}

void setUnwatchOnExit(int index) {
    int state = 0;
    if (g_unwatch_key_state.compare_exchange_strong(state, 1)) {
        pthread_key_create(&g_unwatch_key, unwatchThread);
        g_unwatch_key_state.store(2, std::memory_order_release);
    }
    while (g_unwatch_key_state.load(std::memory_order_acquire) != 2)
        sched_yield();
    pthread_setspecific(g_unwatch_key, reinterpret_cast<void*>(static_cast<uintptr_t>(index) + 1));
}

void dumpHandler(int, siginfo_t*, void* context) {
    const pthread_t self = pthread_self();
    const uintptr_t text = reinterpret_cast<uintptr_t>(__text_start);
    for (int i = 0; i < g_watched_count.load(std::memory_order_acquire); i++) {
        WatchedThread& t = g_watched[i];
        if (t.thread.load(std::memory_order_relaxed) != self)
            continue;
        const auto* regs =
            reinterpret_cast<const uint64_t*>(static_cast<char*>(context) + kMcontextOffset);
        t.rip = regs[kRipIndex];
        // libkernel's _umtx_op stub: "mov $0x1c6, %rax; mov %rcx, %r10; syscall" (12 bytes), the
        // interrupted thread sits right after the syscall. FreeBSD mcontext: rdi 1, rsi 2, rdx 3,
        // r10 10. Only then are the argument registers known to be the wait's.
        t.in_umtx = false;
        if (t.rip >= kSystemLibs && t.rip < 2 * kSystemLibs) {
            const auto* code = reinterpret_cast<const uint8_t*>(t.rip - 12);
            static const uint8_t kUmtxStub[12] = {0x48, 0xc7, 0xc0, 0xc6, 0x01, 0x00,
                                                  0x00, 0x49, 0x89, 0xca, 0x0f, 0x05};
            if (memcmp(code, kUmtxStub, sizeof(kUmtxStub)) == 0) {
                // Registers only: the objects are read by the dumping thread, after checking that
                // they are mapped (a register that wasn't a pointer crashed v02.37 here).
                t.in_umtx = true;
                t.umtx_obj = regs[1];
                t.umtx_op = regs[2];
                t.umtx_val = regs[3];
                t.umtx_obj2 = regs[10];
            }
        }
        // Only scan a stack that is plausibly this registration's: a thread that registered and
        // exited can leave its pthread handle to a new thread, whose stack is elsewhere (a v02.34
        // hang dump crashed scanning from one thread's rsp to another's stack limit).
        const uint64_t rsp = regs[kRspIndex];
        const bool same_thread = pthread_getthreadid_np() == t.tid;
        const bool sane = t.stack_limit > rsp && t.stack_limit - rsp <= (1u << 20);
        const auto* stack = reinterpret_cast<const uint64_t*>(rsp);
        uintptr_t limit_address = rsp;
        if (same_thread && sane) {
            limit_address = t.stack_limit;
        } else if (same_thread) {
            void* start = nullptr;
            void* end = nullptr;
            uint32_t protection = 0;
            if (sceKernelQueryMemoryProtection(reinterpret_cast<void*>(rsp), &start, &end,
                                               &protection) == 0 && (protection & 1))
                limit_address = std::min<uintptr_t>(rsp + kForeignStackScan,
                                                    reinterpret_cast<uintptr_t>(end));
        }
        const auto* limit = reinterpret_cast<const uint64_t*>(limit_address);
        int n = 0;
        for (const uint64_t* p = stack; p < limit && n < kMaxFrames; p++) {
            if (*p >= text && *p < text + kTextWindow)
                t.frames[n++] = *p - text;
        }
        t.frame_count = n;
        t.done.store(1, std::memory_order_release);
        return;
    }
}

void installDumpHandler() {
    static std::atomic<bool> installed{false};
    if (installed.exchange(true))
        return;
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    void (*handler)(int, siginfo_t*, void*) = dumpHandler;
    memcpy(&action, &handler, sizeof(handler));
    action.sa_flags = kSaSiginfo | kSaRestart;
    sigemptyset(&action.sa_mask);
    sigaction(kSigDump, &action, nullptr);
}
}  // namespace

extern "C" void ps4_heap_private_arena(const char* name);  // ps4_runtime.cpp

extern "C" void ps4_watch_thread(const char* name) {
    installDumpHandler();
    ps4_heap_private_arena(name);
    const pthread_t self = pthread_self();
    for (int i = 0; i < std::min(g_watched_count.load(), kMaxWatched); i++) {
        if (g_watched[i].thread.load() == self) {
            // already watched (every thread is, from its start): the name it gives itself
            if (name)
                snprintf(g_watched[i].name, sizeof(g_watched[i].name), "%s", name);
            return;
        }
    }
    // A slot an exited thread left, else a new one
    int index = -1;
    for (int i = 0; i < std::min(g_watched_count.load(), kMaxWatched) && index < 0; i++) {
        pthread_t empty{};
        if (g_watched_gen[i].load(std::memory_order_acquire) != 0 &&
            g_watched[i].thread.compare_exchange_strong(empty, self))
            index = i;
    }
    if (index < 0) {
        index = g_watched_count.fetch_add(1);
        if (index >= kMaxWatched)
            return;
    }
    setUnwatchOnExit(index);
    snprintf(g_watched[index].name, sizeof(g_watched[index].name), "%s", name ? name : "?");
    // Up to and including this function's own return address (frame + 16): threads that register
    // first thing (e.g. the analytics reporter) sit within 256 bytes of their stack's top, and a
    // larger margin read past it. Where a thread is stuck lies deeper than this anyway.
    g_watched[index].stack_limit = reinterpret_cast<uintptr_t>(__builtin_frame_address(0)) + 16;
    g_watched[index].tid = pthread_getthreadid_np();
    g_watched[index].thread.store(self);
}

extern "C" int32_t sceKernelQueryMemoryProtection(void* address, void** start, void** end,
                                                  uint32_t* protection);

// Copies 16 bytes at `address` if they lie in readable memory (else leaves zeros).
static void readIfMapped(uint64_t address, uint32_t (&words)[4]) {
    memset(words, 0, sizeof(words));
    void* start = nullptr;
    void* end = nullptr;
    uint32_t protection = 0;
    if (address < 0x10000 ||
        sceKernelQueryMemoryProtection(reinterpret_cast<void*>(address), &start, &end,
                                       &protection) != 0 ||
        !(protection & 1) || address + 16 > reinterpret_cast<uintptr_t>(end))
        return;
    memcpy(words, reinterpret_cast<const void*>(address), sizeof(words));
}

extern "C" __attribute__((weak)) void ps4_crash_jit_info(int fd, uint64_t rip, int brief);
extern "C" __attribute__((weak)) void ps4_recompiler_status(int fd);  // the emulator's (Crema)
extern "C" __attribute__((weak)) void ps4_hang_guest_threads(int fd);  // the emulator's (Crema)

// Writes the stacks of the watched threads whose name starts with `prefix` (nullptr: every one) to
// `path` (appending), headed by `reason`; `guest` adds the emulator's own view (its recompiler,
// the emulated threads) after them.
static void dumpStacks(const char* path, const char* reason, const char* prefix, bool guest) {
    const int fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd < 0) {
        char line[200];
        snprintf(line, sizeof(line), "hang report: cannot open %s (errno %d)", path, errno);
        ps4_boot_trace(line);
        return;
    }
    char line[256];
    snprintf(line, sizeof(line), "==== %s (eboot addresses relative to .text, symbolize with "
                                 "llvm-symbolizer --obj=<oelf>)\n", reason);
    writeLine(fd, line);
    const uintptr_t text = reinterpret_cast<uintptr_t>(__text_start);
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    for (int i = 0; i < count; i++) {
        WatchedThread& t = g_watched[i];
        t.done.store(0);
        if (t.thread.load() == pthread_t{})
            continue;  // exited (slot free)
        if (prefix && strncmp(t.name, prefix, strlen(prefix)) != 0)
            continue;
        // A thread that gets no core never runs the handler: the PS4 schedules by strict priority,
        // and busy threads at its level kept every other one off the cores (Tekken 6, v02.20: five
        // spinning SPURS threads, the whole app silent). It answers at the top priority, then goes back.
        const pthread_t target = t.thread.load();
        int32_t priority = -1;
        const bool boosted = scePthreadGetprio(target, &priority) == 0 && scePthreadSetprio(target, 256) == 0;
        if (pthread_kill(target, kSigDump) != 0) {
            if (boosted)
                scePthreadSetprio(target, priority);
            snprintf(line, sizeof(line), "-- %s: signal failed (thread gone?)\n", t.name);
            writeLine(fd, line);
            continue;
        }
        const timespec pause = {0, 1000000};
        for (int w = 0; w < 200 && !t.done.load(std::memory_order_acquire); w++)
            nanosleep(&pause, nullptr);
        if (boosted)
            scePthreadSetprio(target, priority);
        if (!t.done.load(std::memory_order_acquire)) {
            snprintf(line, sizeof(line), "-- %s (priority %d): no answer (signals blocked?)\n", t.name,
                     priority);
            writeLine(fd, line);
            continue;
        }
        const bool in_eboot = t.rip >= text && t.rip < text + kTextWindow;
        snprintf(line, sizeof(line), "-- %s (thread id %d, priority %d): rip %s0x%llx\n", t.name, t.tid,
                 priority, in_eboot ? "elf " : "(system/JIT) ",
                 static_cast<unsigned long long>(in_eboot ? t.rip - text : t.rip));
        writeLine(fd, line);
        // in recompiled game code: which game function (the emulator's, Crema: PPCRecompiler.cpp)
        if (!in_eboot && ps4_crash_jit_info)
            ps4_crash_jit_info(fd, t.rip, 1);
        if (t.in_umtx) {
            readIfMapped(t.umtx_obj, t.umtx_words);
            readIfMapped(t.umtx_obj2, t.umtx_words2);
            snprintf(line, sizeof(line),
                     "   blocked in _umtx_op(obj %#llx, op %llu, val %#llx, obj2 %#llx); obj: %08x "
                     "%08x %08x %08x; obj2: %08x %08x %08x %08x\n",
                     static_cast<unsigned long long>(t.umtx_obj),
                     static_cast<unsigned long long>(t.umtx_op),
                     static_cast<unsigned long long>(t.umtx_val),
                     static_cast<unsigned long long>(t.umtx_obj2), t.umtx_words[0], t.umtx_words[1],
                     t.umtx_words[2], t.umtx_words[3], t.umtx_words2[0], t.umtx_words2[1],
                     t.umtx_words2[2], t.umtx_words2[3]);
            writeLine(fd, line);
        }
        writeLine(fd, "   stack:");
        for (int f = 0; f < t.frame_count; f++) {
            snprintf(line, sizeof(line), " 0x%llx", static_cast<unsigned long long>(t.frames[f]));
            writeLine(fd, line);
        }
        writeLine(fd, "\n");
    }
    // The emulator's view last: it takes locks and allocates, and in a freeze (the freeze watch) may
    // never return - the host stacks above are already written by then.
    if (guest && ps4_recompiler_status)
        ps4_recompiler_status(fd);
    if (guest && ps4_hang_guest_threads)
        ps4_hang_guest_threads(fd);
    close(fd);
}

// Writes every watched thread's stack to `path` (appending), headed by `reason`.
extern "C" void ps4_dump_thread_stacks(const char* path, const char* reason) {
    dumpStacks(path, reason, nullptr, true);
}

// The same for the threads whose name starts with `prefix` ("" = every one), host stacks only: a
// look at a running app (rpcs3's hook "stacks": which code a thread the profiler doesn't sample is in).
extern "C" void ps4_dump_thread_stacks_matching(const char* path, const char* reason, const char* prefix) {
    dumpStacks(path, reason, prefix, false);
}

// Every watched thread whose name starts with `prefix` to `priority` (the freeze watch's test: do the
// other threads run again with the emulated SPUs below them?). Returns how many.
extern "C" int ps4_watched_set_prio(const char* prefix, int priority) {
    const size_t length = strlen(prefix);
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    int changed = 0;
    for (int i = 0; i < count; i++) {
        const pthread_t thread = g_watched[i].thread.load();
        if (thread != pthread_t{} && strncmp(g_watched[i].name, prefix, length) == 0 &&
            scePthreadSetprio(thread, priority) == 0)
            changed++;
    }
    return changed;
}

// rpcs3 (v02.73, "sched fifo|rr|spu"): the watched threads whose name starts with prefix ("" = all) to a scheduling
// policy - 1 FIFO (a thread keeps its core until it blocks or a higher priority comes), 3 round robin (threads of one
// priority take turns) - their priority kept
extern "C" int ps4_watched_set_policy(const char* prefix, int policy) {
    const size_t length = strlen(prefix);
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    int changed = 0;
    for (int i = 0; i < count; i++) {
        const pthread_t thread = g_watched[i].thread.load();
        if (thread == pthread_t{} || strncmp(g_watched[i].name, prefix, length) != 0)
            continue;
        int old = 0;
        struct sched_param param {};
        if (scePthreadGetschedparam(thread, &old, &param) == 0 && old != policy &&
            scePthreadSetschedparam(thread, policy, &param) == 0)
            changed++;
    }
    return changed;
}

// rpcs3 (v02.85): the eighth core.
// The app's threads run on cores 0-6 (kAppCores in ps4_runtime.cpp: six of the app's own and the seventh, which it
// shares with the system); the eighth is the system's. Every game is bound by the whole CPU here (a Tekken 6 fight
// keeps 6.5 of the 7 cores busy), so one more core would be worth up to a seventh more of everything - if the kernel
// lets a thread of this process onto it. Two ways to ask: Sony's scePthreadSetaffinity, and the kernel's own
// cpuset_setaffinity (libkernel exports the FreeBSD call) for one thread id.
extern "C" int32_t sceKernelGetCurrentCpu(void);
extern "C" int sceKernelDlsym(int handle, const char* symbol, void** address);
extern "C" int32_t scePthreadSetaffinity(pthread_t thread, uint64_t mask);
extern "C" int32_t scePthreadGetaffinity(pthread_t thread, uint64_t* mask);

namespace {
using KernelSetAffinity = int (*)(int level, int which, int64_t id, size_t size, const void* mask);

KernelSetAffinity kernelSetAffinity() {
    static const KernelSetAffinity fn = [] {
        void* address = nullptr;
        sceKernelDlsym(0x2001, "cpuset_setaffinity", &address);  // 0x2001: libkernel
        return reinterpret_cast<KernelSetAffinity>(address);
    }();
    return fn;
}

// cpuset_setaffinity(CPU_LEVEL_WHICH, CPU_WHICH_TID, thread id): 0, the errno, or -2 when libkernel has no such call
int kernelSetCores(int tid, uint64_t mask) {
    const KernelSetAffinity fn = kernelSetAffinity();
    if (!fn)
        return -2;
    const uint64_t set[2] = {mask, 0};
    errno = 0;
    if (fn(3, 1, tid, sizeof(set), set) == 0)
        return 0;
    const int first = errno;
    errno = 0;
    if (fn(3, 1, tid, sizeof(uint64_t), set) == 0)  // (a kernel whose core set is 64 bits wide)
        return 0;
    return errno ? errno : first ? first : -1;
}

// The calling thread counts for `ms`: how far it gets and how much of the time it had a core
void countFor(int ms, uint64_t* rounds, double* share) {
    timespec wall0{}, wall{}, cpu0{}, cpu{};
    clock_gettime(CLOCK_MONOTONIC, &wall0);
    clock_gettime(14, &cpu0);  // FreeBSD CLOCK_THREAD_CPUTIME_ID
    const auto since = [](const timespec& a, const timespec& b) {
        return static_cast<double>(b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) / 1e9;
    };
    volatile uint64_t n = 0;
    do {
        for (int i = 0; i < 20000; i++)
            n = n + 1;
        clock_gettime(CLOCK_MONOTONIC, &wall);
    } while (since(wall0, wall) * 1000 < ms);
    clock_gettime(14, &cpu);
    *rounds = n;
    *share = since(cpu0, cpu) / since(wall0, wall);
}

struct Core7Result {
    uint64_t before = 0, after = 0;
    int sony80 = -1, kernel80 = -1, sonyFF = -1, kernelFF = -1;
    int cpu5 = -1, cpu7 = -1;
    uint64_t rounds5 = 0, rounds7 = 0;
    double share5 = 0, share7 = 0;
    bool ran7 = false;
};

void* core7Body(void* raw) {
    Core7Result& r = *static_cast<Core7Result*>(raw);
    const pthread_t self = pthread_self();
    const int tid = pthread_getthreadid_np();
    scePthreadGetaffinity(self, &r.before);
    // what a core of the app's own gives this loop
    scePthreadSetaffinity(self, 1ull << 5);
    usleep(1000);
    countFor(150, &r.rounds5, &r.share5);
    r.cpu5 = sceKernelGetCurrentCpu();
    // the eighth core alone
    r.sony80 = scePthreadSetaffinity(self, 0x80);
    if (r.sony80 != 0)
        r.kernel80 = kernelSetCores(tid, 0x80);
    if (r.sony80 == 0 || r.kernel80 == 0) {
        usleep(1000);
        countFor(150, &r.rounds7, &r.share7);
        r.cpu7 = sceKernelGetCurrentCpu();
        r.ran7 = true;
    }
    // all eight
    r.sonyFF = scePthreadSetaffinity(self, 0xff);
    if (r.sonyFF != 0)
        r.kernelFF = kernelSetCores(tid, 0xff);
    scePthreadGetaffinity(self, &r.after);
    return nullptr;
}
}  // namespace

// A thread of its own asks for the eighth core both ways and says what came back, where it then ran and how much
// of that core it got (a counting loop, against the same loop on core 5). One line into `out`.
extern "C" void ps4_core7_probe(char* out, size_t size) {
    Core7Result r;
    pthread_t thread;
    if (pthread_create(&thread, nullptr, core7Body, &r) != 0) {
        snprintf(out, size, "cores: the probe thread could not be started");
        return;
    }
    pthread_join(thread, nullptr);
    char ran[160] = "it did not get there";
    if (r.ran7)
        snprintf(ran, sizeof(ran), "ran on core %d with %.0f%% of it, %llu counts in 150 ms (core %d: %.0f%%, %llu)", r.cpu7,
                 r.share7 * 100, static_cast<unsigned long long>(r.rounds7), r.cpu5, r.share5 * 100,
                 static_cast<unsigned long long>(r.rounds5));
    snprintf(out, size,
             "cores: the eighth core (mask 80) - scePthreadSetaffinity 0x%x, the kernel's cpuset_setaffinity %d; %s | all "
             "eight (mask ff): 0x%x, %d | the thread's mask before %#llx, after %#llx (kernel call: -1 not tried, -2 not in "
             "libkernel, else errno)",
             r.sony80, r.kernel80, ran, r.sonyFF, r.kernelFF, static_cast<unsigned long long>(r.before),
             static_cast<unsigned long long>(r.after));
}

// The watched threads whose name starts with `prefix` ("" = all) to a core mask, by Sony's call or (kernel != 0) the
// kernel's own: to try the eighth core in a running game. Returns how many took it; *error: the first refusal.
extern "C" int ps4_watched_set_cores(const char* prefix, uint64_t mask, int kernel, int* error) {
    const size_t length = strlen(prefix);
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    int changed = 0;
    for (int i = 0; i < count; i++) {
        const pthread_t thread = g_watched[i].thread.load();
        if (thread == pthread_t{} || strncmp(g_watched[i].name, prefix, length) != 0)
            continue;
        const int e = kernel ? kernelSetCores(g_watched[i].tid, mask) : scePthreadSetaffinity(thread, mask);
        if (e == 0)
            changed++;
        else if (error && !*error)
            *error = e;
    }
    return changed;
}

// Per-thread CPU time for the monitor: busy threads (CPU thread 0, video thread 1) read their own
// CPU clock now and then; the monitor divides the growth by wall time. Shows how close a thread
// is to its limit and whether something else shares its core (the sampler can't see that).
namespace {
constexpr clockid_t kThreadCpuClock = 14;  // FreeBSD CLOCK_THREAD_CPUTIME_ID
std::atomic<uint64_t> g_thread_cpu_ns[2];
}  // namespace

extern "C" void ps4_thread_cpu_sample(int slot) {
    timespec ts;
    if (slot < 0 || slot > 1 || clock_gettime(kThreadCpuClock, &ts) != 0)
        return;
    g_thread_cpu_ns[slot].store(static_cast<uint64_t>(ts.tv_sec) * 1000000000ull +
                                    static_cast<uint64_t>(ts.tv_nsec),
                                std::memory_order_relaxed);
}

// Wait-time counters for the monitor (ns): 0 CPU thread waiting for the GPU thread (FlushGpu),
// 1 GPU loop sleeping for lack of work, 2 video thread waiting for the Vulkan recording thread,
// 3 vkWaitForFences.
namespace {
std::atomic<long long> g_wait_ns[6];  // 4: video-thread pipeline compile ns, 5: their count
}  // namespace

extern "C" void ps4_wait_add(int slot, long long ns) {
    if (slot >= 0 && slot < 6 && ns > 0)
        g_wait_ns[slot].fetch_add(ns, std::memory_order_relaxed);
}

extern "C" long long ps4_wait_total(int slot) {
    return slot >= 0 && slot < 6 ? g_wait_ns[slot].load(std::memory_order_relaxed) : 0;
}

extern "C" double ps4_thread_cpu_seconds(int slot) {
    if (slot < 0 || slot > 1)
        return 0;
    return g_thread_cpu_ns[slot].load(std::memory_order_relaxed) / 1e9;
}

// The PS4 doesn't let a thread read another thread's CPU clock (pthread_getcpuclockid fails), so
// busy threads report their own: ps4_thread_cpu_tick() in their loops stores the thread's CPU
// time in its watched slot, at most every ~10 ms (rdtsc check; the clock read is a system call).
namespace {
// rpcs3: RPCS3's threads never call ps4_thread_cpu_tick, so the busy report was always empty. The
// report asks them instead: SIGUSR2 makes the signalled thread read its own CPU clock into its slot.
constexpr int kSigCpu = 31;  // SIGUSR2 (FreeBSD)
std::atomic<uint64_t> g_signal_cpu_ns[kMaxWatched];
std::atomic<int> g_signal_cpu_done[kMaxWatched];

void cpuHandler(int, siginfo_t*, void*) {
    const pthread_t self = pthread_self();
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    for (int i = 0; i < count; i++) {
        if (g_watched[i].thread.load(std::memory_order_relaxed) != self)
            continue;
        timespec ts;
        if (clock_gettime(kThreadCpuClock, &ts) == 0)
            g_signal_cpu_ns[i].store(static_cast<uint64_t>(ts.tv_sec) * 1000000000ull + ts.tv_nsec,
                                     std::memory_order_relaxed);
        g_signal_cpu_done[i].store(1, std::memory_order_release);
        return;
    }
}

void installCpuHandler() {
    static std::atomic<bool> installed{false};
    if (installed.exchange(true))
        return;
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    void (*handler)(int, siginfo_t*, void*) = cpuHandler;
    memcpy(&action, &handler, sizeof(handler));
    action.sa_flags = kSaSiginfo | kSaRestart;  // interrupted waits resume
    sigemptyset(&action.sa_mask);
    sigaction(kSigCpu, &action, nullptr);
}

// The CPU clocks of the watched threads that don't report their own: signal them all, then give
// them up to 20 ms to answer (a thread that doesn't is left out of this report)
void querySignalledCpu(int count, bool* asked) {
    installCpuHandler();
    for (int i = 0; i < count; i++) {
        asked[i] = false;
        if (g_watched_cpu_ns[i].load(std::memory_order_relaxed) != 0)
            continue;
        const pthread_t thread = g_watched[i].thread.load(std::memory_order_acquire);
        if (thread == pthread_t{})
            continue;  // exited (slot free)
        g_signal_cpu_done[i].store(0, std::memory_order_relaxed);
        asked[i] = pthread_kill(thread, kSigCpu) == 0;
    }
    const timespec pause = {0, 1000000};
    for (int w = 0; w < 20; w++) {
        bool all = true;
        for (int i = 0; i < count && all; i++)
            all = !asked[i] || g_signal_cpu_done[i].load(std::memory_order_acquire);
        if (all)
            break;
        nanosleep(&pause, nullptr);
    }
}
}  // namespace

extern "C" void ps4_thread_cpu_tick() {
    static thread_local int t_slot = -2;
    static thread_local uint64_t t_last = 0;
    const uint64_t now = __builtin_ia32_rdtsc();
    if (now - t_last < 16000000)  // ~10 ms at 1.6 GHz
        return;
    t_last = now;
    if (t_slot == -2) {
        t_slot = -1;
        const pthread_t self = pthread_self();
        for (int i = 0; i < std::min(g_watched_count.load(), kMaxWatched); i++) {
            if (g_watched[i].thread.load() == self)
                t_slot = i;
        }
    }
    timespec ts;
    if (t_slot >= 0 && clock_gettime(kThreadCpuClock, &ts) == 0) {
        g_watched_cpu_ns[t_slot].store(static_cast<uint64_t>(ts.tv_sec) * 1000000000ull + ts.tv_nsec,
                                       std::memory_order_relaxed);
    }
}

namespace {
// rpcs3 (v02.33): the last busy report, every thread at 1% or more, for the live hook
struct BusyEntry {
    char name[32];
    int percent;
};
BusyEntry g_busy[kMaxWatched];
int g_busy_count = 0;
uint64_t g_busy_time = 0;
std::atomic<bool> g_busy_lock{false};

void publishBusySnapshot(const int* percents, int count, uint64_t elapsed) {
    if (!elapsed)
        return;
    BusyEntry sorted[kMaxWatched];
    int n = 0;
    for (int i = 0; i < count; i++) {
        if (percents[i] < 1)
            continue;
        BusyEntry e;
        snprintf(e.name, sizeof(e.name), "%s", g_watched[i].name);
        e.percent = percents[i];
        int at = n++;
        while (at > 0 && sorted[at - 1].percent < e.percent) {
            sorted[at] = sorted[at - 1];
            at--;
        }
        sorted[at] = e;
    }
    timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    while (g_busy_lock.exchange(true, std::memory_order_acquire)) {
    }
    memcpy(g_busy, sorted, sizeof(BusyEntry) * n);
    g_busy_count = n;
    g_busy_time = static_cast<uint64_t>(now.tv_sec) * 1000000000ull + now.tv_nsec;
    g_busy_lock.store(false, std::memory_order_release);
}
}  // namespace

// How busy each watched thread was since the previous call: its self-reported CPU time
// (ps4_thread_cpu_tick), else its CPU clock read from here (pthread_getcpuclockid, where the
// system allows it). "name N%" for those at or above min_percent, busiest first, into `out`.
// One caller (the monitor); no allocations.
extern "C" void ps4_thread_busy_report(char* out, size_t size, int min_percent) {
    static uint64_t s_prev_cpu[kMaxWatched];
    static uint64_t s_prev_wall = 0;
    timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    const uint64_t wall = static_cast<uint64_t>(now.tv_sec) * 1000000000ull + now.tv_nsec;
    const uint64_t elapsed = s_prev_wall ? wall - s_prev_wall : 0;
    s_prev_wall = wall;
    int percents[kMaxWatched];
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    bool asked[kMaxWatched];
    querySignalledCpu(count, asked);
    static uint32_t s_prev_gen[kMaxWatched];
    for (int i = 0; i < count; i++) {
        percents[i] = -1;
        // a new thread in this slot: its first reading is the baseline
        if (const uint32_t gen = g_watched_gen[i].load(std::memory_order_acquire); gen != s_prev_gen[i]) {
            s_prev_gen[i] = gen;
            s_prev_cpu[i] = 0;
        }
        if (g_watched[i].thread.load(std::memory_order_acquire) == pthread_t{})
            continue;
        uint64_t ns = g_watched_cpu_ns[i].load(std::memory_order_relaxed);
        if (ns == 0 && asked[i] && g_signal_cpu_done[i].load(std::memory_order_acquire))
            ns = g_signal_cpu_ns[i].load(std::memory_order_relaxed);
        if (ns == 0) {
            clockid_t clock;
            timespec cpu;
            if (pthread_getcpuclockid(g_watched[i].thread.load(), &clock) != 0 ||
                clock_gettime(clock, &cpu) != 0)
                continue;
            ns = static_cast<uint64_t>(cpu.tv_sec) * 1000000000ull + cpu.tv_nsec;
        }
        if (elapsed && s_prev_cpu[i] && ns >= s_prev_cpu[i])
            percents[i] = static_cast<int>((ns - s_prev_cpu[i]) * 100 / elapsed);
        s_prev_cpu[i] = ns;
    }
    // rpcs3 (v02.33): every thread at 1% or more, for the live hook (ps4_thread_busy_snapshot)
    publishBusySnapshot(percents, count, elapsed);
    size_t length = 0;
    out[0] = 0;
    for (;;) {
        int best = -1;
        for (int i = 0; i < count; i++)
            if (percents[i] >= min_percent && (best < 0 || percents[i] > percents[best]))
                best = i;
        if (best < 0 || length + 40 >= size)
            break;
        length += snprintf(out + length, size - length, "%s%s %d%%", length ? ", " : "",
                           g_watched[best].name, percents[best]);
        percents[best] = -1;
    }
}

// rpcs3 (v02.33): the last busy report's threads (all at 1% or more, busiest first) as
// "name<TAB>percent" lines, and the report's age in seconds; 0 lines before the first report
extern "C" int ps4_thread_busy_snapshot(char* out, size_t size, double* age_seconds) {
    while (g_busy_lock.exchange(true, std::memory_order_acquire)) {
    }
    size_t length = 0;
    out[0] = 0;
    for (int i = 0; i < g_busy_count && length + 48 < size; i++)
        length += snprintf(out + length, size - length, "%s\t%d\n", g_busy[i].name, g_busy[i].percent);
    const int count = g_busy_count;
    const uint64_t at = g_busy_time;
    g_busy_lock.store(false, std::memory_order_release);
    timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    if (age_seconds)
        *age_seconds = at ? ((static_cast<uint64_t>(now.tv_sec) * 1000000000ull + now.tv_nsec) - at) / 1e9 : -1;
    return count;
}

// rpcs3 (v02.36): the app's threads right now - every thread is watched (the pthread_create wrap),
// up to kMaxWatched - for the performance overlay's thread count (no /proc here)
extern "C" int ps4_thread_count() {
    const int count = std::min(g_watched_count.load(std::memory_order_acquire), kMaxWatched);
    int live = 0;
    for (int i = 0; i < count; i++)
        if (g_watched[i].thread.load(std::memory_order_relaxed) != pthread_t{})
            live++;
    return live;
}

namespace {
// rpcs3 (v02.33): a sampler slot is freed when its thread ends (pthread key destructor) and taken by
// the next thread that registers - every PPU thread is sampled now, and games start and end many
pthread_key_t g_sample_key;
std::atomic<int> g_sample_key_state{0};  // 0 none, 1 creating, 2 ready
void unsampleThread(void* value) {
    const int i = static_cast<int>(reinterpret_cast<uintptr_t>(value)) - 1;
    if (i < 0 || i >= kMaxThreads)
        return;
    g_threads[i].thread.store(pthread_t{}, std::memory_order_release);
}
}  // namespace

extern "C" void ps4_sampler_register_thread(const char* name) {
    ps4_watch_thread(name);
    int state = 0;
    if (g_sample_key_state.compare_exchange_strong(state, 1)) {
        pthread_key_create(&g_sample_key, unsampleThread);
        g_sample_key_state.store(2, std::memory_order_release);
    }
    while (g_sample_key_state.load(std::memory_order_acquire) != 2)
        sched_yield();
    // a free slot (its thread ended) first, else a new one
    static std::atomic<bool> s_lock{false};
    while (s_lock.exchange(true, std::memory_order_acquire)) {
    }
    int index = -1;
    const int used = g_thread_count.load();
    for (int i = 0; i < used && index < 0; i++) {
        if (g_threads[i].thread.load(std::memory_order_acquire) == pthread_t{} && g_incl_owner.load() != &g_threads[i])
            index = i;
    }
    if (index < 0 && used < kMaxThreads)
        index = used;
    if (index < 0) {
        s_lock.store(false, std::memory_order_release);
        return;
    }
    // reserve it before letting go of the lock
    g_threads[index].thread.store(pthread_self(), std::memory_order_release);
    if (index == used)
        g_thread_count.store(index + 1, std::memory_order_release);
    s_lock.store(false, std::memory_order_release);
    pthread_setspecific(g_sample_key, reinterpret_cast<void*>(static_cast<uintptr_t>(index) + 1));
    g_threads[index].generation.fetch_add(1, std::memory_order_acq_rel);
    g_threads[index].ring_pos.store(0, std::memory_order_release);
    g_threads[index].name = name;
    void* stack_addr = nullptr;
    size_t stack_size = 0;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    if (pthread_attr_get_np(pthread_self(), &attr) == 0)
        pthread_attr_getstack(&attr, &stack_addr, &stack_size);
    pthread_attr_destroy(&attr);
    g_threads[index].stack_start = reinterpret_cast<uintptr_t>(stack_addr);
    g_threads[index].stack_end = stack_size ? reinterpret_cast<uintptr_t>(stack_addr) + stack_size : 0;
    // rpcs3: call chains (inclusive profile) for the graphics thread - the newest one (Big Picture's
    // RSX thread ends when a game starts; v02.32 kept chains of that idle one)
    if (strcmp(name, "rsx::thread") == 0)
        g_incl_owner.store(&g_threads[index]);
}

// rpcs3 (v02.33), for the live hook: slot `index`'s thread name and its latest samples (oldest
// first, at most `max`): raw instruction pointers, system-library ones tagged with bit 62. -1 past
// the last slot, 0 for a free slot.
extern "C" int ps4_sampler_ring(int index, const char** name, uint64_t* out, int max) {
    if (index < 0 || index >= g_thread_count.load(std::memory_order_acquire))
        return -1;
    ThreadSamples& t = g_threads[index];
    *name = t.name ? t.name : "?";
    if (t.thread.load(std::memory_order_acquire) == pthread_t{})
        return 0;
    const uint32_t end = t.ring_pos.load(std::memory_order_acquire);
    const uint32_t n = std::min<uint32_t>({end, kRing, static_cast<uint32_t>(std::max(max, 0))});
    for (uint32_t i = 0; i < n; i++)
        out[i] = t.ring[(end - n + i) % kRing];
    return static_cast<int>(n);
}

extern "C" int ps4_sampler_on() {
    return g_sampler_on.load(std::memory_order_relaxed) ? 1 : 0;
}

// rpcs3 (v02.94), for the hook's "profiler chains <thread>": which thread's samples keep their call chains
// (the "incl" and "fold" lines) - the first live one whose name contains `name`. Returns that thread's name,
// or nullptr when none matches (then nothing changes). The graphics thread has them from its start, and
// gets them back when a new one registers (a game's start).
extern "C" const char* ps4_sampler_chain_thread(const char* name) {
    const int used = g_thread_count.load(std::memory_order_acquire);
    for (int i = 0; i < used; i++) {
        ThreadSamples& t = g_threads[i];
        if (t.thread.load(std::memory_order_acquire) == pthread_t{} || !t.name || !strstr(t.name, name))
            continue;
        if (g_incl_owner.load() != &t) {
            g_incl_skip.store(true);
            g_incl_owner.store(&t);
        }
        return t.name;
    }
    return nullptr;
}

// the thread that has them now ("" while none)
extern "C" const char* ps4_sampler_chain_owner() {
    const ThreadSamples* t = g_incl_owner.load();
    return t && t->name ? t->name : "";
}

// .text's start (eboot addresses in the hook's replies are relative to it, like samples.log's)
extern "C" uintptr_t ps4_text_start() {
    return reinterpret_cast<uintptr_t>(__text_start);
}

extern "C" void ps4_sampler_start() {
    static std::atomic<bool> s_started{false};
    g_sampler_on.store(true);
    if (s_started.exchange(true))
        return;
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    void (*handler)(int, siginfo_t*, void*) = profHandler;
    memcpy(&action, &handler, sizeof(handler));  // the handler union's member names differ
    action.sa_flags = kSaSiginfo | kSaRestart;
    sigemptyset(&action.sa_mask);
    sigaction(kSigProf, &action, nullptr);

    pthread_t thread;
    if (pthread_create(&thread, nullptr, samplerThread, nullptr) == 0)
        ps4_boot_trace("sampler: started, writing /data/rpcs3/samples.log every 10 s");
}

// The menus' Profiler switch: starts the sampler the first time, then pauses / resumes it.
extern "C" void ps4_sampler_set_enabled(int on) {
    if (on)
        ps4_sampler_start();
    else if (g_sampler_on.exchange(false))
        ps4_boot_trace("sampler: paused");
}
