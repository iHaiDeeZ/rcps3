// PS4 runtime fixes, based on love-ps4 (src/common/ps4_heap.cpp and ps4.cpp), which runs on the
// test console:
//
// - The OpenOrbis libc creates its heap on the first malloc by mapping 2.5 GiB of system
//   flexible memory; that fails on retail consoles and malloc then crashes at address 0x38,
//   before main(). The malloc family is redirected here with the linker's --wrap
//   (toolchain/ps4-love-style.cmake).
// - The heap is dlmalloc (port/ps4_dlmalloc.c) over a block of memory mapped here. Sony's
//   sceLibcMspace (what love-ps4 uses) stopped returning memory in Dolphin's static
//   initialisation after ~800 small allocations; dlmalloc also checks for corruption and
//   foreign frees, which are logged with the caller.
// - libc++abi runs thread_local destructors through __cxa_thread_atexit_impl, which the PS4
//   libc lacks (and create-fself refuses unresolved imports).

#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>

#include <atomic>
#include <sys/types.h>

// Declared by hand: the toolchain headers give these the wrong (or no) prototypes.
extern "C" {
int32_t sceKernelDebugOutText(int32_t channel, const char* fmt, ...);
int32_t sceKernelAvailableFlexibleMemorySize(size_t* size);
int32_t sceKernelReserveVirtualRange(void** addr, size_t len, int32_t flags, size_t alignment);
int32_t sceKernelMunmap(void* addr, size_t len);
int32_t sceKernelMapNamedFlexibleMemory(void** addr, size_t len, int32_t prot, int32_t flags, const char* name);
int32_t sceKernelMapNamedSystemFlexibleMemory(void** addr, size_t len, int32_t prot, int32_t flags,
                                              const char* name);
size_t sceKernelGetDirectMemorySize(void);
int32_t sceKernelAllocateDirectMemory(off_t start, off_t end, size_t len, size_t align, int32_t type,
                                      off_t* physOut);
int32_t sceKernelMapDirectMemory(void** addr, size_t len, int32_t prot, int32_t flags, off_t phys,
                                 size_t align);
int32_t sceKernelReleaseDirectMemory(off_t start, size_t len);
int32_t sceKernelAvailableDirectMemorySize(off_t start, off_t end, size_t align, off_t* startOut, size_t* sizeOut);
struct SceKernelSwVersion {
    size_t size;
    char text[0x1C];
    uint32_t version;
};
int32_t sceKernelGetSystemSwVersion(SceKernelSwVersion* version);

// dlmalloc mspace API (port/ps4_dlmalloc.c).
typedef void* mspace;
mspace create_mspace_with_base(void* base, size_t capacity, int locked);
void* mspace_malloc(mspace msp, size_t bytes);
void mspace_free(mspace msp, void* mem);
void* mspace_calloc(mspace msp, size_t n_elements, size_t elem_size);
void* mspace_realloc(mspace msp, void* mem, size_t newsize);
void* mspace_memalign(mspace msp, size_t alignment, size_t bytes);
size_t mspace_usable_size(const void* mem);
size_t mspace_footprint(mspace msp);
size_t mspace_max_footprint(mspace msp);
void* memcpy(void* dst, const void* src, size_t n);

// port/ps4_crashlog.cpp (weak: a program may link without it).
__attribute__((weak)) void ps4_boot_trace(const char* stage);
int ps4_heap_ok(void* msp);  // port/ps4_dlmalloc.c
int ps4_mspace_lock_test(void* msp);  // 0: the mspace's lock can be taken (v02.68)
int ps4_mspace_lock_init(void* msp);  // makes its lock again; 0: made

extern char __text_start[];  // OpenOrbis link.x: start of .text (ELF address 0)
}

namespace {

const size_t MB = 1024 * 1024;
const size_t PAGE = 16 * 1024;
// Regular flexible memory left for Piglet (OpenGL ES) when the heap has to come from there.
const size_t RESERVE_FOR_SYSTEM = 320 * MB;
const int32_t PROT_CPU_RW = 0x3;
const int32_t MAP_FIXED_FLAG = 0x10;

mspace g_heap = nullptr;
const char* g_heapPool = "none";
uintptr_t g_heapBase = 0;
size_t g_heapSize = 0;

// sceKernelDebugOutText doesn't format its arguments; vsnprintf doesn't allocate.
__attribute__((format(printf, 1, 2))) void heapLog(const char* fmt, ...) {
    char line[256];
    va_list args;
    va_start(args, fmt);
    vsnprintf(line, sizeof(line), fmt, args);
    va_end(args);
    sceKernelDebugOutText(0, line);
    if (ps4_boot_trace)
        ps4_boot_trace(line);
}

unsigned long long elf(const void* address) {
    return static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(address) -
                                           reinterpret_cast<uintptr_t>(__text_start));
}

// Logs the code addresses on the current stack (no frame pointers in release builds).
// rpcs3 v02.67: the whole text (was its first 16 MiB: RPCS3's is ~120 MiB, so the callers that matter - LLVM, the
// RSX code, the syscalls - were never in an allocation failure's stack)
void logStack() {
    const uintptr_t base = reinterpret_cast<uintptr_t>(__text_start);
    const auto* stack = static_cast<const uintptr_t*>(__builtin_frame_address(0));
    int found = 0;
    for (int i = 0; i < 512 && found < 16; i++) {
        if (stack[i] >= base && stack[i] < base + 0x8000000) {
            heapLog("[rpcs3] heap:   stack elf 0x%llx\n", static_cast<unsigned long long>(stack[i] - base));
            found++;
        }
    }
}

mspace createMspace(const char* pool, void* base, size_t size) {
    mspace msp = create_mspace_with_base(base, size, 1);
    if (!msp) {
        heapLog("[rpcs3] heap: create_mspace_with_base on %zu MiB of %s failed\n", size / MB, pool);
        return nullptr;
    }
    void* test = mspace_malloc(msp, 4096);
    if (!test) {
        heapLog("[rpcs3] heap: %zu MiB of %s at %p: self-test allocation failed\n", size / MB, pool, base);
        return nullptr;
    }
    mspace_free(msp, test);
    g_heapPool = pool;
    g_heapBase = reinterpret_cast<uintptr_t>(base);
    g_heapSize = size;
    heapLog("[rpcs3] heap: dlmalloc on %zu MiB of %s at %p\n", size / MB, pool, base);
    return msp;
}

// The PS4 kernel library allocates its own objects (pthread attributes, ...) at 0x200000000,
// where a kernel-placed reservation of ours also lands; those allocations wiped the heap's
// control block. Ask for an address well above that instead.
void* reserveAwayFromKernel(size_t size) {
    const uintptr_t hints[] = {0x1000000000ull, 0x800000000ull, 0x600000000ull};
    for (uintptr_t hint : hints) {
        void* address = reinterpret_cast<void*>(hint);
        if (sceKernelReserveVirtualRange(&address, size, 0, PAGE) == 0) {
            if (reinterpret_cast<uintptr_t>(address) >= 0x400000000ull)
                return address;
            heapLog("[rpcs3] heap: reservation hint %p gave %p, trying another\n", reinterpret_cast<void*>(hint),
                    address);
        }
    }
    return nullptr;
}

mspace mapAndCreate(bool systemPool, size_t size) {
    // Reserve one extra page in front of the heap and leave it inaccessible: a stray write
    // just before the heap's control block then faults where it happens (see crash.log).
    void* guard = reserveAwayFromKernel(size + PAGE);
    if (!guard)
        return nullptr;
    void* base = static_cast<char*>(guard) + PAGE;
    int32_t ret = systemPool
                      ? sceKernelMapNamedSystemFlexibleMemory(&base, size, PROT_CPU_RW, MAP_FIXED_FLAG, "cemu heap")
                      : sceKernelMapNamedFlexibleMemory(&base, size, PROT_CPU_RW, MAP_FIXED_FLAG, "cemu heap");
    if (ret != 0) {
        heapLog("[rpcs3] heap: mapping %zu MiB of %s flexible memory failed (0x%x)\n", size / MB,
                systemPool ? "system" : "regular", ret);
        return nullptr;  // the leaked VA reservation doesn't matter in a 47-bit address space
    }
    return createMspace(systemPool ? "system flexible memory" : "flexible memory", base, size);
}

// rpcs3: the main heap in direct memory, mapped where the kernel library's objects aren't. The app's
// flexible memory is only ~720 MiB in all and the eboot's image takes ~200 MiB of it: with Crema's
// 512 MiB heap there (system pool) nothing was left - the first run stopped in static init with
// "FMEM 719.7/720.7" in the kernel log. Direct memory is the 4.5 GiB pool.
mspace createDirectHeapAway(size_t size) {
    off_t phys = 0;
    if (sceKernelAllocateDirectMemory(0, sceKernelGetDirectMemorySize(), size, 2 * MB, 0, &phys) != 0) {
        heapLog("[rpcs3] heap: %zu MiB of direct memory not available\n", size / MB);
        return nullptr;
    }
    void* guard = reserveAwayFromKernel(size + 2 * MB);
    if (!guard) {
        sceKernelReleaseDirectMemory(phys, size);
        return nullptr;
    }
    // 2 MiB aligned (large pages) after a guard gap in front of the control block
    void* base = reinterpret_cast<void*>((reinterpret_cast<uintptr_t>(guard) + 2 * MB) & ~(uintptr_t)(2 * MB - 1));
    if (base == guard)
        base = static_cast<char*>(guard) + 2 * MB;
    const int32_t ret = sceKernelMapDirectMemory(&base, size, PROT_CPU_RW, MAP_FIXED_FLAG, phys, 2 * MB);
    if (ret != 0) {
        heapLog("[rpcs3] heap: mapping %zu MiB of direct memory failed (0x%x)\n", size / MB, ret);
        sceKernelReleaseDirectMemory(phys, size);
        return nullptr;
    }
    return createMspace("direct memory", base, size);
}

// Last resort (PSChrome's heap): direct memory.
mspace createDirectHeap(size_t size) {
    off_t phys = 0;
    if (sceKernelAllocateDirectMemory(0, sceKernelGetDirectMemorySize(), size, 2 * MB, 0, &phys) != 0)
        return nullptr;
    void* base = nullptr;
    if (sceKernelMapDirectMemory(&base, size, PROT_CPU_RW, 0, phys, 2 * MB) != 0)
        return nullptr;
    return createMspace("direct memory", base, size);
}

mspace createHeap() {
    size_t available = 0;
    int32_t ret = sceKernelAvailableFlexibleMemorySize(&available);
    heapLog("[rpcs3] heap: flexible memory available %zu MiB (0x%x)\n", available / MB, ret);
    // Where does the kernel library put its own objects? (8 bytes reserved even if the
    // headers' pthread_mutexattr_t is the 4-byte musl one.)
    void* attr[2] = {nullptr, nullptr};
    if (pthread_mutexattr_init(reinterpret_cast<pthread_mutexattr_t*>(attr)) == 0) {
        heapLog("[rpcs3] heap: kernel pthread objects live around %p\n", attr[0]);
        pthread_mutexattr_destroy(reinterpret_cast<pthread_mutexattr_t*>(attr));
    }
    // rpcs3: direct memory first (see createDirectHeapAway)
    const size_t directFirst[] = {1024 * MB, 768 * MB, 512 * MB};
    for (size_t size : directFirst) {
        if (mspace msp = createDirectHeapAway(size))
            return msp;
    }
    // Preferred: the system flexible memory pool, leaving regular flexible memory to Piglet.
    // Not all of it: the kernel's own objects ("ScePthread internal memory") and the system libc
    // heap that Sony modules (Piglet's shader compiler) grow on demand come from the same pool.
    // With a 1 GiB heap, compiling Dolphin's larger shaders ran the system out of memory.
    const size_t systemSizes[] = {512 * MB, 384 * MB, 256 * MB, 192 * MB, 128 * MB};
    for (size_t size : systemSizes) {
        if (mspace msp = mapAndCreate(true, size))
            return msp;
    }
    size_t size = 0;
    if (ret == 0 && available > RESERVE_FOR_SYSTEM + 32 * MB)
        size = (available - RESERVE_FOR_SYSTEM) & ~(PAGE - 1);
    for (; size >= 32 * MB; size = (size / 2) & ~(PAGE - 1)) {
        if (mspace msp = mapAndCreate(false, size))
            return msp;
    }
    const size_t directSizes[] = {256 * MB, 128 * MB};
    for (size_t direct : directSizes) {
        if (mspace msp = createDirectHeap(direct))
            return msp;
    }
    heapLog("[rpcs3] heap: could not create a heap, out of memory\n");
    return nullptr;
}

