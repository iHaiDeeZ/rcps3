; AltiVec constructs as RPCS3's PPUTranslator builds them, for llc/llvm-mca -mcpu=btver2
target triple = "x86_64-unknown-freebsd12"

; VMADDFP without host FMA: "Emulated FMA via double precision" (PPUTranslator::VMADDFP) + VecHandleDenormal
define <4 x float> @vmaddfp_as_emitted(<4 x float> %a, <4 x float> %b, <4 x float> %c, ptr %thread) nounwind {
  %xa = fpext <4 x float> %a to <4 x double>
  %xb = fpext <4 x float> %b to <4 x double>
  %xc = fpext <4 x float> %c to <4 x double>
  %m = fmul <4 x double> %xa, %xc
  %r = fadd <4 x double> %m, %xb
  %f = fptrunc <4 x double> %r to <4 x float>
  %bits = bitcast <4 x float> %f to <4 x i32>
  %jm.p = getelementptr i8, ptr %thread, i64 1168
  %jm = load i32, ptr %jm.p, align 4
  %jm0 = insertelement <4 x i32> poison, i32 %jm, i64 0
  %jmv = shufflevector <4 x i32> %jm0, <4 x i32> poison, <4 x i32> zeroinitializer
  %and = and <4 x i32> %bits, %jmv
  %isz = icmp eq <4 x i32> %and, zeroinitializer
  %sx = sext <4 x i1> %isz to <4 x i32>
  %nz = lshr <4 x i32> %sx, <i32 1, i32 1, i32 1, i32 1>
  %nnz = xor <4 x i32> %nz, <i32 -1, i32 -1, i32 -1, i32 -1>
  %res = and <4 x i32> %nnz, %bits
  %out = bitcast <4 x i32> %res to <4 x float>
  ret <4 x float> %out
}

; the same with a single-precision multiply and add (what the port's SPU FMA does since v01.46)
define <4 x float> @vmaddfp_mul_add(<4 x float> %a, <4 x float> %b, <4 x float> %c, ptr %thread) nounwind {
  %m = fmul <4 x float> %a, %c
  %f = fadd <4 x float> %m, %b
  %bits = bitcast <4 x float> %f to <4 x i32>
  %jm.p = getelementptr i8, ptr %thread, i64 1168
  %jm = load i32, ptr %jm.p, align 4
  %jm0 = insertelement <4 x i32> poison, i32 %jm, i64 0
  %jmv = shufflevector <4 x i32> %jm0, <4 x i32> poison, <4 x i32> zeroinitializer
  %and = and <4 x i32> %bits, %jmv
  %isz = icmp eq <4 x i32> %and, zeroinitializer
  %sx = sext <4 x i1> %isz to <4 x i32>
  %nz = lshr <4 x i32> %sx, <i32 1, i32 1, i32 1, i32 1>
  %nnz = xor <4 x i32> %nz, <i32 -1, i32 -1, i32 -1, i32 -1>
  %res = and <4 x i32> %nnz, %bits
  %out = bitcast <4 x i32> %res to <4 x float>
  ret <4 x float> %out
}

; LVX: aligned load + byte reversal; STVX: byte reversal + store
define <16 x i8> @lvx(ptr %p) nounwind {
  %v = load volatile <16 x i8>, ptr %p, align 16
  %r = shufflevector <16 x i8> %v, <16 x i8> poison, <16 x i32> <i32 15, i32 14, i32 13, i32 12, i32 11, i32 10, i32 9, i32 8, i32 7, i32 6, i32 5, i32 4, i32 3, i32 2, i32 1, i32 0>
  ret <16 x i8> %r
}

declare <16 x i8> @llvm.x86.ssse3.pshuf.b.128(<16 x i8>, <16 x i8>)

; VPERM, two sources (PPUTranslator::VPERM, the path without AVX-512): select(c << 3 >= 0, pshufb(a, i), pshufb(b, i)), i = ~c & 0x1f
define <16 x i8> @vperm(<16 x i8> %a, <16 x i8> %b, <16 x i8> %c) nounwind {
  %nc = xor <16 x i8> %c, <i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1, i8 -1>
  %i = and <16 x i8> %nc, <i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31, i8 31>
  %sa = call <16 x i8> @llvm.x86.ssse3.pshuf.b.128(<16 x i8> %a, <16 x i8> %i)
  %sb = call <16 x i8> @llvm.x86.ssse3.pshuf.b.128(<16 x i8> %b, <16 x i8> %i)
  %sh = shl <16 x i8> %c, <i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3, i8 3>
  %ge = icmp sge <16 x i8> %sh, zeroinitializer
  %r = select <16 x i1> %ge, <16 x i8> %sa, <16 x i8> %sb
  ret <16 x i8> %r
}

; a big-endian word load and store (lwz / stw)
declare i32 @llvm.bswap.i32(i32)
define i32 @lwz(ptr %base, i64 %addr) nounwind {
  %p = getelementptr i8, ptr %base, i64 %addr
  %v = load volatile i32, ptr %p, align 1
  %s = call i32 @llvm.bswap.i32(i32 %v)
  ret i32 %s
}
define void @stw(ptr %base, i64 %addr, i32 %val) nounwind {
  %p = getelementptr i8, ptr %base, i64 %addr
  %s = call i32 @llvm.bswap.i32(i32 %val)
  store volatile i32 %s, ptr %p, align 1
  ret void
}
