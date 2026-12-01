# PowerPC-to-x86 techniques against this port: are we using them? (2026-11-30)

Read-only assessment for the RPCS3 port to the PS4 (source tree `~/rpcs3-build/src/rpcs3` at 501dafdc2 = v02.90).
Nothing in the build tree, the repo or on the consoles was touched.

## Verdict

**Six of the nine ideas are how RPCS3 already works, and the generated code shows it** (byte order costs one
`MOVBE` per load or store, guest memory is one addressing mode, the whole executable is compiled ahead of time and
cached, the SPU side has a quick tier with LLVM behind it).

**One real gap exists, on the PPU side only**: the PPU translator works one basic block at a time (5.3 guest
instructions on average), so every block loads its registers from `ppu_thread` and stores every changed register and
every flag bit back. Measured on 337,000 translated blocks of Tekken 6 built for `btver2`: **about half of the
instructions a block runs (53%) are that bookkeeping**. Ideas 2, 3 and 6 (and the "global analysis" half of 8) are
what would remove it. The SPU recompiler already has them.

**The bottleneck of the heaviest scenes is elsewhere.** Grand Theft Auto IV and Tekken 6 fights wait on SPU jobs,
inFamous and Sonic on the RSX thread (`docs/hook.md`). A faster PPU translator moves only the scenes whose limit is
the PPU main thread: Tekken Tag Tournament 2 fights (73-80% busy), Devil May Cry 4 levels (79-89%), Tekken 6's menu
(85-88%).

## Update, later the same day: the first PPU step is built, and two corrections

The user's direction (2026-11-30, in the side session): reduce both the PPU and the SPU load, in ways that fit the
PS4, so that more games become playable.

- **Recommendation 1 and 2 are written and built** (not run on a console yet): `ppu-live`, `ppu-thin-checks`,
  `ppu-vmaddfp-fast`. Where everything is and how to test it: `ppu-live-handover.md` in
  `side-session-notes\local_6a949842-b2a8-4563-ba1a-2a6cd53335d5`.
- **Correction to the liveness numbers below.** The first model let the stores of r0, r1 and r2 count as dead
  whenever no later block loaded them from `ppu_thread` - but those three travel in host registers and are read
  back only when the gateway enters a block, so their copies are needed wherever the register is still used. With
  that modelled, and with each compiled part looking only at itself (as the pass does): **17.5% of the stores and
  42% of the state checks go, 10.6% of all PPU instructions** (13.8% if a part could see the whole module).
- **Confirmed on the PS4's own objects.** The Pro's cache still holds Tekken 6's PPU objects as the port built them
  (`v8-kusa-...-00001d-btver2.obj.gz`, read by FTP while the base PS4 was busy; scripts `ppustat_elf.py`,
  `ppuflow2_elf.py`): the same 336,967 blocks, **14.8 host instructions a block, 2.79 for each guest instruction,
  54% of them bookkeeping** (stores 30.7%, loads 11.7%, the state check 12.0%) - the "PS4 form" derived below
  from the PC's objects was right to within a point. The pass's rules on them: 17.5% of the stores and 42.5% of
  the state checks, **10.9% of all instructions** (14.2% with whole-module knowledge). The Pro has no SPU object
  pack (its last Tekken 6 run was before v02.80).
- **Correction to row 1 (byte order).** It is free on the PPU only. On the SPU every 16-byte load and store
  reverses its bytes with `PSHUFB`, and LLVM's model of the Jaguar gives that instruction 3 micro-operations and
  one per two cycles (every other shuffle and `MOVBE`: 1, two per cycle). Such loads and stores are 19-24% of the
  SPU instructions in the SPU caches of Tekken 6, Sonic the Hedgehog and BLUS30405; `shufb` and `rotqby` (also
  `PSHUFB`) another 8-10%. No cheaper instruction sequence reverses 16 bytes on this CPU, so the lever would be
  fewer reversals (scalar values loaded with `MOVBE`), which is translator work. How much of real SPU time it is
  needs the PS4's own SPU objects (`spu-obj-*-ps4-v1.pack`, a few MiB from the console) - not measured yet.

## How it was checked