bool g_creatingHeap = false;

inline mspace getHeap() {
    // The first allocation happens in a static constructor, before any threads exist. While the
    // heap is being created, nested allocations (if a kernel call allocates) just fail.
    if (g_heap == nullptr && !g_creatingHeap) {
        g_creatingHeap = true;
        g_heap = createHeap();
        g_creatingHeap = false;
    }
    return g_heap;
}

// Overflow heaps: direct memory, mapped when the main heap (and the ones before) can't serve a
// request. Spider-Man 2 fills most of the 512 MiB main heap; a save state then needed one 99 MiB
// block (148 MiB in Mario Kart: Double Dash!!), the allocation failed and the app crashed. Direct
// memory is a separate 4.5 GiB pool (the GPU's); with FOOTERS, free and realloc find these heaps
// from the chunk itself.
// rpcs3: up to four. LLVM compiling Feeding Frenzy 2's 312,000-block executable 7 ways at once
// filled the 1 GiB main heap and a 512 MiB overflow heap (v01.21) with over 1 GiB of direct memory
// still free. A new heap leaves DIRECT_RESERVE for the emulated PS3 (its memory, the RSX's).
// rpcs3: and given back. The first compile of Devil May Cry 4 made two overflow heaps that then sat
// mostly empty while the game itself ran out of direct memory (v01.24: "out of direct memory" 20
// minutes in, then a frozen exit). Each heap counts the bytes its live chunks hold; one that is
// empty for a while is unmapped and its direct memory released (ps4_heap_trim, every 5 s).
// Allocations and frees pin the heap they use, so it is never unmapped under them.
// rpcs3: 6 heaps, 192 MiB kept back: booting the PS3 system menu (vsh.self) compiles the whole
// firmware and one burst took two more heaps in 2 s, then the 384 MiB reserve stopped a fourth
// and LLVM aborted (v01.42). No game runs while the firmware compiles.
constexpr int MAX_OVERFLOW = 6;
constexpr size_t DIRECT_RESERVE = 192 * MB;
mspace g_overflow[MAX_OVERFLOW] = {};  // nullptr: slot free (never used, or released)
uintptr_t g_overflowBase[MAX_OVERFLOW] = {};
size_t g_overflowSize[MAX_OVERFLOW] = {};
off_t g_overflowPhys[MAX_OVERFLOW] = {};
std::atomic<int64_t> g_overflowInUse[MAX_OVERFLOW];
std::atomic<int> g_overflowPins[MAX_OVERFLOW];
std::atomic<bool> g_overflowClosing[MAX_OVERFLOW];
int g_overflowEmptyTicks[MAX_OVERFLOW] = {};
int g_overflowCount = 0;  // slots ever used (atomic accesses)
bool g_overflowExhausted = false;
std::atomic_flag g_overflowLock = ATOMIC_FLAG_INIT;
// rpcs3 v03.00: how many overflow heaps were ever mapped, into new slots and released ones alike. A thread that
// finds every heap full waits for g_overflowLock and must then know whether another thread mapped a heap in the
// meantime. It used to compare g_overflowCount - which only grows with a NEW slot. Once heaps had been released
// the next ones took their places, the count stayed, and every thread in the queue mapped a heap of its own:
// Dark Sector's first compile (v02.94) got heaps 2, 3 and 4 - 1,280 MiB - within 73 ms for three requests of
// 3 KB each, the fourth thread found no direct memory left for a fifth, its 3 KB failed with 1.2 GiB free in
// those heaps, and the app ended 16 minutes into the compile. (ASURA'S WRATH on v02.93 had mapped one heap too
// many the same way, 29 ms after the one before, and got away with it.)
std::atomic<uint32_t> g_overflowMapped{0};

// The overflow heap holding `p`, or -1
int overflowIndex(const void* p) {
    const uintptr_t address = reinterpret_cast<uintptr_t>(p);
    const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    for (int i = 0; i < count; i++) {
        const size_t size = __atomic_load_n(&g_overflowSize[i], __ATOMIC_ACQUIRE);
        if (size && address >= g_overflowBase[i] && address < g_overflowBase[i] + size)
            return i;
    }
    return -1;
}

// Pins the heap holding `p` (if an overflow heap) for an operation on that chunk; -1 if none
int pinChunk(const void* p) {
    const int i = overflowIndex(p);
    if (i >= 0)
        g_overflowPins[i].fetch_add(1, std::memory_order_acq_rel);
    return i;
}
void unpin(int i) {
    if (i >= 0)
        g_overflowPins[i].fetch_sub(1, std::memory_order_acq_rel);
}
// Live bytes of chunk `p` (pinned or just allocated) enter or leave its heap's count
void countChunk(int i, const void* p, int64_t sign) {
    if (i >= 0 && p)
        g_overflowInUse[i].fetch_add(sign * static_cast<int64_t>(mspace_usable_size(p)), std::memory_order_acq_rel);
}

// The operation in progress, for error reports (thread-local: allocations happen on any thread).
// initial-exec: the executable's own TLS, so access never goes through __tls_get_addr.
__attribute__((tls_model("initial-exec"))) thread_local const char* t_op = "?";
__attribute__((tls_model("initial-exec"))) thread_local const void* t_caller = nullptr;
// rpcs3 v02.67: who an allocation is for, in the overflow and failure lines (set when a thread names itself)
__attribute__((tls_model("initial-exec"))) thread_local char t_threadName[40] = "?";
// Bytes in use in all heaps (the threads add their changes in steps, accountChunk)
std::atomic<int64_t> g_heapInUse{0};

// rpcs3 v02.68: a new mspace serves an allocation before anyone relies on it. create_mspace_with_base ignores a
// failed lock creation (dlmalloc: "(void)INITIAL_LOCK"), and an mspace whose lock cannot be taken fails every
// allocation without a word. v02.66 on Devil May Cry 4: the main thread asked for 50 KB, the main heap was full,
// overflow heap 1 (512 MiB) was mapped for that very request - and could not serve it; with no direct memory for a
// second one the allocation failed and the emulator ended. Whatever broke that heap is caught here: the lock is
// tested and made again, and a heap that still fails is not used.
bool mspaceWorks(mspace msp, const char* what) {
    void* test = mspace_malloc(msp, 4096);
    for (int attempt = 0; !test && attempt < 3; attempt++) {
        const int locked = ps4_mspace_lock_test(msp);
        const int made = locked ? ps4_mspace_lock_init(msp) : 0;
        heapLog("[rpcs3] heap: %s: its first allocation failed (lock test %d, lock made again: %d)\n", what, locked,
                made);
        test = mspace_malloc(msp, 4096);
    }
    if (!test)
        return false;
    mspace_free(msp, test);
    return true;
}

// The largest block a heap can still give, found by trying (only on the overflow and failure paths)
size_t largestBlock(mspace m) {
    static const size_t sizes[] = {256 * MB, 128 * MB, 64 * MB, 32 * MB, 16 * MB, 8 * MB,   4 * MB,
                                   2 * MB,   MB,       256 * 1024, 64 * 1024, 16 * 1024, 4096};
    for (size_t s : sizes) {
        if (void* p = mspace_malloc(m, s)) {
            mspace_free(m, p);
            return s;
        }
    }
    return 0;
}

// What every heap holds and can still give, one line each
void logHeaps(const char* why) {
    heapLog("[rpcs3] heap: %s: main heap %zu MiB, largest block it can give %zu KiB; %lld MiB in use in all heaps\n", why,
            g_heapSize / MB, getHeap() ? largestBlock(getHeap()) / 1024 : 0,
            static_cast<long long>(g_heapInUse.load(std::memory_order_relaxed) >> 20));
    const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    for (int i = 0; i < count; i++) {
        const mspace msp = __atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE);
        if (!msp)
            continue;
        g_overflowPins[i].fetch_add(1, std::memory_order_acq_rel);
        const bool closing = g_overflowClosing[i].load(std::memory_order_acquire);
        heapLog("[rpcs3] heap:   overflow heap %d: %zu MiB, %lld MiB in use, largest block it can give %zu KiB%s\n", i + 1,
                g_overflowSize[i] / MB, static_cast<long long>(g_overflowInUse[i].load() >> 20),
                closing ? 0 : largestBlock(msp) / 1024, closing ? " (being released)" : "");
        g_overflowPins[i].fetch_sub(1, std::memory_order_acq_rel);
    }
}

// Maps one more overflow heap; false if none could be (no direct memory to spare, or all in use)
// `asked`: the request that needs it (v02.67: logged with its thread and caller - until then nothing said what
// had filled the heaps when Devil May Cry 4 ran out of them in a cutscene)
__attribute__((tls_model("initial-exec"))) thread_local bool t_addingOverflowHeap = false;

// rpcs3 v03.00: the last resort. Every heap is full and no overflow heap can be mapped: the allocation would fail
// now, and a failed allocation ends the app (LLVM aborts; operator new throws into code built without exceptions:
// "RPCS3 has abnormally terminated"). But other threads free memory all the time - a compile burst gives back
// within seconds what it took - and a heap can look full for a moment only, while another thread's report tries
// how large a block it still gives (largestBlock takes up to 256 MiB of it and puts it back). So instead of "no",
// the caller is told to try the overflow heaps again, 2 ms later, for up to 3 s; then it is "no" for a second (a
// thread whose requests keep failing must not wait before each of them). Not for a large block: code that tries
// a big buffer and settles for a smaller one (a sort's work space) has to hear "no" at once.
// It lives here, behind addOverflowHeap, because malloc and its siblings - and overflowAlloc, which the compiler
// folds into each of them before it counts their branches - must keep the control flow the build's profile was
// taken with (docs/pgo.md). A first version called a helper from overflowAlloc: that made it a function with two
// callers, it was no longer folded in, and all four lost their profile without a word in the build log.
constexpr int64_t kLastResortMs = 3000;
constexpr int64_t kLastResortRestMs = 1000;
constexpr size_t kLastResortLargest = 16 * 1024 * 1024;
__attribute__((tls_model("initial-exec"))) thread_local int64_t t_lastResortUntil = 0;
std::atomic<int> g_lastResorts{0};

bool waitForMemory(size_t asked) {
    if (asked > kLastResortLargest)
        return false;
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    const int64_t now = static_cast<int64_t>(ts.tv_sec) * 1000 + ts.tv_nsec / 1000000;
    if (t_lastResortUntil == 0 || now > t_lastResortUntil + kLastResortRestMs) {
        t_lastResortUntil = now + kLastResortMs;
        if (g_lastResorts.fetch_add(1, std::memory_order_relaxed) < 8)
            heapLog("[rpcs3] heap: no memory for %s of %zu bytes by '%s': trying the overflow heaps again for up to "
                    "%lld ms while other threads free some\n", t_op, asked, t_threadName,
                    static_cast<long long>(kLastResortMs));
    }
    if (now >= t_lastResortUntil)
        return false;
    const timespec pause{0, 2 * 1000 * 1000};
    nanosleep(&pause, nullptr);
    return true;
}

