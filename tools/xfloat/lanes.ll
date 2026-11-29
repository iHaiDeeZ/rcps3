target triple = "x86_64-scei-ps4"

define <4 x double> @x2d_new(<4 x i32> %val) {
  %a = and <4 x i32> %val, <i32 2147483647, i32 2147483647, i32 2147483647, i32 2147483647>
  %c = icmp sgt <4 x i32> %a, <i32 8388607, i32 8388607, i32 8388607, i32 8388607>
  %cm = sext <4 x i1> %c to <4 x i32>
  %h0 = lshr <4 x i32> %a, <i32 3, i32 3, i32 3, i32 3>
  %h1 = add <4 x i32> %h0, <i32 939524096, i32 939524096, i32 939524096, i32 939524096>
  %h2 = and <4 x i32> %h1, %cm
  %sg = and <4 x i32> %val, <i32 -2147483648, i32 -2147483648, i32 -2147483648, i32 -2147483648>
  %hi = or <4 x i32> %h2, %sg
  %l0 = shl <4 x i32> %a, <i32 29, i32 29, i32 29, i32 29>
  %lo = and <4 x i32> %l0, %cm
  %i = shufflevector <4 x i32> %lo, <4 x i32> %hi, <8 x i32> <i32 0, i32 4, i32 1, i32 5, i32 2, i32 6, i32 3, i32 7>
  %d = bitcast <8 x i32> %i to <4 x double>
  ret <4 x double> %d
}

define <4 x i32> @d2x_new(<4 x double> %val) {
  %w = bitcast <4 x double> %val to <8 x i32>
  %lo = shufflevector <8 x i32> %w, <8 x i32> poison, <4 x i32> <i32 0, i32 2, i32 4, i32 6>
  %hi = shufflevector <8 x i32> %w, <8 x i32> poison, <4 x i32> <i32 1, i32 3, i32 5, i32 7>
  %r0 = shl <4 x i32> %hi, <i32 3, i32 3, i32 3, i32 3>
  %r1 = lshr <4 x i32> %lo, <i32 29, i32 29, i32 29, i32 29>
  %r2 = or <4 x i32> %r0, %r1
  %r3 = xor <4 x i32> %r2, <i32 1073741824, i32 1073741824, i32 1073741824, i32 1073741824>
  %r4 = and <4 x i32> %r3, <i32 2147483647, i32 2147483647, i32 2147483647, i32 2147483647>
  %sg = and <4 x i32> %hi, <i32 -2147483648, i32 -2147483648, i32 -2147483648, i32 -2147483648>
  %r5 = or <4 x i32> %r4, %sg
  %o = or <4 x i32> %hi, %lo
  %nz = icmp ne <4 x i32> %o, zeroinitializer
  %res = select <4 x i1> %nz, <4 x i32> %r5, <4 x i32> zeroinitializer
  ret <4 x i32> %res
}

define <4 x i64> @mask_old(<4 x i32> %val) {
  %d = zext <4 x i32> %val to <4 x i64>
  %a = and <4 x i64> %d, <i64 2147483648, i64 2147483648, i64 2147483648, i64 2147483648>
  %s = shl <4 x i64> %a, <i64 32, i64 32, i64 32, i64 32>
  %e0 = shl <4 x i64> %d, <i64 33, i64 33, i64 33, i64 33>
  %e1 = ashr <4 x i64> %e0, <i64 4, i64 4, i64 4, i64 4>
  %e = lshr <4 x i64> %e1, <i64 1, i64 1, i64 1, i64 1>
  %r = or <4 x i64> %s, %e
  ret <4 x i64> %r
}

define <4 x i64> @mask_new(<4 x i32> %val) {
  %lo = shl <4 x i32> %val, <i32 28, i32 28, i32 28, i32 28>
  %t = shl <4 x i32> %val, <i32 1, i32 1, i32 1, i32 1>
  %u = ashr <4 x i32> %t, <i32 5, i32 5, i32 5, i32 5>
  %u2 = and <4 x i32> %u, <i32 2147483647, i32 2147483647, i32 2147483647, i32 2147483647>
  %sg = and <4 x i32> %val, <i32 -2147483648, i32 -2147483648, i32 -2147483648, i32 -2147483648>
  %hi = or <4 x i32> %u2, %sg
  %i = shufflevector <4 x i32> %lo, <4 x i32> %hi, <8 x i32> <i32 0, i32 4, i32 1, i32 5, i32 2, i32 6, i32 3, i32 7>
  %d = bitcast <8 x i32> %i to <4 x i64>
  ret <4 x i64> %d
}
