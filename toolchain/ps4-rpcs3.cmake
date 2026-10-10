# Toolchain for RPCS3 on PS4 (rpcs3): DolphinPS4/Crema's love-ps4-style modern toolchain (clang 21 +
# libc++ 21, ld.lld called directly, OpenOrbis CRT/libc), plus this port's sysroot (Crema's
# libraries, FFmpeg, LLVM 21) on the find path ahead of PacBrew's.
include(${CMAKE_CURRENT_LIST_DIR}/ps4-love-modern.cmake)

list(PREPEND CMAKE_FIND_ROOT_PATH ${PS4_SYSROOT})
set(CMAKE_TRY_COMPILE_PLATFORM_VARIABLES ${CMAKE_TRY_COMPILE_PLATFORM_VARIABLES} CMAKE_FIND_ROOT_PATH)
# Our sysroot's headers instead of PacBrew's port libraries (usr/include has an old fmt, SDL2, ...):
# a -I there would be searched before any -isystem directory.
# As system headers (-isystem, ahead of the OpenOrbis C headers): RPCS3 builds with
# -Werror=old-style-cast, which zlib's and FFmpeg's macros would trip through a -I directory.
foreach(_lang C CXX ASM)
    string(REPLACE "-I${OPENORBIS}/usr/include" ""
           CMAKE_${_lang}_FLAGS_INIT "${CMAKE_${_lang}_FLAGS_INIT}")
    string(REPLACE "-isystem ${OPENORBIS}/include" "-isystem ${PS4_SYSROOT}/include -isystem ${OPENORBIS}/include"
           CMAKE_${_lang}_FLAGS_INIT "${CMAKE_${_lang}_FLAGS_INIT}")
endforeach()

# PacBrew's ps4.cmake defines the macro PS4, which turns LLVM's llvm::Triple::PS4 (an OS enumerator
# in TargetParser/Triple.h) into "1". Code tests __ORBIS__ / __PS4__ instead.
foreach(_lang C CXX ASM)
    string(REPLACE "-DPS4 " "" CMAKE_${_lang}_FLAGS_INIT "${CMAKE_${_lang}_FLAGS_INIT}")
endforeach()