// `seen`: g_overflowMapped as the caller read it before it tried the heaps
bool addOverflowHeap(uint32_t seen, size_t asked) {
    // (an allocation made while this thread sets a heap up - by anything the system does under it - must not come
    // back here: the lock below is this thread's own)
    if (t_addingOverflowHeap)
        return false;
    while (g_overflowLock.test_and_set(std::memory_order_acquire))
        sched_yield();
    t_addingOverflowHeap = true;
    int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    int slot = -1;
    for (int i = 0; i < count && slot < 0; i++)
        if (!__atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE))
            slot = i;  // a released heap's place
    if (slot < 0 && count < MAX_OVERFLOW)
        slot = count;
    // another thread mapped one meanwhile (v03.00: in any slot - see g_overflowMapped): try that first
    bool added = g_overflowMapped.load(std::memory_order_acquire) != seen;
    if (!added && slot >= 0 && !g_overflowExhausted) {
        // v02.68: the first one 256 MiB (was 512 when it fitted): Devil May Cry 4 put 20 MiB in it, and the 512 left
        // the game ~200 MiB of direct memory for its own memory and the GPU's. A second one means a real burst
        // (compiling): 512 as before. Never smaller than twice the request.
        int mapped = 0;
        for (int i = 0; i < count; i++)
            mapped += __atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE) != nullptr;
        const size_t first[] = {256 * MB, 128 * MB, 384 * MB, 512 * MB};
        const size_t more[] = {512 * MB, 384 * MB, 256 * MB, 128 * MB};
        for (size_t size : (mapped == 0 && asked < 100 * MB ? first : more)) {
            if (size < asked * 2)
                continue;
            off_t largestStart = 0;
            size_t largest = 0;
            sceKernelAvailableDirectMemorySize(0, sceKernelGetDirectMemorySize(), 2 * MB, &largestStart, &largest);
            if (largest < size + DIRECT_RESERVE)
                continue;
            off_t phys = 0;
            if (sceKernelAllocateDirectMemory(0, sceKernelGetDirectMemorySize(), size, 2 * MB, 0, &phys) != 0)
                continue;
            // A hint well above 0x200000000, where the kernel library puts its own objects; 1 GiB apart
            void* base = reinterpret_cast<void*>(0x1800000000ull + static_cast<uint64_t>(slot) * 0x40000000ull);
            const int32_t ret = sceKernelMapDirectMemory(&base, size, PROT_CPU_RW, 0, phys, 2 * MB);
            if (ret != 0 || reinterpret_cast<uintptr_t>(base) < 0x400000000ull) {
                heapLog("[rpcs3] heap: overflow heap: mapping %zu MiB of direct memory failed (0x%x, %p)\n",
                        size / MB, ret, base);
                sceKernelReleaseDirectMemory(phys, size);
                continue;
            }
            mspace msp = create_mspace_with_base(base, size, 1);
            if (!msp || !mspaceWorks(msp, "new overflow heap")) {
                heapLog("[rpcs3] heap: overflow heap of %zu MiB at %p unusable, given back\n", size / MB, base);
                sceKernelMunmap(base, size);
                sceKernelReleaseDirectMemory(phys, size);
                continue;
            }
            g_overflowBase[slot] = reinterpret_cast<uintptr_t>(base);
            g_overflowPhys[slot] = phys;
            g_overflowInUse[slot].store(0);
            g_overflowEmptyTicks[slot] = 0;
            __atomic_store_n(&g_overflowSize[slot], size, __ATOMIC_RELEASE);
            __atomic_store_n(&g_overflow[slot], msp, __ATOMIC_RELEASE);
            if (slot == count)
                __atomic_store_n(&g_overflowCount, count + 1, __ATOMIC_RELEASE);
            g_overflowMapped.fetch_add(1, std::memory_order_release);
            heapLog("[rpcs3] heap: heaps full: overflow heap %d of %d, %zu MiB of direct memory at %p (largest "
                    "free direct block was %zu MiB)\n", slot + 1, MAX_OVERFLOW, size / MB, base, largest / MB);
            heapLog("[rpcs3] heap:   for %s of %zu bytes by '%s', caller elf 0x%llx; the main heap can still give a "
                    "%zu KiB block\n", t_op, asked, t_threadName, elf(t_caller), largestBlock(getHeap()) / 1024);
            added = true;
            break;
        }
        if (!added) {
            g_overflowExhausted = true;
            heapLog("[rpcs3] heap: heaps full and no direct memory to spare for another overflow heap\n");
            heapLog("[rpcs3] heap:   for %s of %zu bytes by '%s', caller elf 0x%llx\n", t_op, asked, t_threadName,
                    elf(t_caller));
            logHeaps("heaps");
        }
    }
    t_addingOverflowHeap = false;
    g_overflowLock.clear(std::memory_order_release);
    // v03.00: nothing could be mapped - the caller tries the heaps again for a while first (waitForMemory)
    return added || waitForMemory(asked);
}

// An allocation from the overflow heaps, adding one when they are all full
template <typename F>
void* overflowAlloc(F alloc, size_t asked) {
    for (;;) {
        // (read before the heaps are tried: a heap mapped from here on is one this pass may have missed)
        const uint32_t seen = g_overflowMapped.load(std::memory_order_acquire);
        const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
        for (int i = 0; i < count; i++) {
            if (g_overflowClosing[i].load(std::memory_order_acquire))
                continue;
            g_overflowPins[i].fetch_add(1, std::memory_order_acq_rel);
            void* p = nullptr;
            const mspace msp = __atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE);
            if (msp && !g_overflowClosing[i].load(std::memory_order_acquire)) {
                p = alloc(msp);
                countChunk(i, p, +1);
            }
            g_overflowPins[i].fetch_sub(1, std::memory_order_acq_rel);
            if (p)
                return p;
        }
        if (!addOverflowHeap(seen, asked))
            return nullptr;
    }
}

bool ownsPointer(const void* p) {
    const uintptr_t address = reinterpret_cast<uintptr_t>(p);
    if (address >= g_heapBase && address < g_heapBase + g_heapSize)
        return true;
    return overflowIndex(p) >= 0;
}

// rpcs3: bytes in use in all heaps, for the performance lines (a heap that keeps growing is a leak).
// Each thread collects its changes and adds them to the total once they pass 1 MiB either way, so
// the threads don't fight over one counter.
__attribute__((tls_model("initial-exec"))) thread_local int64_t t_heapDelta = 0;

// rpcs3: sampling heap profiler, to find what keeps growing (Devil May Cry 4 lost ~70 KiB of heap per
// short-lived thread, v01.26). About one allocation per 256 KiB allocated - and every larger one - is
// remembered with the code addresses on its stack (its "site") until it is freed; every minute the
// sites holding the most live memory go into boot-trace.log (symbolize like crash.log).
constexpr int64_t kSampleBytes = 256 * 1024;
constexpr int kSamplePcs = 8;
constexpr int kLiveSlots = 1 << 15;
constexpr int kMaxSites = 32768;  // was 2048, then 16384: both full long before a leak's sites appeared (DMC4)
constexpr int kSiteSlots = 65536;  // hash index into g_sites
constexpr int kSiteKeyPcs = 4;     // a site is its first 4 addresses (the deeper ones were often stale stack values)
constexpr uintptr_t kTombstone = 1;
struct LiveSample {
    std::atomic<uintptr_t> ptr;
    uint32_t site;
    uint32_t weight_kib;
};
struct Site {
    uint64_t pcs[kSamplePcs];
    std::atomic<int64_t> live_kib;
    std::atomic<uint32_t> samples;
};
LiveSample g_live[kLiveSlots];
Site g_sites[kMaxSites];
int g_siteIndex[kSiteSlots];  // site + 1, 0 = empty
int g_siteCount = 0;
std::atomic_flag g_siteLock = ATOMIC_FLAG_INIT;
__attribute__((tls_model("initial-exec"))) thread_local int64_t t_sampleCountdown = kSampleBytes;
__attribute__((tls_model("initial-exec"))) thread_local bool t_inSampler = false;
__attribute__((tls_model("initial-exec"))) thread_local uintptr_t t_stackEnd = 0;
__attribute__((tls_model("initial-exec"))) thread_local uintptr_t t_stackStart = 0;

// The end of this thread's stack: the scan below stops there. Reading 6 KiB past the frame crashed
// a thread that sat near the top of its stack (PPU Syscall Usage Thread, DMC4, v01.46).
uintptr_t stackEnd() {
    if (!t_stackEnd) {
        void* addr = nullptr;
        size_t size = 0;
        pthread_attr_t attr;
        pthread_attr_init(&attr);
        if (pthread_attr_get_np(pthread_self(), &attr) == 0)
            pthread_attr_getstack(&attr, &addr, &size);
        pthread_attr_destroy(&attr);
        // unknown: only the current page is surely mapped
        const uintptr_t frame = reinterpret_cast<uintptr_t>(__builtin_frame_address(0));
        t_stackStart = size ? reinterpret_cast<uintptr_t>(addr) : frame & ~static_cast<uintptr_t>(0xfff);
        t_stackEnd = size ? reinterpret_cast<uintptr_t>(addr) + size : (frame | 0xfff) + 1;
    }
    return t_stackEnd;
}

// How many words from `stack` up are inside this thread's stack, at most `limit`
int stackWords(const uintptr_t* stack, int limit) {
    const uintptr_t end = stackEnd(), from = reinterpret_cast<uintptr_t>(stack);
    if (end <= from)
        return 0;
    const uintptr_t words = (end - from) / sizeof(uintptr_t);
    return words < static_cast<uintptr_t>(limit) ? static_cast<int>(words) : limit;
}

// The same without asking the system (the crash handler must not call anything that locks or
// allocates): only when this thread's stack is already known and `stack` is inside it, else -1.
int stackWordsKnown(const uintptr_t* stack, int limit) {
    const uintptr_t from = reinterpret_cast<uintptr_t>(stack);
    if (!t_stackEnd || from < t_stackStart || from >= t_stackEnd)
        return -1;
    const uintptr_t words = (t_stackEnd - from) / sizeof(uintptr_t);
    return words < static_cast<uintptr_t>(limit) ? static_cast<int>(words) : limit;
}

uint32_t liveHash(uintptr_t p) {
    return static_cast<uint32_t>((p >> 4) * 0x9E3779B97F4A7C15ull >> 49) & (kLiveSlots - 1);
}

void recordSample(const void* p, uint32_t weight_kib) {
    // the code addresses on this stack, nearest first (no frame pointers: a scan, like logStack)
    uint64_t pcs[kSamplePcs] = {};
    const uintptr_t base = reinterpret_cast<uintptr_t>(__text_start);
    const auto* stack = static_cast<const uintptr_t*>(__builtin_frame_address(0));
    const int words = stackWords(stack, 768);
    int found = 0;
    for (int i = 0; i < words && found < kSamplePcs; i++)
        if (stack[i] >= base && stack[i] < base + 0x8000000)
            pcs[found++] = stack[i] - base;
    while (g_siteLock.test_and_set(std::memory_order_acquire))
        sched_yield();
    // the site: found through a hash of its addresses (a linear search of 16,384 sites per sample
    // was too slow)
    uint64_t hash = 0xcbf29ce484222325ull;
    for (int k = 0; k < kSiteKeyPcs; k++)
        hash = (hash ^ pcs[k]) * 0x100000001b3ull;
    int site = -1;
    for (uint32_t probe = 0, h = static_cast<uint32_t>(hash >> 40) & (kSiteSlots - 1); probe < kSiteSlots;
         probe++, h = (h + 1) & (kSiteSlots - 1)) {
        const int index = g_siteIndex[h] - 1;
        if (index < 0) {
            if (g_siteCount < kMaxSites) {
                site = g_siteCount++;
                memcpy(g_sites[site].pcs, pcs, sizeof(pcs));
                g_siteIndex[h] = site + 1;
            }
            break;
        }
        if (memcmp(g_sites[index].pcs, pcs, sizeof(pcs[0]) * kSiteKeyPcs) == 0) {
            site = index;
            break;
        }
    }
    g_siteLock.clear(std::memory_order_release);
    if (site < 0)
        return;
    const uintptr_t key = reinterpret_cast<uintptr_t>(p);
    for (uint32_t probe = 0, h = liveHash(key); probe < 16; probe++, h = (h + 1) & (kLiveSlots - 1)) {
        uintptr_t expected = g_live[h].ptr.load(std::memory_order_relaxed);
        if ((expected == 0 || expected == kTombstone) &&
            g_live[h].ptr.compare_exchange_strong(expected, key, std::memory_order_acq_rel)) {
            g_live[h].site = static_cast<uint32_t>(site);
            g_live[h].weight_kib = weight_kib;
            g_sites[site].live_kib.fetch_add(weight_kib, std::memory_order_relaxed);
            g_sites[site].samples.fetch_add(1, std::memory_order_relaxed);
            return;
        }
    }
}

