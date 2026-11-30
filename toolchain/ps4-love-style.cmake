# Build setup copied from love-ps4 (J:\Mari0\love-ps4\platform\ps4), which runs on the test
# console. Include from a project configured with PacBrew's toolchain file:
#
#   cmake -DCMAKE_TOOLCHAIN_FILE=/opt/pacbrew/ps4/openorbis/cmake/ps4.cmake ...
#   include(<this file>)
#
# Provides ps4_add_eboot(<target>) and PS4_RUNTIME_SOURCES (heap + thread-exit fixes, crash log).

set(PS4_RUNTIME_SOURCES
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_runtime.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_dlmalloc.c
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_crashlog.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_sampler.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_net.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_string.c
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_fenv.c
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_random.c
    ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_bsd.c)

# Generate code for the PS4's CPU (AMD Jaguar: SSE4.2, AVX, BMI1, F16C, MOVBE; no AVX2) rather
# than baseline x86-64 (SSE2).
add_compile_options(-march=btver2)

# Profile-guided optimisation of the emulator's own code (docs/pgo.md; not the recompiled game
# code, and not the prebuilt LLVM and Mesa):
#   -DPS4_PGO=generate                        the instrumented build: every function counts its
#                                             edges; the hook's "pgo-dump" writes the counts
#   -DPS4_PGO=use -DPS4_PGO_DATA=<.profdata>  the build laid out and inlined by those counts
# generate: edge counters only (-disable-vp: no value profiling, so instrumented code calls
# nothing - the allocator and the signal handlers are instrumented like everything else).
set(PS4_PGO "" CACHE STRING "Profile-guided optimisation: generate, use or empty")
set(PS4_PGO_DATA "" CACHE FILEPATH "The merged profile (llvm-profdata) for PS4_PGO=use")
set(PS4_PGO_RUNTIME "$ENV{HOME}/rpcs3-build/sysroot/lib/libps4_profile.a" CACHE FILEPATH
    "compiler-rt's profile runtime for the PS4 (scripts/build-pgo-runtime.sh)")
if (PS4_PGO STREQUAL "generate")
    if (NOT EXISTS "${PS4_PGO_RUNTIME}")
        message(FATAL_ERROR "PS4_PGO=generate: no ${PS4_PGO_RUNTIME} (scripts/build-pgo-runtime.sh)")
    endif ()
    add_compile_options(-fprofile-generate "SHELL:-mllvm -disable-vp=true")
    add_compile_definitions(PS4_PGO_GENERATE=1)
    message(STATUS "PS4_PGO: the instrumented build (it runs slower and writes a profile on \"pgo-dump\")")
elseif (PS4_PGO STREQUAL "use")
    if (NOT EXISTS "${PS4_PGO_DATA}")
        message(FATAL_ERROR "PS4_PGO=use: no profile at PS4_PGO_DATA='${PS4_PGO_DATA}'")
    endif ()
    # What the training run did not reach must not get slower than in a plain build: what one
    # game never enters (a texture format, a system call, the PPU interpreter) is another
    # game's every frame. So, against LLVM's defaults with a profile:
    #   -pgso=false                          no size optimisation of what is not hot
    #   -inline-cold-callsite-threshold=250  calls the training run never made (every call in a
    #   -inlinecold-threshold=250            function it never entered) are inlined by -O3's
    #                                        plain threshold, 250, not by the cold one, 45
    # The profile then only adds: more inlining where it is hot, the blocks of a function in
    # the order they run, and the hot functions next to each other (the linker script below).
    # ("SHELL:" keeps each -mllvm with its option: CMake drops a repeated "-mllvm" otherwise, and
    # clang then refuses the options left bare - found by the first trial build.)
    # -disable-vp=true as in the instrumented build: the profile has no value sites (indirect call
    # targets, memcpy sizes), and without the option every function with an indirect call warns
    # "Inconsistent number of value sites ... possibly due to the use of a stale profile".
    add_compile_options(-fprofile-use=${PS4_PGO_DATA}
        "SHELL:-mllvm -disable-vp=true"
        "SHELL:-mllvm -pgso=false"
        "SHELL:-mllvm -inline-cold-callsite-threshold=250"
        "SHELL:-mllvm -inlinecold-threshold=250"
        -Wno-profile-instr-out-of-date -Wno-profile-instr-unprofiled)
    # (-Wbackend-plugin stays on: "Function control flow change detected (hash mismatch)" in the
    # build log names every function that changed since the training run and is compiled
    # without its counts - grep -c "hash mismatch" says when a new training run is due.)
    # -fsplit-machine-functions: the blocks of a hot function that the training run never took
    # go to .text.split.* (placed with the cold code below), which halves the hot piece
    # (1,359 -> 652 KiB); ext-TSP block placement orders what stays for fall-through.
    # Together +1 to +1.4% in Tekken 6 and Sonic (2026-11-30).
    add_compile_options(-fsplit-machine-functions "SHELL:-mllvm -enable-ext-tsp-block-placement=1")
    add_compile_definitions(PS4_PGO_USE=1)
    message(STATUS "PS4_PGO: optimised with ${PS4_PGO_DATA}")
