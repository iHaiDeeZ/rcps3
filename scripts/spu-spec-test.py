#!/usr/bin/env python3
# Which LQR loads the SPU mask speculation takes (SPUHLE.cpp, ps4_spu_spec_candidates), without a console:
# builds a host test around that function's real source and runs it over SPU cache files
# (/data/rpcs3/cache/cache/<title>/ppu-...-EBOOT.BIN/spu-mega-v1-tane.dat, fetched over FTP).
#   python3 spu-spec-test.py <cache.dat> [...]      (in WSL: needs clang++-21 and the build tree)
import io, os, re, subprocess, sys, tempfile

src = io.open(os.path.expanduser("~/rpcs3-build/src/rpcs3/rpcs3/Emu/Cell/SPUHLE.cpp"), encoding="utf-8").read().replace("\r\n", "\n")
start = src.index("std::vector<std::pair<u32, s32>> ps4_spu_spec_candidates(const spu_program& func)")
end = src.index("\n}\n", start) + 3
body = src[start:end]

test = r"""
#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>
#include <utility>
using u8 = uint8_t; using u16 = uint16_t; using u32 = uint32_t; using s16 = int16_t; using s32 = int32_t;
template <typename T> struct be_t { u32 raw; operator u32() const { return __builtin_bswap32(raw); } };
template <typename C> u32 size32(const C& c) { return static_cast<u32>(c.size()); }
struct spu_program { u32 entry_point; u32 lower_bound; std::vector<u32> data; };
""" + body + r"""
int main(int argc, char** argv)
{
	for (int a = 1; a < argc; a++)
	{
		FILE* f = fopen(argv[a], "rb");
		fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
		std::vector<u8> d(n); fread(d.data(), 1, n, f); fclose(f);
		u32 progs = 0, with = 0, loads = 0;
		for (long pos = 0; pos + 8 <= n;)
		{
			const u32 size = d[pos + 2] << 8 | d[pos + 3];
			const u32 addr = d[pos + 4] << 24 | d[pos + 5] << 16 | d[pos + 6] << 8 | d[pos + 7];
			spu_program p; p.entry_point = addr; p.lower_bound = addr; p.data.resize(size);
			std::memcpy(p.data.data(), d.data() + pos + 8, size * 4);
			const auto c = ps4_spu_spec_candidates(p);
			progs++; with += !c.empty(); loads += c.size();
			if (addr == 0x45c0 || addr == 0xb7f0)
				for (auto& [at, off] : c) printf("  0x%05x: load at 0x%05x of 0x%05x (offset %d)\n", addr, at, (addr + off) & 0x3fff0, off);
			pos += 8 + size * 4;
		}
		printf("%s: %u programs, %u loads in %u programs\n", argv[a], progs, loads, with);
	}
}
"""
d = tempfile.mkdtemp()
io.open(d + "/t.cpp", "w").write(test)
subprocess.check_call(["clang++-21", "-std=c++20", "-O1", "-Wall", "-Wno-unused-variable", "-o", d + "/t", d + "/t.cpp"])
subprocess.check_call([d + "/t"] + sys.argv[1:])
