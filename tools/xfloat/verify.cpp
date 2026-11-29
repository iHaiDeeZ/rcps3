// Old (RPCS3) and new (32-bit lanes) forms of the accurate xfloat conversions, compared bit for bit.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>
#include <atomic>
typedef uint64_t u64; typedef uint32_t u32; typedef int64_t s64; typedef int32_t s32;

static inline u64 x2d_old(u32 val)
{
	const u64 x = val;
	const u64 s = (x & 0x80000000ull) << 32;
	const u64 a = x & 0x7fffffffull;
	const u64 m = (a + 0x1c0000000ull) << 29;
	const u64 r = (s64)a > (s64)0x7fffff ? m : 0;
	return s | r;
}
static inline u64 x2d_new(u32 val)
{
	const u32 a = val & 0x7fffffffu;
	const u32 cm = (s32)a > (s32)0x7fffff ? ~0u : 0u;
	const u32 hi = (((a >> 3) + 0x38000000u) & cm) | (val & 0x80000000u);
	const u32 lo = (a << 29) & cm;
	return ((u64)hi << 32) | lo;
}
static inline u32 d2x_old(u64 d)
{
	const u64 s = (d >> 32) & 0x80000000ull;
	const u64 m = (d >> 29) ^ 0x40000000ull;
	const u64 r = (m & 0x7fffffffull) | s;
	return (u32)(d != 0 ? r : 0);
}
static inline u32 d2x_new(u64 d)
{
	const u32 lo = (u32)d, hi = (u32)(d >> 32);
	const u32 r = ((((hi << 3) | (lo >> 29)) ^ 0x40000000u) & 0x7fffffffu) | (hi & 0x80000000u);
	return (hi | lo) != 0 ? r : 0;
}
static inline u64 mask_old(u32 val)
{
	const u64 d = val;
	const u64 s = (d & 0x80000000ull) << 32;
	const u64 e = (u64)((s64)(d << 33) >> 4) >> 1;
	return s | e;
}
static inline u64 mask_new(u32 val)
{
	const u32 lo = val << 28;
	const u32 u = (u32)((s32)(val << 1) >> 5);
	const u32 hi = (u & 0x7fffffffu) | (val & 0x80000000u);
	return ((u64)hi << 32) | lo;
}
int main()
{
	const unsigned n = std::thread::hardware_concurrency() ? std::thread::hardware_concurrency() : 4;
	std::atomic<u64> bad{0}, done{0};
	std::vector<std::thread> th;
	for (unsigned t = 0; t < n; t++) th.emplace_back([&, t]
	{
		u64 b = 0, c = 0;
		// every 32-bit input: xfloat -> double, the mask, and the round trip back
		for (u64 v = t; v < 0x100000000ull; v += n)
		{
			const u32 x = (u32)v;
			const u64 d0 = x2d_old(x), d1 = x2d_new(x);
			b += d0 != d1;
			b += mask_old(x) != mask_new(x);
			b += d2x_old(d0) != d2x_new(d0);
			// doubles as the clamp leaves them and others: this high word with eight low words
			for (u32 k = 0; k < 8; k++)
			{
				const u64 d = (v << 32) | ((u64)k << 29) | (k * 0x1234567u & 0x1fffffffu);
				b += d2x_old(d) != d2x_new(d);
				const u64 e = (v << 32) | ((u64)k << 29);
				b += d2x_old(e) != d2x_new(e);
			}
			c += 19;
		}
		// random 64-bit patterns
		u64 s = 0x9e3779b97f4a7c15ull * (t + 1);
		for (u64 i = 0; i < 400000000ull; i++)
		{
			s ^= s << 13; s ^= s >> 7; s ^= s << 17;
			b += d2x_old(s) != d2x_new(s);
		}
		c += 400000000ull;
		bad += b; done += c;
	});
	for (auto& x : th) x.join();
	printf("%llu comparisons, %llu differences\n", (unsigned long long)done.load(), (unsigned long long)bad.load());
	return bad.load() != 0;
}