elseif (NOT PS4_PGO STREQUAL "")
    message(FATAL_ERROR "PS4_PGO is '${PS4_PGO}': generate, use or empty")
endif ()

# Link-time optimisation over all of the emulator's own source files (ThinLTO): -DPS4_LTO=thin.
# Sonic's 3D scene 34.99 -> 38.58 fps on top of the profile-guided build (2026-11-30). It needs
# LLVM 21's linker and archiver - PacBrew's are LLVM 12 and cannot read clang 21's bitcode -
# which scripts/configure-rpcs3.sh passes with it; lld 21 lays the segments out as lld 12 does
# (check-oelf passes) and the PS4 loads the result. The optimiser then runs in the linker, so
# the options given to the compiler above are given to the linker again.
set(PS4_LTO "" CACHE STRING "Link-time optimisation: thin or empty")
set(PS4_LTO_LINK_OPTIONS "")
if (PS4_LTO STREQUAL "thin")
    if (CMAKE_LINKER MATCHES "openorbis/bin/ld.lld" OR CMAKE_AR MATCHES "openorbis/bin/llvm-ar")
        message(FATAL_ERROR "PS4_LTO=thin needs LLVM 21's tools: -DCMAKE_LINKER=/usr/bin/ld.lld-21 "
            "-DCMAKE_AR=/usr/bin/llvm-ar-21 -DCMAKE_RANLIB=/usr/bin/llvm-ranlib-21 "
            "(scripts/configure-rpcs3.sh adds them)")
    endif ()
    add_compile_options(-flto=thin)
    add_compile_definitions(PS4_LTO_THIN=1) # the build calls itself "profile-guided+lto" / "plain+lto"
    set(PS4_LTO_LINK_OPTIONS
        "--lto-O3 --thinlto-jobs=all --thinlto-cache-dir=${CMAKE_BINARY_DIR}/thinlto-cache")
    if (PS4_PGO STREQUAL "use")
        string(APPEND PS4_LTO_LINK_OPTIONS
            " -mllvm -pgso=false -mllvm -inline-cold-callsite-threshold=250"
            " -mllvm -inlinecold-threshold=250 -mllvm -disable-vp=true"
            " -mllvm -enable-ext-tsp-block-placement=1 -mllvm -split-machine-functions")
    endif ()
    message(STATUS "PS4_LTO: ThinLTO, linked by ${CMAKE_LINKER}")
elseif (NOT PS4_LTO STREQUAL "")
    message(FATAL_ERROR "PS4_LTO is '${PS4_LTO}': thin or empty")
endif ()