void forgetSample(const void* p) {
    const uintptr_t key = reinterpret_cast<uintptr_t>(p);
    for (uint32_t probe = 0, h = liveHash(key); probe < 16; probe++, h = (h + 1) & (kLiveSlots - 1)) {
        const uintptr_t value = g_live[h].ptr.load(std::memory_order_acquire);
        if (value == 0)
            return;
        if (value == key) {
            const uint32_t site = g_live[h].site, weight = g_live[h].weight_kib;
            uintptr_t expected = key;
            if (g_live[h].ptr.compare_exchange_strong(expected, kTombstone, std::memory_order_acq_rel))
                g_sites[site].live_kib.fetch_sub(weight, std::memory_order_relaxed);
            return;
        }
    }
}

void sampleChunk(const void* p, size_t size, int64_t sign) {
    if (t_inSampler)
        return;
    t_inSampler = true;
    if (sign < 0) {
        forgetSample(p);
    } else if (static_cast<int64_t>(size) >= kSampleBytes) {
        recordSample(p, static_cast<uint32_t>(size >> 10));
    } else if ((t_sampleCountdown -= static_cast<int64_t>(size)) <= 0) {
        t_sampleCountdown += kSampleBytes;
        recordSample(p, static_cast<uint32_t>(kSampleBytes >> 10));
    }
    t_inSampler = false;
}

// rpcs3 (v02.51): how often watched threads allocate, and from where (hook "allocs"). The RSX thread spent ~2% of
// its time in malloc in Tekken 6 fights (v02.48 profile) with its callers hidden from the profiler (operator new keeps
// no frame pointer). While on, every allocation of a watched thread (ps4_alloc_watch_thread: the RSX thread) is
// counted, and every 8th counts for the first code addresses on its stack (a scan, like the heap profiler's samples).
std::atomic<bool> g_allocWatch{false};
__attribute__((tls_model("initial-exec"))) thread_local bool t_allocWatched = false;
__attribute__((tls_model("initial-exec"))) thread_local uint32_t t_allocTick = 0;
std::atomic<uint64_t> g_allocCalls{0};
std::atomic<uint64_t> g_allocBytes{0};
std::atomic<uint64_t> g_allocSinceUs{0};
constexpr int kAllocBuckets = 1024;
constexpr int kAllocPcs = 6;
constexpr int kAllocKeyPcs = 5;
struct AllocBucket {
    std::atomic<uint64_t> key;  // 0 = empty
    uint64_t pcs[kAllocPcs];
    std::atomic<uint32_t> count;
};
AllocBucket g_allocBuckets[kAllocBuckets];

uint64_t monotonicUs() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec) * 1000000 + static_cast<uint64_t>(ts.tv_nsec) / 1000;
}

__attribute__((noinline)) void allocWatchSample(size_t size) {
    g_allocCalls.fetch_add(1, std::memory_order_relaxed);
    g_allocBytes.fetch_add(size, std::memory_order_relaxed);
    if ((++t_allocTick & 7) != 0 || t_inSampler)
        return;
    uint64_t pcs[kAllocPcs] = {};
    const uintptr_t base = reinterpret_cast<uintptr_t>(__text_start);
    const auto* stack = static_cast<const uintptr_t*>(__builtin_frame_address(0));
    const int words = stackWords(stack, 512);
    int found = 0;
    for (int i = 0; i < words && found < kAllocPcs; i++)
        if (stack[i] >= base && stack[i] < base + 0x8000000)
            pcs[found++] = stack[i] - base;
    uint64_t key = 0xcbf29ce484222325ull;
    for (int k = 0; k < kAllocKeyPcs; k++)
        key = (key ^ pcs[k]) * 0x100000001b3ull;
    key |= 1;
    for (uint32_t probe = 0, h = static_cast<uint32_t>(key >> 40) & (kAllocBuckets - 1); probe < 64;
         probe++, h = (h + 1) & (kAllocBuckets - 1)) {
        AllocBucket& b = g_allocBuckets[h];
        uint64_t cur = b.key.load(std::memory_order_acquire);
        if (cur == 0 && b.key.compare_exchange_strong(cur, key, std::memory_order_acq_rel)) {
            memcpy(b.pcs, pcs, sizeof(pcs));
            b.count.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        if (cur == key) {
            b.count.fetch_add(1, std::memory_order_relaxed);
            return;
        }
    }
}

inline void allocWatch(size_t size) {
    if (t_allocWatched && g_allocWatch.load(std::memory_order_relaxed)) [[unlikely]]
        allocWatchSample(size);
}

// Every minute: the sites holding the most sampled live memory
void reportHeapProfile() {
    int order[8];
    int n = 0;
    const int count = __atomic_load_n(&g_siteCount, __ATOMIC_ACQUIRE);
    int64_t total = 0;
    for (int i = 0; i < count; i++)
        total += g_sites[i].live_kib.load(std::memory_order_relaxed);
    heapLog("[rpcs3] heap profile: %lld MiB live in sampled allocations, %d sites, heap total %lld MiB\n",
            static_cast<long long>(total >> 10), count,
            static_cast<long long>(g_heapInUse.load(std::memory_order_relaxed) >> 20));
    for (int i = 0; i < count; i++) {
        const int64_t live = g_sites[i].live_kib.load(std::memory_order_relaxed);
        if (live < 4096)
            continue;  // under ~4 MiB
        int pos = n < 8 ? n++ : 8;
        while (pos > 0 && g_sites[order[pos - 1]].live_kib.load(std::memory_order_relaxed) < live) {
            if (pos < 8)
                order[pos] = order[pos - 1];
            pos--;
        }
        if (pos < 8)
            order[pos] = i;
    }
    for (int k = 0; k < n; k++) {
        const Site& s = g_sites[order[k]];
        heapLog("[rpcs3] heap profile: %lld MiB live (%u samples) at elf 0x%llx 0x%llx 0x%llx 0x%llx 0x%llx 0x%llx 0x%llx "
                "0x%llx\n",
                static_cast<long long>(s.live_kib.load() >> 10), s.samples.load(),
                static_cast<unsigned long long>(s.pcs[0]), static_cast<unsigned long long>(s.pcs[1]),
                static_cast<unsigned long long>(s.pcs[2]), static_cast<unsigned long long>(s.pcs[3]),
                static_cast<unsigned long long>(s.pcs[4]), static_cast<unsigned long long>(s.pcs[5]),
                static_cast<unsigned long long>(s.pcs[6]), static_cast<unsigned long long>(s.pcs[7]));
    }
}

// A thread's last, unreported change goes into the total when it ends. Without this the total drifted
// upwards by up to 1 MiB per ended thread (frees of other threads' memory, never reported) - with
// Devil May Cry 4's thousands of short-lived threads it read ~1 GiB while far less was in use.
pthread_key_t g_heapDeltaKey;
std::atomic<int> g_heapDeltaKeyState{0};  // 0 none, 1 creating, 2 ready
__attribute__((tls_model("initial-exec"))) thread_local bool t_heapDeltaRegistered = false;
// Set once the exit flush has run: frees made after it (later thread-exit destructors) go straight
// into the total. Kept in the delta they were lost, and the total climbed ~0.5 MiB/s in DMC4's
// gameplay (hundreds of short-lived sound stream threads) while sampled memory stayed flat (v01.47).
__attribute__((tls_model("initial-exec"))) thread_local bool t_heapDeltaFlushed = false;

void flushHeapDelta(void*) {
    g_heapInUse.fetch_add(t_heapDelta, std::memory_order_relaxed);
    t_heapDelta = 0;
    t_heapDeltaFlushed = true;
}

void registerHeapDelta() {
    t_heapDeltaRegistered = true;  // first: pthread_setspecific may allocate (and come back here)
    int state = 0;
    if (g_heapDeltaKeyState.compare_exchange_strong(state, 1)) {
        pthread_key_create(&g_heapDeltaKey, flushHeapDelta);
        g_heapDeltaKeyState.store(2, std::memory_order_release);
    }
    if (g_heapDeltaKeyState.load(std::memory_order_acquire) == 2)
        pthread_setspecific(g_heapDeltaKey, reinterpret_cast<void*>(1));
}

void accountChunk(const void* p, int64_t sign) {
    if (!p)
        return;
    if (!t_heapDeltaRegistered && !g_creatingHeap)
        registerHeapDelta();
    const size_t usable = mspace_usable_size(p);
    sampleChunk(p, usable, sign);
    t_heapDelta += sign * static_cast<int64_t>(usable);
    if (t_heapDeltaFlushed || t_heapDelta > static_cast<int64_t>(MB) || t_heapDelta < -static_cast<int64_t>(MB)) {
        g_heapInUse.fetch_add(t_heapDelta, std::memory_order_relaxed);
        t_heapDelta = 0;
    }
}

// Frees a chunk of any heap (FOOTERS finds its heap), keeping the overflow heaps' counts
void freeChunk(void* ptr) {
    accountChunk(ptr, -1);
    const int i = pinChunk(ptr);
    countChunk(i, ptr, -1);
    mspace_free(getHeap(), ptr);
    unpin(i);
}

// Releases the overflow heaps that held nothing at the last two checks (10 s)
void trimOverflowHeaps() {
    const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    for (int i = 0; i < count; i++) {
        if (!__atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE))
            continue;
        if (g_overflowInUse[i].load(std::memory_order_acquire) > 0) {
            g_overflowEmptyTicks[i] = 0;
            continue;
        }
        if (++g_overflowEmptyTicks[i] < 2)
            continue;
        while (g_overflowLock.test_and_set(std::memory_order_acquire))
            sched_yield();
        g_overflowClosing[i].store(true, std::memory_order_seq_cst);
        while (g_overflowPins[i].load(std::memory_order_acquire) != 0)
            sched_yield();
        if (g_overflowInUse[i].load(std::memory_order_acquire) == 0) {
            const size_t size = g_overflowSize[i];
            __atomic_store_n(&g_overflow[i], static_cast<mspace>(nullptr), __ATOMIC_RELEASE);
            __atomic_store_n(&g_overflowSize[i], static_cast<size_t>(0), __ATOMIC_RELEASE);
            sceKernelMunmap(reinterpret_cast<void*>(g_overflowBase[i]), size);
            sceKernelReleaseDirectMemory(g_overflowPhys[i], size);
            g_overflowExhausted = false;
            heapLog("[rpcs3] heap: overflow heap %d empty: its %zu MiB of direct memory given back\n", i + 1,
                    size / MB);
        }
        g_overflowEmptyTicks[i] = 0;
        g_overflowClosing[i].store(false, std::memory_order_release);
        g_overflowLock.clear(std::memory_order_release);
    }
}

int g_errors = 0;

// Per-thread arenas. One locked heap made Dolphin's busy threads (CPU, video, Vulkan submission,
// shader compilers) contend: dlmalloc's spin lock then yields to the kernel, and in Ultimate
// Spider-Man the video thread spent ~9% (likely more) of its time there. Each of those threads
// gets a private dlmalloc arena carved out of the main heap; with FOOTERS every chunk records
// its arena, so free/realloc from any thread return memory to the right one. A full arena falls
// back to the main heap.
constexpr size_t ARENA_SIZE = 10 * MB;
// rpcs3 v02.64: 24 (was 20). Tekken 6's boot took all 20 before the game's threads existed (RSX.W1-7, RSX Worker
// 1-6, the RSX/audio threads, the main thread); the SPURS kernels got the six the RSX Workers gave back, one
// kernel and every later thread shared the main heap - and with the pad thread listed below one more would have
constexpr int MAX_ARENAS = 24;
__attribute__((tls_model("initial-exec"))) thread_local mspace t_arena = nullptr;
std::atomic<int> g_arenaCount{0};
// Arenas of threads that have exited, for the next busy thread (the audio thread is recreated
// every time the in-game menu closes, the shader compilers when their count changes): without
// reuse each restart took a fresh 8 MiB until MAX_ARENAS ran out.
mspace g_freeArenas[MAX_ARENAS];
int g_freeArenaCount = 0;

// rpcs3: LLVM's compiler threads (PPU modules, SPU functions) allocate far more than anything else:
// 10 MiB filled at once and they were back on the one locked heap, 7 cores waiting on each other
// (the PS3 firmware took ~40 min to compile). Bigger arenas, with their own free list (the
// module compilers are a new thread per module).
constexpr size_t BIG_ARENA_SIZE = 32 * MB;
constexpr int MAX_BIG_ARENAS = 10;
mspace g_bigArenas[MAX_BIG_ARENAS];
std::atomic<int> g_bigArenaCount{0};
mspace g_freeBigArenas[MAX_BIG_ARENAS];
int g_freeBigArenaCount = 0;

