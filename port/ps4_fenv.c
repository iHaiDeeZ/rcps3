// A working <fenv.h> for the PS4 eboot.
//
// The OpenOrbis libc.a we link has musl's fallback fenv.c for targets without an fenv
// implementation: fesetround, fegetround, feclearexcept, fetestexcept, fegetenv and fesetenv
// return 0 and touch nothing. RPCS3 starts every SPU thread with std::fesetround(FE_TOWARDZERO)
// (the SPU's float unit truncates), so the SPU threads kept round-to-nearest, and both SPU
// recompilers count leading zeros (CLZ, without AVX-512) from the exponent of an int-to-float
// conversion that is only right when it truncates: CLZ(0x7fffffff) came out 0 instead of 1.
// SPURS's taskset policy module saves a waiting task's local storage in runs of 2 KiB blocks it
// measures with CLZ; a run of length 0 never ended, and Tekken 6 and MGS4 hung with one SPU
// spinning there. These definitions (musl's x86_64 fenv.s, in C) take precedence over the
// archive members for the whole executable, Mesa and LLVM included.

#include <fenv.h>

#define PS4_FENV __attribute__((used))

static inline unsigned ps4_stmxcsr(void)
{
  unsigned csr;
  __asm__ volatile("stmxcsr %0" : "=m"(csr));
  return csr;
}

static inline void ps4_ldmxcsr(unsigned csr)
{
  __asm__ volatile("ldmxcsr %0" : : "m"(csr));
}

static inline unsigned ps4_fnstsw(void)
{
  unsigned short sw;
  __asm__ volatile("fnstsw %0" : "=a"(sw));
  return sw;
}

// The exception flags live in the MXCSR: fnclex clears all x87 flags, so the ones not asked for
// move over to the MXCSR first
PS4_FENV int feclearexcept(int excepts)
{
  excepts &= FE_ALL_EXCEPT;
  const unsigned sw = ps4_fnstsw() & FE_ALL_EXCEPT;
  if (sw & excepts)
    __asm__ volatile("fnclex");
  ps4_ldmxcsr((ps4_stmxcsr() | sw) & ~(unsigned)excepts);
  return 0;
}

PS4_FENV int feraiseexcept(int excepts)
{
  ps4_ldmxcsr(ps4_stmxcsr() | (excepts & FE_ALL_EXCEPT));
  return 0;
}

PS4_FENV int fetestexcept(int excepts)
{
  return (int)((ps4_fnstsw() | ps4_stmxcsr()) & (unsigned)(excepts & FE_ALL_EXCEPT));
}

// FE_* rounding values are the x87 control word's bits 10-11; the MXCSR has them at 13-14
PS4_FENV int fegetround(void)
{
  return (int)((ps4_stmxcsr() >> 3) & 0xc00);
}

PS4_FENV int __fesetround(int r)
{
  unsigned short cw;
  __asm__ volatile("fnstcw %0" : "=m"(cw));
  cw = (unsigned short)((cw & ~0xc00) | r);
  __asm__ volatile("fldcw %0" : : "m"(cw));
  ps4_ldmxcsr((ps4_stmxcsr() & ~0x6000u) | ((unsigned)r << 3));
  return 0;
}

PS4_FENV int fesetround(int r)
{
  if (r != FE_TONEAREST && r != FE_DOWNWARD && r != FE_UPWARD && r != FE_TOWARDZERO)
    return -1;
  return __fesetround(r);
}

PS4_FENV int fegetenv(fenv_t* envp)
{
  __asm__ volatile("fnstenv %0" : "=m"(*envp));
  envp->__mxcsr = ps4_stmxcsr();
  return 0;
}

PS4_FENV int fesetenv(const fenv_t* envp)
{
  if (envp == FE_DFL_ENV)
  {
    fenv_t dfl = {0};
    dfl.__control_word = 0x37f;
    dfl.__tags = 0xffff;
    __asm__ volatile("fldenv %0" : : "m"(dfl));
    ps4_ldmxcsr(0x1f80);
    return 0;
  }

  __asm__ volatile("fldenv %0" : : "m"(*envp));
  ps4_ldmxcsr(envp->__mxcsr);
  return 0;
}