# A test build (docs/pgo.md, "Test builds without an install"): its own name, which the boot trace
# and the hook's "info" say instead of plain / profile-guided, and compile options of its own:
#   -DPS4_BUILD_LABEL=split "-DPS4_EXTRA_COMPILE_OPTIONS=-fsplit-machine-functions;SHELL:-mllvm -x=1"
# (a CMake list; an option with an argument as one "SHELL:..." entry, see above).
set(PS4_BUILD_LABEL "" CACHE STRING "A test build's name, shown by the hook's info")
set(PS4_EXTRA_COMPILE_OPTIONS "" CACHE STRING "A test build's extra compile options (a CMake list)")
if (NOT PS4_BUILD_LABEL STREQUAL "")
    add_compile_definitions(PS4_BUILD_LABEL="${PS4_BUILD_LABEL}")
    message(STATUS "PS4_BUILD_LABEL: this is the test build '${PS4_BUILD_LABEL}'")
endif ()
if (NOT PS4_EXTRA_COMPILE_OPTIONS STREQUAL "")
    add_compile_options(${PS4_EXTRA_COMPILE_OPTIONS})
    message(STATUS "PS4_EXTRA_COMPILE_OPTIONS: ${PS4_EXTRA_COMPILE_OPTIONS}")
endif ()

# System libc heap: system modules (Piglet: program links, shader compiles, command buffers)
# allocate from it, and OpenOrbis' crt1.o leaves its size at the ~12.7 MiB default, which
# Dolphin exhausts within minutes. Link a copy of crt1.o declaring an explicit sceLibcHeapSize.
set(PS4_LIBC_HEAP_MIB 64 CACHE STRING "System libc heap size (MiB) declared in crt1.o")
set(PS4_CRT1 ${CMAKE_BINARY_DIR}/ps4-crt1-heap${PS4_LIBC_HEAP_MIB}.o)
execute_process(
  COMMAND sh ${CMAKE_CURRENT_LIST_DIR}/patch-crt1.sh ${OPENORBIS}/lib/crt1.o ${PS4_CRT1}
          ${PS4_LIBC_HEAP_MIB}
  RESULT_VARIABLE _ps4_crt1_result)
if(NOT _ps4_crt1_result EQUAL 0)
  message(FATAL_ERROR "patch-crt1.sh failed: ${_ps4_crt1_result}")
endif()
# That had no effect on hardware. Instead (PS4_MALLOC_REPLACE, default ON) link port/ps4_crt1.S,
# a copy of crt1.o whose libc malloc-replacement table sends every malloc of the process -
# system modules included - to our heap (ps4_replace_* in port/ps4_runtime.cpp).
option(PS4_MALLOC_REPLACE "Route all mallocs, system modules included, to the app heap" ON)
if(PS4_MALLOC_REPLACE)
  set(PS4_CRT1 ${CMAKE_BINARY_DIR}/ps4-crt1-malloc-replace.o)
  execute_process(
    COMMAND ${CMAKE_C_COMPILER} -target x86_64-pc-freebsd12-elf -c
            ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_crt1.S -o ${PS4_CRT1}
    RESULT_VARIABLE _ps4_crt1_result)
  if(NOT _ps4_crt1_result EQUAL 0)
    message(FATAL_ERROR "assembling port/ps4_crt1.S failed: ${_ps4_crt1_result}")
  endif()
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
               ${CMAKE_CURRENT_LIST_DIR}/../port/ps4_crt1.S)
endif()
foreach(_lang C CXX)
  string(REPLACE "${OPENORBIS}/lib/crt1.o" "${PS4_CRT1}" CMAKE_${_lang}_LINK_EXECUTABLE
                 "${CMAKE_${_lang}_LINK_EXECUTABLE}")
endforeach()

# The toolchain's linker script only collects plain .init_array, so prioritized constructors
# (.init_array.NNN - e.g. libc++'s iostream setup) end up in an orphan section the loader never
# runs. Link with a copy that includes them, in priority order.
set(PS4_LINK_SCRIPT_IN ${OPENORBIS}/link.x)
set(PS4_LINK_SCRIPT ${CMAKE_BINARY_DIR}/ps4-link.x)
file(READ ${PS4_LINK_SCRIPT_IN} PS4_LINK_SCRIPT_TEXT)
string(FIND "${PS4_LINK_SCRIPT_TEXT}" "*(.init_array);" PS4_INIT_ARRAY_POS)
if (PS4_INIT_ARRAY_POS EQUAL -1)
    message(FATAL_ERROR "Unexpected ${PS4_LINK_SCRIPT_IN}: no '*(.init_array);' rule to patch")