bool isBigArena(const void* arena) {
    const int loaded = g_bigArenaCount.load(std::memory_order_acquire);
    const int count = loaded < MAX_BIG_ARENAS ? loaded : MAX_BIG_ARENAS;
    for (int i = 0; i < count; i++)
        if (g_bigArenas[i] == arena)
            return true;
    return false;
}

// rpcs3 v02.68: the compiler arenas' room for everyone, once their threads are gone. They are carved out of the main
// heap for the boot's LLVM threads (SPU functions, PPU modules) and then sit idle for the whole game: Devil May Cry 4
// had 7 of them, 224 MiB, while the main heap - 1 GiB, with the 24 thread arenas in it too - could not give a 4 KiB
// block from its first screen on (hook "heap"), and every load mapped an overflow heap of direct memory for a few
// MiB. A request the main heap can't serve now goes to an idle compiler arena first (any thread may allocate in an
// mspace; FOOTERS returns the chunk to it). One a new compiler thread takes over is simply fuller.
std::atomic<bool> g_bigArenaIdle[MAX_BIG_ARENAS];

void setBigArenaIdle(const void* arena, bool idle) {
    const int loaded = g_bigArenaCount.load(std::memory_order_acquire);
    const int count = loaded < MAX_BIG_ARENAS ? loaded : MAX_BIG_ARENAS;
    for (int i = 0; i < count; i++)
        if (g_bigArenas[i] == arena)
            g_bigArenaIdle[i].store(idle, std::memory_order_release);
}

template <typename F>
void* spareAlloc(F alloc) {
    const int loaded = g_bigArenaCount.load(std::memory_order_acquire);
    const int count = loaded < MAX_BIG_ARENAS ? loaded : MAX_BIG_ARENAS;
    for (int i = 0; i < count; i++) {
        if (!g_bigArenaIdle[i].load(std::memory_order_acquire))
            continue;
        if (void* p = alloc(g_bigArenas[i]))
            return p;
    }
    return nullptr;
}
std::atomic_flag g_freeArenaLock = ATOMIC_FLAG_INIT;
pthread_key_t g_arenaKey;
std::atomic<bool> g_arenaKeyReady{false};

void lockFreeArenas() {
    while (g_freeArenaLock.test_and_set(std::memory_order_acquire))
        sched_yield();
}
void unlockFreeArenas() { g_freeArenaLock.clear(std::memory_order_release); }

// Thread exit (pthread key destructor): its arena goes back on the free list. Chunks other
// threads still hold stay valid - FOOTERS returns them to this arena when freed.
void releaseArena(void* arena) {
    if (!arena)
        return;
    lockFreeArenas();
    if (isBigArena(arena)) {
        if (g_freeBigArenaCount < MAX_BIG_ARENAS)
            g_freeBigArenas[g_freeBigArenaCount++] = static_cast<mspace>(arena);
        setBigArenaIdle(arena, true);
    } else if (g_freeArenaCount < MAX_ARENAS) {
        g_freeArenas[g_freeArenaCount++] = static_cast<mspace>(arena);
    }
    unlockFreeArenas();
}

// Checks the heap's control block before every operation; the first time it is found
// overwritten, logs when (operation number, current and previous caller) and what it now holds.
// (per thread: shared counters written by every allocation made the cores fight over one cache
// line, Crema 1.50 and before)
__attribute__((tls_model("initial-exec"))) thread_local unsigned long long g_ops = 0;
__attribute__((tls_model("initial-exec"))) thread_local const char* g_prevOp = "none";
__attribute__((tls_model("initial-exec"))) thread_local const void* g_prevCaller = nullptr;
bool g_heapBroken = false;

void checkHeap(const char* op, const void* caller) {
    g_ops++;
    if (g_heap && !g_heapBroken && !ps4_heap_ok(g_heap)) {
        g_heapBroken = true;
        heapLog("[rpcs3] heap: CONTROL BLOCK OVERWRITTEN, noticed at operation #%llu (%s from elf 0x%llx); "
                "previous operation %s from elf 0x%llx\n",
                g_ops, op, elf(caller), g_prevOp, elf(g_prevCaller));
        const auto* words = reinterpret_cast<const unsigned long long*>(g_heapBase);
        for (int i = 0; i < 16; i += 4)
            heapLog("[rpcs3] heap:   +0x%02x: %016llx %016llx %016llx %016llx\n", i * 8, words[i], words[i + 1],
                    words[i + 2], words[i + 3]);
        logStack();
    }
    g_prevOp = op;
    g_prevCaller = caller;
}

// rpcs3 v02.67: with the thread, what every heap can still give and (the first time) the sites holding the most
// live memory - the request that fails is rarely the one that used the memory up
void reportFailure(const char* what, size_t size) {
    const int n = g_errors++;
    if (n < 8) {
        heapLog("[rpcs3] heap: %s(%zu) failed in '%s', caller elf 0x%llx\n", what, size, t_threadName, elf(t_caller));
        logStack();
        logHeaps("failure");
        if (n == 0)
            reportHeapProfile();
    }
}

struct ThreadDtor {
    void (*dtor)(void*);
    void* obj;
    ThreadDtor* next;
};
pthread_key_t g_threadDtorKey;
pthread_once_t g_threadDtorOnce = PTHREAD_ONCE_INIT;

void runThreadDtors(void* p) {
    auto* head = static_cast<ThreadDtor*>(p);
    while (head) {
        ThreadDtor* next = head->next;
        head->dtor(head->obj);
        free(head);
        head = next;
    }
}

void createThreadDtorKey() { pthread_key_create(&g_threadDtorKey, runThreadDtors); }

}  // namespace

extern "C" {

// The stack bound of the sampler above for the port's other scans of a stack for code addresses
// (ps4_crashlog.cpp: the open() records, ps4_trace_callers, the crash report): how many words
// from `from` up are inside the calling thread's stack, at most `limit`. (v02.94: those scans
// read on without it - see scanWords there.) It never asks the system, so it can be called from
// the crash handler and before the heap is up: -1 when the thread's stack is not known yet (every
// thread asks when it starts, startOnAppCores; the main thread at its first sampled allocation)
// or `from` is not inside it.
int ps4_stack_words_known(const void* from, int limit) {
    return stackWordsKnown(static_cast<const uintptr_t*>(from), limit);
}

// dlmalloc found a corrupted heap (corruption = 1) or was asked to free/realloc something it
// didn't allocate (corruption = 0).
void ps4_heap_error(void* msp, void* chunk, int corruption) {
    heapLog("[rpcs3] heap: %s during %s from elf 0x%llx (chunk %p)\n",
            corruption ? "CORRUPTION DETECTED" : "invalid pointer", t_op, elf(t_caller), chunk);
    logStack();
    if (corruption)
        abort();
}

void* __wrap_malloc(size_t size) {
    allocWatch(size);
    t_op = "malloc";
    t_caller = __builtin_return_address(0);
    checkHeap(t_op, t_caller);
    void* p = t_arena ? mspace_malloc(t_arena, size) : nullptr;
    if (!p)
        p = mspace_malloc(getHeap(), size);
    if (!p)
        p = spareAlloc([&](mspace m) { return mspace_malloc(m, size); });
    if (!p)
        p = overflowAlloc([&](mspace m) { return mspace_malloc(m, size); }, size);
    if (!p)
        reportFailure("malloc", size);
    accountChunk(p, +1);
    return p;
}

void __wrap_free(void* ptr) {
    if (!ptr)
        return;
    t_op = "free";
    t_caller = __builtin_return_address(0);
    checkHeap(t_op, t_caller);
    if (!ownsPointer(ptr)) {
        if (g_errors++ < 8) {
            heapLog("[rpcs3] heap: free(%p) of memory not from this heap, caller elf 0x%llx (ignored)\n", ptr,
                    elf(t_caller));
            logStack();
        }
        return;
    }
    freeChunk(ptr);
}

void* __wrap_calloc(size_t nelem, size_t size) {
    allocWatch(nelem * size);
    t_op = "calloc";
    t_caller = __builtin_return_address(0);
    checkHeap(t_op, t_caller);
    void* p = t_arena ? mspace_calloc(t_arena, nelem, size) : nullptr;
    if (!p)
        p = mspace_calloc(getHeap(), nelem, size);
    if (!p)
        p = spareAlloc([&](mspace m) { return mspace_calloc(m, nelem, size); });
    if (!p)
        p = overflowAlloc([&](mspace m) { return mspace_calloc(m, nelem, size); }, nelem * size);
    if (!p)
        reportFailure("calloc", nelem * size);
    accountChunk(p, +1);
    return p;
}

void* __wrap_realloc(void* ptr, size_t size) {
    allocWatch(size);
    t_op = "realloc";
    t_caller = __builtin_return_address(0);
    checkHeap(t_op, t_caller);
    if (ptr && !ownsPointer(ptr)) {
        heapLog("[rpcs3] heap: realloc(%p) of memory not from this heap, caller elf 0x%llx\n", ptr,
                elf(t_caller));
        logStack();
        return nullptr;
    }
    if (ptr && size == 0) {
        freeChunk(ptr);
        return nullptr;
    }
    // With FOOTERS this grows the chunk inside the arena it came from (the mspace argument is
    // only used for new allocations); when that arena is full, move it to this thread's.
    // (dlmalloc keeps a reallocated chunk in its own heap: an overflow heap's count moves with it)
    void* p = nullptr;
    if (ptr) {
        const int i = pinChunk(ptr);
        accountChunk(ptr, -1);
        countChunk(i, ptr, -1);
        p = mspace_realloc(getHeap(), ptr, size);
        countChunk(i, p ? p : ptr, +1);
        accountChunk(p ? p : ptr, +1);
        unpin(i);
    }
    if (!p) {
        p = t_arena ? mspace_malloc(t_arena, size) : nullptr;
        if (!p)
            p = mspace_malloc(getHeap(), size);
        if (!p)
            p = spareAlloc([&](mspace m) { return mspace_malloc(m, size); });
        if (!p)
            p = overflowAlloc([&](mspace m) { return mspace_malloc(m, size); }, size);
        if (p)
            accountChunk(p, +1);
        if (p && ptr) {
            const size_t old_size = mspace_usable_size(ptr);
            memcpy(p, ptr, old_size < size ? old_size : size);
            freeChunk(ptr);
        }
    }
    if (!p)
        reportFailure("realloc", size);
    return p;
}

void* __wrap_memalign(size_t alignment, size_t size) {
    allocWatch(size);
    t_op = "memalign";
    t_caller = __builtin_return_address(0);
    checkHeap(t_op, t_caller);
    void* p = t_arena ? mspace_memalign(t_arena, alignment, size) : nullptr;
    if (!p)
        p = mspace_memalign(getHeap(), alignment, size);
    if (!p)
        p = spareAlloc([&](mspace m) { return mspace_memalign(m, alignment, size); });
    if (!p)
        p = overflowAlloc([&](mspace m) { return mspace_memalign(m, alignment, size); }, size);
    if (!p)
        reportFailure("memalign", size);
    accountChunk(p, +1);
    return p;
}

// Gives the calling thread a private arena if it is one of the emulator's busy threads (called
// when a thread names itself: SetThreadName -> ps4_watch_thread). Crema's (Cemu's) names: until
// 1.51 only DolphinPS4's were listed, so every Cemu thread shared the one locked heap and the
// recompiler (allocation heavy) took seconds per function.
void ps4_heap_private_arena(const char* name) {
    static const char* const busy[] = {"PPCRecompiler", "OSSched[core=0]", "OSSched[core=1]", "OSSched[core=2]",
                                       "LatteThread", "compilePl", "vkShaderComp", "plCacheCompiler",
                                       "vkDriverPlCache", "fileCache", "PS4AudioOut", "H264Decoder"};
    if (name)
        snprintf(t_threadName, sizeof(t_threadName), "%s", name);
    if (t_arena || !name || !getHeap())
        return;
    // rpcs3: RPCS3's busy threads, by name prefix (PPU[0x...] Thread (...), SPU[0x...] ...)
    // v02.64: "Pad Thread" - every poll (1 ms) builds a 24-entry std::unordered_map and frees it again, ~60 heap calls
    // through the locked main heap: 7% of a core at priority 600, above the emulation (hook "stacks": 22 of 30 samples
    // in malloc/free)
    static const char* const busyPrefixes[] = {"PPU[", "SPU[", "rsx::", "RSX", "cellAudio", "VK ", "PPU Worker",
                                               "SPU Worker", "Shader", "PS4AudioOut", "Pad Thread"};
    // rpcs3: LLVM compiler threads (PPUW.<n>.<m>: one per PPU module; SPRX Worker: firmware modules;
    // SPUW.<n> / SPU Worker <n>: SPU functions) get the big arenas
    static const char* const compilerPrefixes[] = {"PPUW.", "SPRX Worker", "SPUW.", "SPU Worker", "PPU Worker"};
    bool wanted = false;
    bool compiler = false;
    for (const char* b : busy)
        wanted |= strcmp(name, b) == 0;
    for (const char* p : busyPrefixes)
        wanted |= strncmp(name, p, strlen(p)) == 0;
    for (const char* p : compilerPrefixes)
        compiler |= strncmp(name, p, strlen(p)) == 0;
    if (!wanted && !compiler)
        return;
    if (!g_arenaKeyReady.load(std::memory_order_acquire)) {
        static std::atomic_flag s_creating = ATOMIC_FLAG_INIT;
        if (!s_creating.test_and_set()) {
            pthread_key_create(&g_arenaKey, releaseArena);
            g_arenaKeyReady.store(true, std::memory_order_release);
        }
        while (!g_arenaKeyReady.load(std::memory_order_acquire))
            sched_yield();
    }
    if (compiler) {
        // An exited compiler's arena first (quietly: a new thread per PPU module), else a new one
        // while there are fewer than MAX_BIG_ARENAS; past that, a normal arena
        lockFreeArenas();
        if (g_freeBigArenaCount > 0) {
            t_arena = g_freeBigArenas[--g_freeBigArenaCount];
            setBigArenaIdle(t_arena, false);
        }
        unlockFreeArenas();
        if (!t_arena) {
            const int index = g_bigArenaCount.load(std::memory_order_acquire);
            void* block = index < MAX_BIG_ARENAS ? mspace_malloc(getHeap(), BIG_ARENA_SIZE) : nullptr;
            // (main heap only: an arena never leaves its heap, so one in an overflow heap would keep
            // that heap from ever being given back)
            if (block) {
                lockFreeArenas();
                const int slot = g_bigArenaCount.load(std::memory_order_relaxed);
                if (slot < MAX_BIG_ARENAS) {
                    t_arena = create_mspace_with_base(block, BIG_ARENA_SIZE, 1);
                    if (t_arena && !mspaceWorks(t_arena, "new compiler arena"))
                        t_arena = nullptr;
                    if (t_arena) {
                        g_bigArenas[slot] = t_arena;
                        g_bigArenaCount.store(slot + 1, std::memory_order_release);
                    }
                }
                unlockFreeArenas();
                if (!t_arena)
                    mspace_free(getHeap(), block);
                else
                    heapLog("[rpcs3] heap: compiler arena %d of %d (%zu MiB) for '%s'\n", slot + 1, MAX_BIG_ARENAS,
                            BIG_ARENA_SIZE / MB, name);
            }
        }
        if (t_arena) {
            pthread_setspecific(g_arenaKey, t_arena);
            return;
        }
    }
    // An exited thread's arena first.
    lockFreeArenas();
    if (g_freeArenaCount > 0)
        t_arena = g_freeArenas[--g_freeArenaCount];
    unlockFreeArenas();
    if (t_arena) {
        pthread_setspecific(g_arenaKey, t_arena);
        heapLog("[rpcs3] heap: reused arena for '%s'\n", name);
        return;
    }
    if (g_arenaCount.fetch_add(1) >= MAX_ARENAS)
        return;
    void* block = mspace_malloc(getHeap(), ARENA_SIZE);
    if (!block)
        return;
    t_arena = create_mspace_with_base(block, ARENA_SIZE, 1);
    if (t_arena && !mspaceWorks(t_arena, "new thread arena")) {
        t_arena = nullptr;
        mspace_free(getHeap(), block);
    }
    if (t_arena)
        pthread_setspecific(g_arenaKey, t_arena);
    heapLog("[rpcs3] heap: private %zu MiB arena for '%s'%s\n", ARENA_SIZE / MB, name,
            t_arena ? "" : " FAILED");
}

// posix_memalign and aligned_alloc in libc.a are built on __memalign.
void* __wrap___memalign(size_t alignment, size_t size) { return __wrap_memalign(alignment, size); }

// System libc malloc replacement (port/ps4_crt1.S, _sceLibcMallocReplace): the system libc
// forwards every malloc of the process here - Sony's system modules too (Piglet, its shader
// compiler) - instead of serving it from its own ~12.7 MiB heap, which they exhausted.
// rpcs3: called every 5 s (rpcs3/ps4/ps4_main.cpp, the performance monitor): overflow heaps empty
// for 10 s give their direct memory back
void ps4_heap_trim(void) {
    trimOverflowHeaps();
    static int s_calls = 0;
    if (++s_calls % 12 == 0)  // every minute
        reportHeapProfile();
}

// MiB in use in all heaps (within ~1 MiB per thread) and the overflow heaps mapped now
size_t ps4_heap_in_use_mib(int* overflowHeaps) {
    int mapped = 0;
    const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    for (int i = 0; i < count; i++)
        mapped += __atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE) != nullptr;
    if (overflowHeaps)
        *overflowHeaps = mapped;
    const int64_t bytes = g_heapInUse.load(std::memory_order_relaxed);
    return bytes > 0 ? static_cast<size_t>(bytes) / MB : 0;
}

