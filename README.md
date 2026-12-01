# rpcs3

RPCS3 (PlayStation 3 emulator) for jailbroken PS4 homebrew, built in WSL Ubuntu with the Crema /
DolphinPS4 PS4 toolchain (clang 21 + libc++ 21 on OpenOrbis).

- Graphics: RPCS3's Vulkan renderer on DolphinPS4's RADV/GNM port, presented through VideoOut
  (`rpcs3/ps4/ps4_vulkan.cpp`: loader entry points + VK_EXT_headless_surface/VK_KHR_swapchain)
- CPU: RPCS3's PPU and SPU LLVM recompilers (LLVM 21 cross-built for the PS4), JIT code in the
  system flexible pool
- Memory: RPCS3's guest memory on PS4 direct memory with aliasing (`rpcs3/util/vm_native_ps4.cpp`),
  address space from `sceKernelReserveVirtualRange`, far above libkernel's own area
- Input: DualShock 4 through ScePad as RPCS3's "DualShock 4" handler, one per signed-in user;
  touchpad click = Select, L3 + R3 = PS button (home menu)
- Audio: sceAudioOut, 48 kHz
- UI: RPCS3's own native interface (Big Picture mode lists the games, the home menu stops them)

## On the console

| Path | What |
|---|---|
| `/data/rpcs3/games` | disc games (folders containing `PS3_GAME`, or `.iso`) |
| `/data/rpcs3/PS3UPDAT.PUP` | the PS3 firmware (from Sony's site): installed at the next start, then renamed `.installed` |
| `/data/rpcs3/packages` | `.pkg` files (PSN games, updates, DLC, with their `.rap` in `dev_hdd0/home/00000001/exdata`) installed at the next start |
| `/data/rpcs3/launch.txt` | optional: first line = a game's path to boot directly instead of Big Picture mode |
| `/data/rpcs3` | `config.yml`, `boot-trace.log`, `crash.log`, `cache/RPCS3.log`, `dev_hdd0`, `dev_flash` |

Title ID `RPCS00001`. Install the pkg with GoldHEN's Package Installer.

## Building

```
scripts/seed-build-tree.sh        # ~/rpcs3-build from Crema's build tree (sysroot, Mesa source, host tools)
scripts/clone-rpcs3.sh            # upstream RPCS3 at patches/BASE.txt into ~/rpcs3-build/src/rpcs3
git -C ~/rpcs3-build/src/rpcs3 checkout -b ps4 && git -C ~/rpcs3-build/src/rpcs3 apply patches/rpcs3-ps4.patch
toolchain/rpcs3-overlay.sh        # libc overlay additions (PS4 ucontext layout, savefpu, elf.h, getpagesizes)
scripts/build-deps.sh ffmpeg      # FFmpeg for cellVdec/cellAdec/ATRAC
scripts/build-llvm.sh             # LLVM 21.1.8 libraries (X86) for the recompilers
scripts/sync-mesa-kit.sh          # the Mesa source at ps4-kit's level (its 34 PS4 patches) + patches/mesa
scripts/build-mesa.sh setup       # RADV on GNM
scripts/rebuild-rpcs3.sh          # configure + build (logs in ~/rpcs3-build/logs)
RPCS3_VERSION=01.00 scripts/package-rpcs3.sh [upload]
```

Run the scripts from WSL through `~/rpcs3` (the space in "PS4 Projects" breaks linker flags).
`scripts/save-patch.sh "message"` commits the RPCS3 tree and exports `patches/rpcs3-ps4.patch`.
The build that ships is profile-guided with ThinLTO (docs/pgo.md); `rebuild-rpcs3.sh` configures a new build
folder that way once a profile exists, and `package-rpcs3.sh` says which build it packages.
Where WSL does not reach the console, `python tools/push_pkg.py <console ip> out/rpcs3-vXX.YY.pkg` (on Windows)
does the upload: into `/data/pkg`, read back and compared, the superseded rpcs3 package removed.