endif ()
string(REPLACE "*(.init_array);"
    "KEEP(*(SORT_BY_INIT_PRIORITY(.init_array.*))); KEEP(*(.init_array));"
    PS4_LINK_SCRIPT_TEXT "${PS4_LINK_SCRIPT_TEXT}")
# It also only collects plain .data/.tdata/.tbss. Per-symbol sections (.data.<name>: C++ template
# statics and inline variables, libc's stdin/stdout/stderr FILEs, the C++ personality pointer,
# all of Mesa with -fdata-sections) became orphans placed past the end of the data segment's
# file image, so they started out as zeros on the console.
foreach (rule ".data" ".tdata" ".tbss")
    string(FIND "${PS4_LINK_SCRIPT_TEXT}" "*(${rule})" PS4_RULE_POS)
    if (PS4_RULE_POS EQUAL -1)
        message(FATAL_ERROR "Unexpected ${PS4_LINK_SCRIPT_IN}: no '*(${rule})' rule to patch")
    endif ()
    string(REPLACE "*(${rule})" "*(${rule} ${rule}.*)" PS4_LINK_SCRIPT_TEXT "${PS4_LINK_SCRIPT_TEXT}")
endforeach ()
# rpcs3: protobuf's default instances live in their own section, pb_defaults, walked at start up
# from __start_pb_defaults to __stop_pb_defaults. As an orphan section after .data it was cut off
# by create-fself (the OELF's data image ends with .data), so it was zeros on the console and
# protobuf's start up loop over it never ended (black screen, v01.00-01.02). Keep it inside .data,
# with the bounds the linker would have defined.
string(FIND "${PS4_LINK_SCRIPT_TEXT}" "*(.data .data.*)" PS4_DATA_RULE_POS)
if (PS4_DATA_RULE_POS EQUAL -1)
    message(FATAL_ERROR "Unexpected ${PS4_LINK_SCRIPT_IN}: no '*(.data .data.*)' rule for pb_defaults")
endif ()
string(REPLACE "*(.data .data.*)"
    "*(.data .data.*)
		. = ALIGN(8);
		__start_pb_defaults = .;
		KEEP(*(pb_defaults))
		__stop_pb_defaults = .;"
    PS4_LINK_SCRIPT_TEXT "${PS4_LINK_SCRIPT_TEXT}")