// rpcs3 (v02.67, hook "heap"): what every heap holds and can still give right now, the arenas handed out and the
// direct memory left - what the 5 s perf line can't show (its one number, bytes in use, said 608 MiB of 1024 when
// the main heap could no longer give 50 KB: the per-thread arenas are carved out of it too)
int ps4_heap_status(char* out, size_t size) {
    off_t start = 0;
    size_t largest = 0;
    sceKernelAvailableDirectMemorySize(0, sceKernelGetDirectMemorySize(), 2 * MB, &start, &largest);
    int n = snprintf(out, size,
                     "main heap %zu MiB: largest block it can give %zu KiB | %lld MiB in use in all heaps | largest free "
                     "direct block %zu MiB\n",
                     g_heapSize / MB, getHeap() ? largestBlock(getHeap()) / 1024 : 0,
                     static_cast<long long>(g_heapInUse.load(std::memory_order_relaxed) >> 20), largest / MB);
    const int count = __atomic_load_n(&g_overflowCount, __ATOMIC_ACQUIRE);
    for (int i = 0; i < count && n > 0 && static_cast<size_t>(n) < size; i++) {
        const mspace msp = __atomic_load_n(&g_overflow[i], __ATOMIC_ACQUIRE);
        if (!msp)
            continue;
        g_overflowPins[i].fetch_add(1, std::memory_order_acq_rel);
        const bool closing = g_overflowClosing[i].load(std::memory_order_acquire);
        n += snprintf(out + n, size - n, "overflow heap %d: %zu MiB, %lld MiB in use, largest block it can give %zu KiB\n",
                      i + 1, g_overflowSize[i] / MB, static_cast<long long>(g_overflowInUse[i].load() >> 20),
                      closing ? 0 : largestBlock(msp) / 1024);
        g_overflowPins[i].fetch_sub(1, std::memory_order_acq_rel);
    }
    if (n > 0 && static_cast<size_t>(n) < size) {
        lockFreeArenas();
        const int freeArenas = g_freeArenaCount, freeBig = g_freeBigArenaCount;
        unlockFreeArenas();
        const int arenas = g_arenaCount.load(std::memory_order_relaxed);
        const int big = g_bigArenaCount.load(std::memory_order_relaxed);
        n += snprintf(out + n, size - n,
                      "arenas (carved out of the main heap): %d of %zu MiB (%d without a thread), %d compiler arenas of "
                      "%zu MiB (%d without a thread)\n",
                      arenas < MAX_ARENAS ? arenas : MAX_ARENAS, ARENA_SIZE / MB, freeArenas, big, BIG_ARENA_SIZE / MB,
                      freeBig);
        // what the idle compiler arenas can still give (v02.68: they serve what the main heap can't)
        size_t room = 0;
        int idle = 0;
        for (int i = 0; i < (big < MAX_BIG_ARENAS ? big : MAX_BIG_ARENAS); i++) {
            if (!g_bigArenaIdle[i].load(std::memory_order_acquire))
                continue;
            idle++;
            const size_t block = largestBlock(g_bigArenas[i]);
            room = block > room ? block : room;
        }
        if (n > 0 && static_cast<size_t>(n) < size)
            n += snprintf(out + n, size - n, "idle compiler arenas: %d, the largest block one can give %zu KiB\n", idle,
                          room / 1024);
    }
    return n;
}

// rpcs3 (v02.51): the allocation watch (hook "allocs") - the calling thread's allocations are watched from now on
void ps4_alloc_watch_thread(void) { t_allocWatched = true; }

// On (counts and sites cleared) or off
void ps4_alloc_watch(int on) {
    if (on) {
        g_allocWatch.store(false, std::memory_order_relaxed);
        for (auto& b : g_allocBuckets) {
            b.count.store(0, std::memory_order_relaxed);
            memset(b.pcs, 0, sizeof(b.pcs));
            b.key.store(0, std::memory_order_release);
        }
        g_allocCalls.store(0, std::memory_order_relaxed);
        g_allocBytes.store(0, std::memory_order_relaxed);
        g_allocSinceUs.store(monotonicUs(), std::memory_order_relaxed);
    }
    g_allocWatch.store(on != 0, std::memory_order_release);
}

// What was counted since "on": calls and bytes per second, then the `top` sites with the most sampled calls
// ("<calls/s> <code addresses relative to .text, nearest first>", the first one usually in the allocator itself)
int ps4_alloc_report(char* out, size_t size, int top) {
    const double secs = (monotonicUs() - g_allocSinceUs.load(std::memory_order_relaxed)) / 1e6;
    const uint64_t calls = g_allocCalls.load(std::memory_order_relaxed);
    int len = snprintf(out, size, "allocs %s: %llu allocations (%.0f/s), %.1f KiB/s on watched threads in %.1f s; sites (1 in 8 sampled, scaled):\n",
                       g_allocWatch.load() ? "on" : "off", static_cast<unsigned long long>(calls),
                       secs > 0 ? calls / secs : 0.0, secs > 0 ? g_allocBytes.load() / 1024.0 / secs : 0.0, secs);
    if (top > 64)
        top = 64;
    int order[64];
    int n = 0;
    for (int i = 0; i < kAllocBuckets; i++) {
        const uint32_t c = g_allocBuckets[i].count.load(std::memory_order_relaxed);
        if (!c)
            continue;
        int pos = n < top ? n++ : top;
        while (pos > 0 && g_allocBuckets[order[pos - 1]].count.load(std::memory_order_relaxed) < c) {
            if (pos < top)
                order[pos] = order[pos - 1];
            pos--;
        }
        if (pos < top)
            order[pos] = i;
    }
    for (int k = 0; k < n && len > 0 && static_cast<size_t>(len) < size; k++) {
        const AllocBucket& b = g_allocBuckets[order[k]];
        len += snprintf(out + len, size - len, "%.0f 0x%llx 0x%llx 0x%llx 0x%llx 0x%llx 0x%llx\n",
                        secs > 0 ? b.count.load() * 8 / secs : 0.0, static_cast<unsigned long long>(b.pcs[0]),
                        static_cast<unsigned long long>(b.pcs[1]), static_cast<unsigned long long>(b.pcs[2]),
                        static_cast<unsigned long long>(b.pcs[3]), static_cast<unsigned long long>(b.pcs[4]),
                        static_cast<unsigned long long>(b.pcs[5]));
    }
    return len;
}