- **The code**: paths and lines below are in the WSL tree.
- **Real generated code**: `E:\RPCS3-PC\rpcs3\cache\BLUS30359\ppu-…-EBOOT.BIN\` still holds 70 PPU objects of
  Tekken 6 that the PC build made with `Use LLVM CPU: btver2` (the PC harness of October). Unpacked copies were
  disassembled with `llvm-objdump-21` and counted. They are cache version v9 (the port's base is v8) and Windows
  objects: the same translator design, but each block carries `sub/add rsp` pairs that the PS4's calling
  convention does not need (checked with `llc-21 -mtriple=x86_64-unknown-freebsd12`: there `__check` is a tail
  jump and the block has no stack adjustment). Those instructions are left out of every number below ("PS4 form").
  The PC config had `Use Accurate DFMA` on (2,805 calls to `fma`); the PS4 has it off since v01.28.
- **LLVM's model of the Jaguar**: `llc-21` / `llvm-mca-21 -mcpu=btver2` on IR written after the translator.
- Scripts and IR: `tools/ppu-stats/` in this repository (`ppustat.py <dir>`, `ppuflow.py <dir>` take a folder of
  unpacked `.obj` files; `mnem.sh` and `vmx.sh` have my scratch path in them).

**Limits**: the counts are static (every block once), not weighted by how often a block runs. One game's
executable. `llvm-mca` models neither cache misses nor store-to-load forwarding. Gains below are estimates from
these numbers, not measurements on the console.

## Idea by idea

| # | Idea | Status | Where | On this hardware |
|---|---|---|---|---|
| 1 | Byte order: swap only at memory boundaries | **Applied** (upstream) | `PPUTranslator::ReadMemory` / `WriteMemory` (PPUTranslator.cpp:874, 941): a load plus `llvm.bswap`, registers hold host-order values. SPU: `make_load_ls` / `make_store_ls` (SPULLVMRecompiler.cpp:9845), swaps folded into shuffle masks in `SHUFB` (:8003). | LLVM folds the swap into `MOVBE` (the Jaguar has it): `lwz` and `stw` are **one instruction, one micro-operation** each. 57% of all guest memory accesses in the objects are `MOVBE`, the rest are bytes, floats and pre-swapped constants. Separate `BSWAP`: 1.3% of instructions. Nothing to gain on the PPU. **Not free on the SPU** - see the update above: `PSHUFB` is 3 micro-operations on the Jaguar. |
| 2 | Registers: liveness and allocation instead of spilling | **Within a block only** on the PPU; **applied** on the SPU | PPU: `RegLoad` / `RegStore` / `FlushRegisters` (PPUTranslator.cpp:673-721); a block is its own LLVM function (`Translate`, :185; blocks from `PPUAnalyser.cpp:2879-3287`, "Block analysis: N blocks"); every branch is a tail call (`CallFunction`, :544; `UseCondition`, :835). Only r0-r2 travel in host registers. SPU: `block_info` with PHI nodes and store elimination (SPULLVMRecompiler.cpp:173-218, `get_reg_fixed` :934, `set_reg_fixed` :1118). | **The gap.** 11% of a block's instructions load registers from `ppu_thread`, 30% store them back. See the numbers below. |
| 3 | Condition register: no redundant flag materialisation | **Within a block only** | CR is 32 separate bytes (`PPUTranslator` constructor, :91). `SetCrFieldSignedCmp` (:5218) makes three compares and copies XER.SO (`SetCrField`, :5215). A compare and its branch in one block fold into `cmp` + `jcc`, but the four bytes are still written. FPSCR flags are not computed at all (`SetFPRF`, :5248, is empty); VSCR.SAT only if the module reads it (`set_sat`, PPUTranslator.h:131). | 31% of all register stores are CR bytes (360,000 `SETcc` straight to memory), 19% of all register loads are the SO copy. **47% of the CR stores are dead** by a conservative liveness. |
| 4 | Memory model: weak ordering, `lwarx` / `stwcx.` | **Applied** (upstream); the costly part **fixed by the port** | x86 orders memory more strictly than PowerPC, so nothing is emulated; `sync` / `eieio` are fences (:3686, :3858). `lwarx` / `stwcx.` call `ppu_lwarx` / `ppu_stwcx` (PPUThread.cpp:3428, 3577): a version counter per 128-byte line plus compare-and-swap, no global lock on the default path. SPU atomic stores: the port's `spu-putllc-accurate` (v02.77). | Devil May Cry 4's main thread: about 5% in `ppu_lwarx` / `ppu_stwcx` / event queues together. An inline fast path could take a part of that. Not a first lever. |
| 5 | Tiered translation (quick first, LLVM on other cores) | **Applied on the SPU** (upstream); not needed on the PPU | `spu_fast` (SPUCommonRecompiler.cpp:9407) runs a new SPU program at once; the `spu_llvm` thread (:9185) samples running SPU threads ("SPU LLVM Profiler", :9224) and has the `SPUW.` workers (:9277) build the LLVM version, the most-run first. Known programs are compiled at the start and the port keeps the objects (`spu-obj-cache`). The PPU is compiled whole before the game runs (idea 8). | Would only shorten first starts, not raise the frame rate. |
| 6 | Traces: optimisation across branches | **Not on the PPU**; **applied on the SPU** in its own form | PPU: nothing crosses a block. The port's `ppu-o2` (PPUThread.cpp:4914) runs LLVM's -O2 on each block - it has one straight line to work with, which is why it gave 87% -> 83.5% and no frame rate. SPU: a chunk is many blocks (Mega: a function; Giga: real calls, :324), with LICM and loop patterns (:4123-4129). | Safe -> Mega, the same idea on the SPU, measured +8 to +15% in Grand Theft Auto IV. On the PPU the equivalent is idea 8's second half. |
| 7 | AltiVec to SSE / AVX | **Applied** as far as the Jaguar goes (upstream), two weak spots | Vector registers are kept byte-reversed, `lvx` = load + one `PSHUFB` (:3066); `vperm` = `PSHUFB` (:1656). `m_use_avx` and `m_use_fma` are set by CPU name (CPUTranslator.cpp:99-203) and `btver2` is in neither list - right for this CPU (the AVX paths are 256-bit, which the Jaguar splits). | (a) `vmaddfp` / `vnmsubfp` without FMA go through 256-bit doubles ("Emulated FMA via double precision", :1334): **19 micro-operations against 8** for a multiply and an add (both with the denormal fix-up). 6,400 `vmaddfp` sites in Tekken 6 against 2,355 plain vector multiplies. (b) a denormal fix-up of 6 instructions after every vector float operation (`VecHandleDenormal`, :464). Vector code is about 2-3% of this executable's instructions. |
| 8 | Ahead-of-time recompilation of the whole executable | **Applied** (upstream) - without the global analysis | `ppu_initialize` (PPUThread.cpp:4927): every module is cut into parts, each part translated, compiled at `CodeGenOptLevel::Aggressive` for the host CPU (JITLLVM.cpp:963-970) and cached as `v8-kusa-<hash>-<settings>-btver2.obj` (:5634). Passes: `EarlyCSE` alone (:6106-6118). Code the analyser missed runs in the interpreter (`ppu_recompiler_fallback`, :514). | The "global register and endian analysis" is the missing half: same gap as 2, 3, 6. |
| 9 | Fast memory: host mapping, no page walk | **Applied** (upstream), backend **by the port** | Guest memory is one reservation (`vm::g_base_addr`, vm.cpp:49-58, with a second unprotected view behind it); an access is `base + address` (`GetMemory`, PPUTranslator.cpp:850). The PS4 backend maps direct memory twice with aliasing and 2 MiB pages where aligned (`vm_native_ps4.cpp`). | `movbel 0x68(%rax,%rbx), %r14d` is a whole `lwz`. Nothing to gain. |

## The gap in numbers (Tekken 6's executable, PS4 form)

336,967 blocks, 1,774,296 guest instructions: **5.3 guest instructions a block** (median 4), **15.3 host
instructions a block, 2.9 for each guest instruction.**

| what a block's instructions are | share |
|---|---|
| stores of registers and flags to `ppu_thread` | 29.8% |
| loads of registers from `ppu_thread` | 11.4% |
| the state check at the block's head (compare + jump) | 11.7% |
| jumps to the next block (direct 8.1%, conditional 2.4%, indirect 0.8%) | 11.3% |
| guest memory accesses | 12.7% |
| everything else - the guest's own arithmetic | 23.1% |

A real block as the PS4 would run it (`lwz r0,0x68(r25)`; `cmpwi cr7,r0,16`; `stw r3,0x64(r25)`; `bne cr7`):
15 instructions, of which four write cr7's bytes, one reads XER.SO for it, one compares a second time and two check
the thread's state. LLVM's Jaguar model (the CPU takes two instructions a cycle, so the count is the cost):

| | cycles |
|---|---|
| the block as emitted | 8.0 |
| cr7 known dead after it | 5.0 |
| and no state check | 4.0 |
| a five-instruction loop (sum of an array), block form | 9.1 an iteration |
| the same loop as one LLVM function, registers kept in host registers | 4.0 an iteration |

**What simple rules could remove without changing the block design** (`ppuflow.py`: backward liveness over the
blocks' direct exits; an indirect jump, a helper call or an unknown target keeps everything alive; no assumption
about the PowerPC calling convention):

(Numbers of the corrected model, `ppuflow2.py` - see the update above.)

- Whole module: 27.6% of all register and flag stores can never be read again (CR bytes 47%, general registers
  21%, FPSCR bits 39%); with the SO loads that go with them 8.8% of all instructions. Each part alone, as the pass
  works: 17.5% of the stores (CR bytes 32%, general registers 12%), **5.7% of all instructions.**
- 42% of the state checks sit in blocks whose every exit is a direct jump forward; every loop still passes a check
  (a jump back, an indirect jump or a return to the gateway is in every cycle). **5.0% of all instructions.**
- Together **10.6%** (13.8% with whole-module knowledge).

## What is worth doing

**For the heaviest scenes: nothing from this list.** Their limit is recompiled SPU code or the RSX thread, and the
SPU recompiler already keeps registers across blocks, folds byte swaps into shuffles and has the quick tier. What
is left there is small and already known: the `spu-opt` passes (Tekken Tag Tournament 2's SPU load fell 10-15%,
Devil May Cry 4 crashed with them in v01.86 - cause never found) and Giga block size (4% less SPU time in Tekken 6).

**For the scenes the PPU main thread limits**, in this order:

1. **Dead flag and register stores, and fewer state checks, in the block translator.** A liveness pass per compiled
   part, fed by what `RegLoad` / `RegStore` already see (no second model of the instruction set), exits that leave
   the part counted as "everything alive" so that an object still depends on its own code only; `FlushRegisters`
   skips what is dead; `Translate` drops the check where every exit is a forward direct jump.
   - Gain: 10.6% fewer PPU instructions (static, conservative; corrected, see the update). Recompiled code is
     46-75% of the main thread's samples in Devil May Cry 4, so about **+3 to +7% frame rate in PPU-bound scenes,
     none elsewhere.**
   - **Written and built the same day** (`ppu-live-handover.md`); what is left is the console: a run in the test
     mode that writes rubbish into every store the pass calls dead, then the measurement. Every game compiles its
     PPU modules once more. Risk: a wrong "dead" corrupts a game silently - the conservative rules and the test
     mode are the protection.
2. **`vmaddfp` as a single-precision multiply and add when `Use Accurate DFMA` is off** - what the port did for the
   SPU's FMA in v01.46 (`fma32x4`, SPULLVMRecompiler.cpp:8991). 19 -> 8 micro-operations a site. Keep `vnmsubfp`
   exact: Newton-Raphson steps need the exact residual (v01.47's silent cutscene audio was that, on the SPU).
   - Gain: unknown - it depends on how much vector float code a game's PPU threads run (2-3% of Tekken 6's
     instructions statically). Effort: hours. Same one-time recompile; do it together with 1.
3. **Whole functions instead of blocks** (registers in host registers across branches and loops, guest calls as
   host calls) - the full form of ideas 2, 3, 6 and 8, and what the SPU recompiler does.
   - Gain: loops up to 2x (table above); over a whole game perhaps 25-35% fewer PPU instructions, **+10 to +25% in
     PPU-bound scenes.** Effort: weeks, in an upstream core component. Risks: the analyser's function boundaries
     (jump tables, shared tails, entries into the middle of a function) need a fallback to block entries; compile
     time and compiler memory on the console rise (MGS4's -O2 compile already ran two hours).
   - Only after 1 has shown on the console what the bookkeeping is really worth.

**Before any of it**, one cheap check on the console decides whether 1 is worth a week: in a PPU-bound scene
(Tekken Tag Tournament 2 fight, Tekken 6 Offline Mode menu), the main thread's share of samples in recompiled PPU
code (`top`) and its hottest functions (`jit main_thread 30`). The Devil May Cry 4 figures above are the only ones
on record.

## Not worth doing

- Anything more on byte order, fast memory or LLVM's target CPU: already at one instruction each.
- More LLVM passes on PPU blocks: `ppu-o2` showed there is nothing left inside a block.
- A quick tier for the PPU: it would shorten first starts only.
- Counting on AVX for the SPU: the 256-bit paths are rightly off for `btver2`.

## v03.07 (2026-12-02): step 1 is in the main line

`ppu-live`, `ppu-thin-checks` and `ppu-vmaddfp-fast` - the two commits 33cbed456 and 089f785e6 of the side branch
`ppu-live` (`~/rpcs3-ppu/src/rpcs3`), cherry-picked onto the main line as bacd2c9a0 and 43bffbcf7. Nothing else of
that branch: not the loops and whole regions (no gain on the console), not `spu-check-lanes`, `spu-insert-blend`
(no measurable gain), the IR dump switches or the hook changes. `ps4_ppu_live.h` and `PPUTranslator.cpp` are
byte for byte the branch tip's, and the branch's later commits change nothing of step 1 in `PPUThread.cpp`, so
this is the code the Pro ran.

- **Why now:** Alice: Madness Returns on the base PS4 (v03.06), sampled in gameplay for 60 s: 13-14 frames/s, the
  PPU main thread 76-79% busy with 75% of its samples in translated PPU code (flat: the busiest function 3.5%),
  the render thread, the RSX thread and the five SPU threads all waiting part of the time. The frame is bound by
  that thread's translated code - the first scene on record where step 1 can show in the frame rate.
- **What was measured before (Pro, test builds of the branch, 2026-11-30):** Tekken 6, PPU main thread CPU time a
  frame 11.6 ms in the fight against 13.2 with all three off (-12 to -15%), the test mode (`ppu-live-poison.txt`)
  passed in menus and fight; GTA IV: picture the same, frame rate the same (that game is bound by SPU threads).
  **In Alice it is not measured**: expect 13 -> at most 15 frames/s.
- **Every game compiles its PPU modules once more**: the cache name of a compiled part is now `v8-kup07-...`
  (1 live + 2 thin checks + 4 vmaddfp; `v8-kusa` with all three off, as before). For Alice that was about 20
  minutes on the base PS4. The Pro's `v8-kup07` objects of Tekken 6 and GTA IV from the test builds have the same
  names and are used as they are.
- **Switch files** in `/data/rpcs3`, read once at the start, each changing the cache name: `no-ppu-live.txt`,
  `no-ppu-thin-checks.txt`, `no-ppu-vmaddfp-fast.txt` (all three = the code of v03.06, its caches used again);
  `ppu-live-poison.txt` = the test mode (the stores the pass calls dead stay and write rubbish: a game that runs
  with it never reads them). One line in the trace after a compile: `ppu live: ... blocks compiled so far ...`.
- `ppu-vmaddfp-fast` is a change of results, not only of speed: vmaddfp becomes a single-precision multiply and
  an add when Use Accurate DFMA is off (the default here), as the scalar fmadd family and the SPU's FMA already
  are; vnmsubfp stays exact.
- Built the shipping way. The build log names `ppu_initialize`, `PPUTranslator::Translate`, `PPUTranslator::VMADDFP`
  and static initialisers of `PPUThread.cpp` without a profile: code that runs while a game's modules compile,
  not while it plays. **Not run on a console in this build** - packaged and uploaded only.