# PS4_PGO=generate: the profile's sections (counters, per-function records, names) inside .data
# for the same reason, with the bounds compiler-rt's runtime asks the linker for.
if (PS4_PGO STREQUAL "generate")
    set(_ps4_prf "")
    foreach (sect __llvm_prf_cnts __llvm_prf_data __llvm_prf_names __llvm_prf_vnds __llvm_prf_vns
                  __llvm_prf_vtab __llvm_prf_bits __llvm_covinit)
        string(APPEND _ps4_prf "
		. = ALIGN(8);
		__start_${sect} = .;
		KEEP(*(${sect}))
		__stop_${sect} = .;")
    endforeach ()
    string(REPLACE "		__stop_pb_defaults = .;" "		__stop_pb_defaults = .;${_ps4_prf}"
        PS4_LINK_SCRIPT_TEXT "${PS4_LINK_SCRIPT_TEXT}")
endif ()
# PS4_PGO=use: with a profile clang names the section of the functions it calls hot .text.hot.,
# of those the training run never (or hardly) entered .text.unlikely. (start-up code is
# .text.startup. in any build). The script's one rule for all of .text left each where its
# object file is: the hot code spread over the whole 100 MB of text. In GNU ld's order instead -
# cold, exit, start-up, hot in one piece, then the rest - so what runs all the time shares
# pages (the Jaguar's instruction TLB holds 32 + 512 pages of 4 KiB).
if (PS4_PGO STREQUAL "use")
    string(FIND "${PS4_LINK_SCRIPT_TEXT}" "*(.text .text.*)" PS4_TEXT_RULE_POS)
    if (PS4_TEXT_RULE_POS EQUAL -1)
        message(FATAL_ERROR "Unexpected ${PS4_LINK_SCRIPT_IN}: no '*(.text .text.*)' rule to order")
    endif ()
    string(REPLACE "*(.text .text.*)"
        "*(.text.unlikely .text.unlikely.* .text.split .text.split.* .text.exit .text.exit.*)
		*(.text.startup .text.startup.*)
		__text_hot_start = .;
		*(.text.hot .text.hot.*)
		__text_hot_end = .;
		*(.text .text.*)"
        PS4_LINK_SCRIPT_TEXT "${PS4_LINK_SCRIPT_TEXT}")
endif ()
file(WRITE ${PS4_LINK_SCRIPT} "${PS4_LINK_SCRIPT_TEXT}")
string(REPLACE "${PS4_LINK_SCRIPT_IN}" "${PS4_LINK_SCRIPT}" CMAKE_EXE_LINKER_FLAGS "${CMAKE_EXE_LINKER_FLAGS}")
# A test build's own raw linker options (ld.lld is called directly) - for link-time optimisation,
# which also needs LLVM 21's linker and archiver in place of PacBrew's (LLVM 12 cannot read clang
# 21's bitcode; lld 21 links the plain objects into the same segments, tried 2026-11-30):
#   -DCMAKE_LINKER=/usr/bin/ld.lld-21 -DCMAKE_AR=/usr/bin/llvm-ar-21 -DCMAKE_RANLIB=/usr/bin/llvm-ranlib-21
#   -DPS4_EXTRA_COMPILE_OPTIONS=-flto=thin "-DPS4_EXTRA_LINK_OPTIONS=--lto-O3 -mllvm -pgso=false ..."
if (NOT PS4_LTO_LINK_OPTIONS STREQUAL "")
    string(APPEND CMAKE_EXE_LINKER_FLAGS " ${PS4_LTO_LINK_OPTIONS}")
endif ()
set(PS4_EXTRA_LINK_OPTIONS "" CACHE STRING "A test build's extra ld.lld options (one string)")
if (NOT PS4_EXTRA_LINK_OPTIONS STREQUAL "")
    string(APPEND CMAKE_EXE_LINKER_FLAGS " ${PS4_EXTRA_LINK_OPTIONS}")
    message(STATUS "PS4_EXTRA_LINK_OPTIONS: ${PS4_EXTRA_LINK_OPTIONS}")
endif ()
if (NOT CMAKE_EXE_LINKER_FLAGS MATCHES "ps4-link.x")
    string(APPEND CMAKE_EXE_LINKER_FLAGS " --script ${PS4_LINK_SCRIPT}")
endif ()

# The libc heap can't initialize on retail consoles; route the malloc family to
# port/ps4_runtime.cpp. ps4.cmake links with ld.lld directly, so these are raw linker flags.
# rpcs3: collected in PS4_WRAP_LINK_FLAGS and given to the eboot's target only (ps4_add_eboot):
# in CMAKE_EXE_LINKER_FLAGS they broke every configure-time link check (no runtime in those).
set(PS4_WRAP_LINK_FLAGS "")
foreach (fn malloc free calloc realloc memalign __memalign)
    string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=${fn}")
endforeach ()
# The kernel's pthread_once writes 16 bytes into the headers' 4-byte pthread_once_t
# (port/ps4_runtime.cpp has a replacement).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=pthread_once")
# Large anonymous mmaps go to the system flexible pool, keeping regular flexible memory for Piglet.
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=mmap")
# Unmapping or protecting any part of the program's own image is refused and logged: TTT2 crashed
# with the program's code no longer executable (port/ps4_runtime.cpp, hitsImage).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=munmap --wrap=mprotect --wrap=sceKernelMunmap --wrap=sceKernelMprotect --wrap=sceKernelMtypeprotect")
# Every open() and close() is recorded, to name files left open (port/ps4_crashlog.cpp).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=open --wrap=close")
# CLOCK_MONOTONIC from the time stamp counter instead of a system call (port/ps4_runtime.cpp).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=clock_gettime")
# New threads on all of the app's cores, not just their creator's (port/ps4_runtime.cpp).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=pthread_create")
# Host names through the PS4's resolver: the C library has no DNS on the PS4 (port/ps4_net.cpp).
string(APPEND PS4_WRAP_LINK_FLAGS " --wrap=getaddrinfo --wrap=gethostbyname")

# Program authority ID: the system Piglet (OpenGL ES) only gives a display to processes with a
# system authority ID. This is RetroArch for PS4's value, as used by love-ps4.
set(PS4_PAID "0x3100000000000002" CACHE STRING "Program authority ID of eboot.bin")
set(PS4_AUTH_INFO "000000000000000000000000001C004000FF000000000080000000000000000000000000000000000000008000400040000000000000008000000000000000080040FFFF000000F000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000")

# Mesa's RADV Vulkan driver on GNM (scripts/build-mesa.sh), linked into <target>. Whole archives,
# as Mesa's own shared-library link does: the dispatch tables refer to entry points through weak
# symbols, which don't pull archive members (they'd silently be NULL). libvulkan_radeon.a
# already contains the Vulkan runtime and WSI objects.
set(PS4_MESA_BUILD "$ENV{HOME}/rpcs3-build/build/mesa" CACHE PATH "Mesa PS4 build directory")
function(ps4_link_mesa target)
    set(libs
        src/amd/vulkan/libvulkan_radeon.a src/amd/common/libamd_common.a
        src/amd/compiler/libaco.a src/amd/addrlib/libaddrlib.a src/vulkan/util/libvulkan_util.a
        src/compiler/spirv/libvtn.a src/compiler/nir/libnir.a src/compiler/libcompiler.a
        src/util/libxmlconfig.a src/util/libmesa_util.a src/util/libmesa_util_simd.a
        src/util/libmesa_util_clflush.a src/util/libmesa_util_clflushopt.a src/util/libparson.a
        src/util/blake3/libblake3.a src/c11/impl/libmesa_util_c11.a)
    list(TRANSFORM libs PREPEND "${PS4_MESA_BUILD}/")
    # ps4.cmake links with ld.lld directly: raw linker flags.
    target_link_libraries(${target} PRIVATE --whole-archive ${libs} --no-whole-archive)
endfunction()

# ELF -> <binary dir>/<target>_eboot/eboot.bin (fake SELF), then check the result: PacBrew's
# create-fself (Nov 2024) predates OpenOrbis create-fself 626d440, and depending on the size of
# .data.rel.ro it emits the data PT_LOAD twice, which the console rejects at launch
# ("CE-41839-5", LNC 0x80aa001a).
function(ps4_add_eboot target)
    separate_arguments(_wraps UNIX_COMMAND "${PS4_WRAP_LINK_FLAGS}")
    target_link_options(${target} PRIVATE ${_wraps})
    if (PS4_PGO STREQUAL "generate")
        # (ld.lld is called directly: no compiler driver to add the profile runtime)
        target_link_libraries(${target} PRIVATE ${PS4_PGO_RUNTIME})
    endif ()
    set(out_dir ${CMAKE_CURRENT_BINARY_DIR}/${target}_eboot)
    add_custom_command(
        OUTPUT ${out_dir}/eboot.bin
        COMMAND ${CMAKE_COMMAND} -E make_directory ${out_dir}
        COMMAND ${CMAKE_COMMAND} -E env OO_PS4_TOOLCHAIN=${OPENORBIS}
            ${OPENORBIS}/bin/create-fself -in=$<TARGET_FILE:${target}>
            -out=${out_dir}/${target}.oelf --eboot ${out_dir}/eboot.bin
            --paid ${PS4_PAID} --authinfo ${PS4_AUTH_INFO}
        COMMAND ${CMAKE_COMMAND} -DOELF=${out_dir}/${target}.oelf
            -P ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/check-oelf.cmake
        COMMAND python3 ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/check-oelf-data.py ${out_dir}/${target}.oelf
        DEPENDS ${target}
        VERBATIM)
    add_custom_target(${target}_eboot ALL DEPENDS ${out_dir}/eboot.bin)
endfunction()