int ps4_replace_malloc_init(void) {
    getHeap();
    return 0;
}
int ps4_replace_malloc_finalize(void) { return 0; }
void* ps4_replace_malloc(size_t size) { return __wrap_malloc(size); }
void ps4_replace_free(void* ptr) { __wrap_free(ptr); }
void* ps4_replace_calloc(size_t nelem, size_t size) { return __wrap_calloc(nelem, size); }
void* ps4_replace_realloc(void* ptr, size_t size) { return __wrap_realloc(ptr, size); }
void* ps4_replace_memalign(size_t boundary, size_t size) { return __wrap_memalign(boundary, size); }
void* ps4_replace_reallocalign(void* ptr, size_t size, size_t boundary) {
    if (!ptr)
        return __wrap_memalign(boundary, size);
    if (size == 0) {
        __wrap_free(ptr);
        return nullptr;
    }
    void* p = __wrap_memalign(boundary, size);
    if (!p)
        return nullptr;
    const size_t old_size = mspace_usable_size(ptr);
    memcpy(p, ptr, old_size < size ? old_size : size);
    __wrap_free(ptr);
    return p;
}
int ps4_replace_posix_memalign(void** out, size_t boundary, size_t size) {
    void* p = __wrap_memalign(boundary, size);
    if (!p)
        return 12;  // ENOMEM
    *out = p;
    return 0;
}
// SceLibcMallocManagedSize: u16 size, u16 version, u32 reserved, then 4 sizes. Report the heap.
struct MallocManagedSize {
    uint16_t size;
    uint16_t version;
    uint32_t reserved;
    size_t max_system_size, current_system_size, max_inuse_size, current_inuse_size;
};
int ps4_replace_malloc_stats(void* out) {
    auto* stats = static_cast<MallocManagedSize*>(out);
    if (!stats)
        return 0x80020016;  // EINVAL
    const size_t footprint = mspace_footprint(getHeap());
    stats->max_system_size = mspace_max_footprint(getHeap());
    stats->current_system_size = footprint;
    stats->max_inuse_size = footprint;
    stats->current_inuse_size = footprint;
    return 0;
}
int ps4_replace_malloc_stats_fast(void* out) { return ps4_replace_malloc_stats(out); }
size_t ps4_replace_malloc_usable_size(void* ptr) { return ptr ? mspace_usable_size(ptr) : 0; }

// Large anonymous mmaps (--wrap=mmap): Dolphin's JIT code buffers, DSP ARAM, FIFO, ... would
// otherwise come out of the regular flexible memory pool (255 MiB), which Piglet (OpenGL ES)
// needs for all GPU memory - it ran out of it entirely. Take them from the system flexible pool
// (like the heap) instead; fall back to a normal mmap if that fails (e.g. for executable memory).
// Port switches, set by the app before emulation starts (DolphinPS4 ps4.ini).
int ps4_jit_in_system_pool = 1;           // executable mappings from the system pool too
unsigned long long ps4_fault_count = 0;   // fastmem faults seen by Dolphin's handler

void* __real_mmap(void* addr, size_t len, int prot, int flags, int fd, off_t offset);

