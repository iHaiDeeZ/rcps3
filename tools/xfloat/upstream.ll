target triple = "x86_64-scei-ps4"

define <4 x double> @x2d(<4 x i32> %val) {
  %x = zext <4 x i32> %val to <4 x i64>
  %a0 = and <4 x i64> %x, <i64 2147483648, i64 2147483648, i64 2147483648, i64 2147483648>
  %s = shl <4 x i64> %a0, <i64 32, i64 32, i64 32, i64 32>
  %a = and <4 x i64> %x, <i64 2147483647, i64 2147483647, i64 2147483647, i64 2147483647>
  %ad = add <4 x i64> %a, <i64 7516192768, i64 7516192768, i64 7516192768, i64 7516192768>
  %m = shl <4 x i64> %ad, <i64 29, i64 29, i64 29, i64 29>
  %c = icmp sgt <4 x i64> %a, <i64 8388607, i64 8388607, i64 8388607, i64 8388607>
  %r = select <4 x i1> %c, <4 x i64> %m, <4 x i64> zeroinitializer
  %f = or <4 x i64> %s, %r
  %d = bitcast <4 x i64> %f to <4 x double>
  ret <4 x double> %d
}

define <4 x i32> @d2x(<4 x double> %val) {
  %d = bitcast <4 x double> %val to <4 x i64>
  %l = lshr <4 x i64> %d, <i64 32, i64 32, i64 32, i64 32>
  %s = and <4 x i64> %l, <i64 2147483648, i64 2147483648, i64 2147483648, i64 2147483648>
  %l2 = lshr <4 x i64> %d, <i64 29, i64 29, i64 29, i64 29>
  %m = xor <4 x i64> %l2, <i64 1073741824, i64 1073741824, i64 1073741824, i64 1073741824>
  %m2 = and <4 x i64> %m, <i64 2147483647, i64 2147483647, i64 2147483647, i64 2147483647>
  %r = or <4 x i64> %m2, %s
  %nz = icmp ne <4 x i64> %d, zeroinitializer
  %sel = select <4 x i1> %nz, <4 x i64> %r, <4 x i64> zeroinitializer
  %t = trunc <4 x i64> %sel to <4 x i32>
  ret <4 x i32> %t
}

define <4 x double> @xind(<4 x double> %val) {
  %d = bitcast <4 x double> %val to <4 x i64>
  %s = and <4 x i64> %d, <i64 -9223372036854775808, i64 -9223372036854775808, i64 -9223372036854775808, i64 -9223372036854775808>
  %ai = and <4 x i64> %d, <i64 9223372036317904896, i64 9223372036317904896, i64 9223372036317904896, i64 9223372036317904896>
  %a = bitcast <4 x i64> %ai to <4 x double>
  %n = fcmp olt <4 x double> %a, <double 0x47ffffffe0000000, double 0x47ffffffe0000000, double 0x47ffffffe0000000, double 0x47ffffffe0000000>
  %z = fcmp olt <4 x double> %a, <double 0x3810000000000000, double 0x3810000000000000, double 0x3810000000000000, double 0x3810000000000000>
  %cs = select <4 x i1> %n, <4 x double> %a, <4 x double> <double 0x47ffffffe0000000, double 0x47ffffffe0000000, double 0x47ffffffe0000000, double 0x47ffffffe0000000>
  %c = bitcast <4 x double> %cs to <4 x i64>
  %o = or <4 x i64> %c, %s
  %od = bitcast <4 x i64> %o to <4 x double>
  %res = select <4 x i1> %z, <4 x double> zeroinitializer, <4 x double> %od
  ret <4 x double> %res
}

define <4 x double> @fm_acc(<4 x double> %a, <4 x double> %b) {
  %p = fmul <4 x double> %a, %b
  %r = call <4 x double> @xind(<4 x double> %p)
  ret <4 x double> %r
}