// Executable memory (the recompiler's code blocks). On GoldHEN 12.00/13.52 consoles system
// flexible memory mapped RWX runs code; on a firmware 11.00 console that mapping succeeded but its
// pages did not execute: every game crashed at its first recompiled block (SIGSEGV code 2 with rip
// = the block). So each source is tried once with a one-instruction function (ret) before it
// serves executable mappings; a fault there is caught and the next source is tried.
namespace {

enum ExecSource { kExecSystemPool, kExecRegular, kExecDirect, kExecNone };
const char* const kExecSourceNames[] = {"system flexible memory", "regular flexible memory", "direct memory",
                                        "nothing"};
constexpr int kSigBusFreeBsd = 10, kSigSegvFreeBsd = 11, kSaSiginfoFreeBsd = 0x40;
constexpr int kMcontextOffset = 0x40, kRipIndex = 20, kRspIndex = 23;  // as port/ps4_crashlog.cpp
const int32_t PROT_CPU_RWX = 0x7;

volatile uintptr_t g_probeCode = 0;
volatile int g_probeFaulted = 0;
struct sigaction g_oldSegv, g_oldBus;

void execProbeHandler(int, siginfo_t*, void* context) {
    auto* regs = reinterpret_cast<uint64_t*>(static_cast<char*>(context) + kMcontextOffset);
    if (g_probeCode && regs[kRipIndex] == g_probeCode) {
        // as if the ret ran: back to the caller
        regs[kRipIndex] = *reinterpret_cast<const uint64_t*>(regs[kRspIndex]);
        regs[kRspIndex] += 8;
        g_probeFaulted = 1;
        return;
    }
    // another fault: the previous handlers get it when the instruction runs again
    sigaction(kSigSegvFreeBsd, &g_oldSegv, nullptr);
    sigaction(kSigBusFreeBsd, &g_oldBus, nullptr);
}

// Whether code placed at `code` (mapped RWX) runs.
bool runsCode(void* code) {
    static_cast<volatile uint8_t*>(code)[0] = 0xC3;  // ret
    struct sigaction action;
    memset(&action, 0, sizeof(action));
    void (*handler)(int, siginfo_t*, void*) = execProbeHandler;
    memcpy(&action, &handler, sizeof(handler));  // the handler union is the first member
    action.sa_flags = kSaSiginfoFreeBsd;
    sigemptyset(&action.sa_mask);
    g_probeFaulted = 0;
    g_probeCode = reinterpret_cast<uintptr_t>(code);
    sigaction(kSigSegvFreeBsd, &action, &g_oldSegv);
    sigaction(kSigBusFreeBsd, &action, &g_oldBus);
    void (*volatile function)() = reinterpret_cast<void (*)()>(code);
    function();
    sigaction(kSigSegvFreeBsd, &g_oldSegv, nullptr);
    sigaction(kSigBusFreeBsd, &g_oldBus, nullptr);
    g_probeCode = 0;
    return !g_probeFaulted;
}

void* mapSystemPoolExecutable(size_t size) {
    void* base = reserveAwayFromKernel(size);
    if (!base)
        return nullptr;
    const int32_t ret = sceKernelMapNamedSystemFlexibleMemory(&base, size, PROT_CPU_RWX, MAP_FIXED_FLAG, "cemu code");
    if (ret != 0) {
        heapLog("[rpcs3] mmap: %zu KiB of executable system flexible memory not possible (0x%x)\n", size / 1024,
                ret);
        sceKernelMunmap(base, size);
        return nullptr;
    }
    return base;
}

// Direct memory isn't given back by munmap: code blocks are kept for the whole run anyway.
void* mapDirectExecutable(size_t size, off_t* physOut = nullptr) {
    off_t phys = 0;
    int32_t ret = sceKernelAllocateDirectMemory(0, sceKernelGetDirectMemorySize(), size, PAGE, 0, &phys);
    if (ret != 0) {
        heapLog("[rpcs3] mmap: %zu KiB of direct memory not available (0x%x)\n", size / 1024, ret);
        return nullptr;
    }
    void* base = reserveAwayFromKernel(size);
    ret = base ? sceKernelMapDirectMemory(&base, size, PROT_CPU_RWX, MAP_FIXED_FLAG, phys, PAGE) : -1;
    if (ret != 0) {
        heapLog("[rpcs3] mmap: %zu KiB of executable direct memory not possible (0x%x)\n", size / 1024, ret);
        if (base)
            sceKernelMunmap(base, size);
        sceKernelReleaseDirectMemory(phys, size);
        return nullptr;
    }
    if (physOut)
        *physOut = phys;
    return base;
}

ExecSource chooseExecSource() {
    SceKernelSwVersion version;
    memset(&version, 0, sizeof(version));
    version.size = sizeof(version);
    if (sceKernelGetSystemSwVersion(&version) == 0) {
        version.text[sizeof(version.text) - 1] = 0;
        heapLog("[rpcs3] firmware %s (0x%08x)\n", version.text, version.version);
    }
    if (ps4_jit_in_system_pool) {
        void* code = mapSystemPoolExecutable(PAGE);
        if (code) {
            const bool ok = runsCode(code);
            sceKernelMunmap(code, PAGE);
            heapLog("[rpcs3] executable memory: system flexible memory %s\n", ok ? "runs code" : "does not run code");
            if (ok)
                return kExecSystemPool;
        }
    }
    void* code = __real_mmap(nullptr, PAGE, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (code != MAP_FAILED) {
        const bool ok = runsCode(code);
        munmap(code, PAGE);
        heapLog("[rpcs3] executable memory: regular flexible memory %s\n", ok ? "runs code" : "does not run code");
        if (ok)
            return kExecRegular;
    } else {
        heapLog("[rpcs3] executable memory: regular flexible memory cannot be mapped RWX\n");
    }
    off_t phys = 0;
    code = mapDirectExecutable(PAGE, &phys);
    if (code) {
        const bool ok = runsCode(code);
        sceKernelMunmap(code, PAGE);
        sceKernelReleaseDirectMemory(phys, PAGE);
        heapLog("[rpcs3] executable memory: direct memory %s\n", ok ? "runs code" : "does not run code");
        if (ok)
            return kExecDirect;
    }
    heapLog("[rpcs3] executable memory: NONE runs code - this console's jailbreak does not let homebrew run "
            "generated code; games will crash\n");
    return kExecNone;
}

// The program's own image (eboot.bin's segments). TTT2 crashed with the program's code no longer
// executable (fetch faults inside pad_thread and lv2_obj, v01.56): something unmapped or protected
// part of it. Every munmap/mprotect is checked against it; a call that overlaps is refused and
// logged with its caller (--wrap in toolchain/ps4-love-style.cmake).
struct ImageSegment {
    void* address;
    uint32_t size;
    int32_t prot;
};
struct ImageModuleInfo {
    size_t size;
    char name[256];
    ImageSegment segments[4];
    uint32_t segment_count;
    uint8_t fingerprint[20];
};
extern "C" int32_t sceKernelGetModuleList(int32_t* handles, size_t count, size_t* available);
extern "C" int32_t sceKernelGetModuleInfo(int32_t handle, ImageModuleInfo* info);

std::atomic<uintptr_t> g_imageLo{0}, g_imageHi{0};

void findImage() {
    uintptr_t lo = ~uintptr_t{0}, hi = 0;
    int32_t handles[256];
    size_t count = 0;
    if (sceKernelGetModuleList(handles, 256, &count) == 0) {
        for (size_t m = 0; m < count && m < 256; m++) {
            ImageModuleInfo info;
            memset(&info, 0, sizeof(info));
            info.size = sizeof(info);
            if (sceKernelGetModuleInfo(handles[m], &info) != 0 || strcmp(info.name, "eboot.bin") != 0)
                continue;
            for (uint32_t g = 0; g < info.segment_count && g < 4; g++) {
                const uintptr_t a = reinterpret_cast<uintptr_t>(info.segments[g].address);
                lo = a < lo ? a : lo;
                hi = a + info.segments[g].size > hi ? a + info.segments[g].size : hi;
            }
        }
    }
    if (hi == 0) {  // not listed: .text and the next 192 MiB
        lo = reinterpret_cast<uintptr_t>(__text_start);
        hi = lo + 0xC000000;
    }
    g_imageHi.store(hi, std::memory_order_relaxed);
    g_imageLo.store(lo, std::memory_order_release);
}

bool hitsImage(const void* address, size_t length, const char* what, int prot) {
    if (!g_imageLo.load(std::memory_order_acquire))
        findImage();
    const uintptr_t start = reinterpret_cast<uintptr_t>(address);
    const uintptr_t lo = g_imageLo.load(std::memory_order_relaxed), hi = g_imageHi.load(std::memory_order_relaxed);
    if (!(start < hi && start + length > lo))
        return false;
    static std::atomic<int> s_reports{0};
    if (s_reports.fetch_add(1) < 16) {
        heapLog("[rpcs3] GUARD: %s(%p, 0x%zx, prot %d) overlaps the program image [%#llx, %#llx) - refused\n", what,
                address, length, prot, static_cast<unsigned long long>(lo), static_cast<unsigned long long>(hi));
        logStack();
    }
    return true;
}

}  // namespace

extern "C" int __real_munmap(void* addr, size_t len);
extern "C" int __wrap_munmap(void* addr, size_t len) {
    if (hitsImage(addr, len, "munmap", -1))
        return -1;
    return __real_munmap(addr, len);
}

extern "C" int __real_mprotect(void* addr, size_t len, int prot);
extern "C" int __wrap_mprotect(void* addr, size_t len, int prot) {
    if (hitsImage(addr, len, "mprotect", prot))
        return -1;
    return __real_mprotect(addr, len, prot);
}

extern "C" int32_t __real_sceKernelMunmap(void* addr, size_t len);
extern "C" int32_t __wrap_sceKernelMunmap(void* addr, size_t len) {
    if (hitsImage(addr, len, "sceKernelMunmap", -1))
        return static_cast<int32_t>(0x80020016);  // EINVAL
    return __real_sceKernelMunmap(addr, len);
}

extern "C" int32_t __real_sceKernelMprotect(const void* addr, size_t len, int prot);
extern "C" int32_t __wrap_sceKernelMprotect(const void* addr, size_t len, int prot) {
    if (hitsImage(addr, len, "sceKernelMprotect", prot))
        return static_cast<int32_t>(0x80020016);
    return __real_sceKernelMprotect(addr, len, prot);
}

extern "C" int32_t __real_sceKernelMtypeprotect(const void* addr, size_t len, int type, int prot);
extern "C" int32_t __wrap_sceKernelMtypeprotect(const void* addr, size_t len, int type, int prot) {
    if (hitsImage(addr, len, "sceKernelMtypeprotect", prot))
        return static_cast<int32_t>(0x80020016);
    return __real_sceKernelMtypeprotect(addr, len, type, prot);
}

void* __wrap_mmap(void* addr, size_t len, int prot, int flags, int fd, off_t offset) {
    const bool anonymous = fd == -1 && (flags & MAP_ANON) && !(flags & MAP_FIXED);
    if (anonymous && (prot & PROT_EXEC)) {
        static const ExecSource source = chooseExecSource();
        const size_t size = (len + PAGE - 1) & ~(PAGE - 1);
        void* base = nullptr;
        if (source == kExecSystemPool)
            base = mapSystemPoolExecutable(size);
        else if (source == kExecDirect)
            base = mapDirectExecutable(size);
        if (base) {
            heapLog("[rpcs3] mmap: %zu KiB prot %d from %s at %p, caller elf 0x%llx\n", size / 1024, prot,
                    kExecSourceNames[source], base, elf(__builtin_return_address(0)));
            return base;
        }
        void* result = __real_mmap(addr, len, prot, flags, fd, offset);
        heapLog("[rpcs3] mmap: %zu KiB prot %d from regular flexible memory = %p, caller elf 0x%llx\n", len / 1024,
                prot, result, elf(__builtin_return_address(0)));
        return result;
    }
    if (anonymous && len >= MB) {
        const size_t size = (len + PAGE - 1) & ~(PAGE - 1);
        void* base = reserveAwayFromKernel(size);
        if (base) {
            const int32_t ret = sceKernelMapNamedSystemFlexibleMemory(&base, size, prot & 0x7, MAP_FIXED_FLAG,
                                                                      "cemu mmap");
            if (ret == 0) {
                heapLog("[rpcs3] mmap: %zu KiB prot %d from system flexible memory at %p, caller elf 0x%llx\n",
                        size / 1024, prot, base, elf(__builtin_return_address(0)));
                return base;
            }
            heapLog("[rpcs3] mmap: %zu KiB prot %d not possible from system flexible memory (0x%x)\n",
                    size / 1024, prot, ret);
            sceKernelMunmap(base, size);
        }
    }
    void* result = __real_mmap(addr, len, prot, flags, fd, offset);
    if (anonymous && len >= MB) {
        size_t available = 0;
        sceKernelAvailableFlexibleMemorySize(&available);
        heapLog("[rpcs3] mmap: %zu KiB prot %d from regular flexible memory = %p, caller elf 0x%llx, "
                "%zu MiB flexible left\n",
                len / 1024, prot, result, elf(__builtin_return_address(0)), available / MB);
    }
    return result;
}

// clock_gettime for every caller (--wrap): CLOCK_MONOTONIC from the CPU's time stamp counter.
// The kernel's clock_gettime is a system call (FreeBSD 9 has no user-space time page), and
// Dolphin reads the monotonic clock thousands of times a second on both emulation threads
// (CoreTiming's throttle, std::chrono timeouts, the port's wait timers): ~6-9% of each thread in
// FIFA Street 2. The counter is invariant on the PS4's Jaguar cores; it is anchored to the
// kernel's clock on first use, so absolute times from both agree. Other clocks go to the kernel.
int __real_clock_gettime(clockid_t id, struct timespec* ts);
uint64_t sceKernelGetTscFrequency_ps4() __asm__("sceKernelGetTscFrequency");
unsigned long long ps4_clock_reads;  // DolphinNoGUI monitor (approximate, unsynchronised)

int __wrap_clock_gettime(clockid_t id, struct timespec* ts) {
    if (id != CLOCK_MONOTONIC)
        return __real_clock_gettime(id, ts);
    struct Anchor {
        uint64_t tsc = 0, ns = 0, mult = 0;  // ns per tick as 32.32 fixed point
        bool ok = false;
    };
    static const Anchor anchor = [] {
        Anchor a;
        const uint64_t freq = static_cast<uint64_t>(sceKernelGetTscFrequency_ps4());
        struct timespec now;
        if (freq < 1000000 || __real_clock_gettime(CLOCK_MONOTONIC, &now) != 0)
            return a;
        a.tsc = __builtin_ia32_rdtsc();
        a.ns = static_cast<uint64_t>(now.tv_sec) * 1000000000ull + static_cast<uint64_t>(now.tv_nsec);
        a.mult = (1000000000ull << 32) / freq;
        a.ok = true;
        return a;
    }();
    if (!anchor.ok)
        return __real_clock_gettime(id, ts);
    ps4_clock_reads++;
    const uint64_t ticks = __builtin_ia32_rdtsc() - anchor.tsc;
    const uint64_t ns =
        anchor.ns + static_cast<uint64_t>((static_cast<unsigned __int128>(ticks) * anchor.mult) >> 32);
    ts->tv_sec = static_cast<time_t>(ns / 1000000000ull);
    ts->tv_nsec = static_cast<long>(ns % 1000000000ull);
    return 0;
}

// pthread_once for every caller (--wrap): the kernel's (FreeBSD) version treats pthread_once_t
// as a 16-byte struct, but the OpenOrbis headers - and the prebuilt libc.a (newlocale,
// call_once, ...) - use a 4-byte int, which it overflowed. This one only uses those 4 bytes:
// 0 = not run (PTHREAD_ONCE_INIT), 1 = running, 2 = done.
int __wrap_pthread_once(pthread_once_t* once, void (*init)(void)) {
    auto* state = reinterpret_cast<int*>(once);
    if (__atomic_load_n(state, __ATOMIC_ACQUIRE) == 2)
        return 0;
    int expected = 0;
    if (__atomic_compare_exchange_n(state, &expected, 1, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        init();
        __atomic_store_n(state, 2, __ATOMIC_RELEASE);
        return 0;
    }
    while (__atomic_load_n(state, __ATOMIC_ACQUIRE) != 2)
        sched_yield();
    return 0;
}

// pthread_create for every caller (--wrap): a PS4 thread inherits its creator's CPU affinity, so a
// worker started from an emulator thread that runs on one core (Cemu's H.264 decoder, started from
// an emulated CPU core's thread; DolphinPS4's shader compilers) would share that busy core and
// starve. New threads start on all of the app's cores (0-5) instead; a thread that wants one core
// sets it itself.
extern "C" int __real_pthread_create(pthread_t* thread, const pthread_attr_t* attr, void* (*start)(void*), void* arg);
extern "C" void* scePthreadSelf();
extern "C" void scePthreadSetaffinity();  // libkernel: (ScePthread, SceKernelCpumask)
extern "C" void scePthreadGetaffinity();  // libkernel: (ScePthread, SceKernelCpumask*)
extern "C" void ps4_boot_trace(const char* stage);
extern "C" void ps4_watch_thread(const char* name);  // port/ps4_sampler.cpp
extern "C" void ps4_install_signal_stack();        // port/ps4_crashlog.cpp

namespace {
constexpr uint64_t kAppCores = 0x7F;  // every core the app may use (the 7th is shared with the system)
// Every thread gets at least this much stack. The system's default is far smaller than a PC's
// (logged at the first thread), and shader translation (glslang) and the driver's shader
// compiler recurse deeply on large shaders; a thread out of stack is ended by the system with
// error CE-34878-0 (suspected when Minecraft's menus appear).
constexpr size_t kMinThreadStack = 2 * 1024 * 1024;
using SetAffinityFn = int (*)(void*, uint64_t);
using GetAffinityFn = int (*)(void*, uint64_t*);

struct ThreadStart {
    void* (*start)(void*);
    void* arg;
};

void* startOnAppCores(void* raw) {
    const ThreadStart start = *static_cast<ThreadStart*>(raw);
    free(raw);
    reinterpret_cast<SetAffinityFn>(&scePthreadSetaffinity)(scePthreadSelf(), kAppCores);
    stackEnd();  // v02.94: this thread's stack bounds, for the crash handler's scan (ps4_stack_words_known)
    ps4_install_signal_stack();
    // in the stack dumps (crash.log, hang.log) from the start; a thread that names itself later
    // (SetThreadName) updates the name
    ps4_watch_thread("(unnamed)");
    return start.start(start.arg);
}
}  // namespace

// The emulation's busiest threads (the emulated CPU cores, the GPU thread) above the default
// priority (256 highest .. 767 lowest, 700 default): logging, loading and shader compiling never
// take their time. Audio stays higher (400).
extern "C" int scePthreadSetprio(void* thread, int prio);
extern "C" void ps4_boost_thread() {
    scePthreadSetprio(scePthreadSelf(), 650);
}

int __wrap_pthread_create(pthread_t* thread, const pthread_attr_t* attr, void* (*start)(void*), void* arg) {
    // the stack: at least kMinThreadStack
    pthread_attr_t local;
    bool ownAttr = false;
    size_t stack = 0;
    if (attr) {
        pthread_attr_getstacksize(attr, &stack);
        if (stack < kMinThreadStack)
            pthread_attr_setstacksize(const_cast<pthread_attr_t*>(attr), kMinThreadStack);
    } else if (pthread_attr_init(&local) == 0) {
        ownAttr = true;
        pthread_attr_getstacksize(&local, &stack);
        if (stack < kMinThreadStack)
            pthread_attr_setstacksize(&local, kMinThreadStack);
        attr = &local;
    }
    static std::atomic<bool> s_logged{false};
    if (!s_logged.exchange(true)) {
        uint64_t mask = 0;
        reinterpret_cast<GetAffinityFn>(&scePthreadGetaffinity)(scePthreadSelf(), &mask);
        char line[160];
        snprintf(line, sizeof(line),
                 "threads: first creator's cores %#llx, new threads get %#llx; stack %zu KiB by default, at least %zu KiB",
                 static_cast<unsigned long long>(mask), static_cast<unsigned long long>(kAppCores), stack / 1024,
                 kMinThreadStack / 1024);
        ps4_boot_trace(line);
    }
    int result;
    auto* wrapped = static_cast<ThreadStart*>(malloc(sizeof(ThreadStart)));
    if (!wrapped) {
        result = __real_pthread_create(thread, attr, start, arg);
    } else {
        *wrapped = {start, arg};
        result = __real_pthread_create(thread, attr, startOnAppCores, wrapped);
        if (result != 0)
            free(wrapped);
    }
    if (ownAttr)
        pthread_attr_destroy(&local);
    return result;
}

int __cxa_thread_atexit_impl(void (*dtor)(void*), void* obj, void* /*dso_symbol*/) {
    pthread_once(&g_threadDtorOnce, createThreadDtorKey);
    auto* entry = static_cast<ThreadDtor*>(malloc(sizeof(ThreadDtor)));
    if (!entry)
        return -1;
    // Destructors run in reverse order of registration, so push to the front.
    entry->dtor = dtor;
    entry->obj = obj;
    entry->next = static_cast<ThreadDtor*>(pthread_getspecific(g_threadDtorKey));
    pthread_setspecific(g_threadDtorKey, entry);
    return 0;
}

// Diagnostics.
const char* ps4rt_heap_source(void) {
    getHeap();
    return g_heapPool;
}
size_t ps4rt_heap_size(void) {
    getHeap();
    return g_heapSize;
}

}  // extern "C"
