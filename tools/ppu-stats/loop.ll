; A five-instruction PPU loop (sum of a big-endian word array):
;   L: lwzx r0, r9, r11 ; addi r11, r11, 4 ; add r3, r3, r0 ; cmpw cr7, r11, r10 ; bne cr7, L
; (a) as RPCS3's PPUTranslator emits it: the block is its own function, the branch back is a tail call to itself,
;     every register lives in ppu_thread across it
; (b) the same loop inside one LLVM function: registers are values, written back where the loop is left
target triple = "x86_64-unknown-freebsd12"

declare ghccc void @__next(ptr, ptr, i64, ptr, i64, i64, i64)
declare void @__check(ptr, i64)
declare i32 @llvm.bswap.i32(i32)

define ghccc void @loop_block(ptr %exec, ptr noalias %thread, i64 %seg0, ptr %base, i64 %r0, i64 %r1, i64 %r2) nounwind {
__entry:
  %state.p = getelementptr i8, ptr %thread, i64 20
  %state = load volatile i32, ptr %state.p, align 4
  %z = icmp eq i32 %state, 0
  br i1 %z, label %__body, label %__test, !prof !0

__test:
  %old = atomicrmw or ptr %state.p, i32 4 acq_rel, align 4
  tail call void @__check(ptr %thread, i64 4096)
  ret void

__body:
  %r9.p = getelementptr i8, ptr %thread, i64 96
  %r9 = load i64, ptr %r9.p, align 8
  %r11.p = getelementptr i8, ptr %thread, i64 112
  %r11 = load i64, ptr %r11.p, align 8
  %a = add i64 %r9, %r11
  %m = getelementptr i8, ptr %base, i64 %a
  %v = load volatile i32, ptr %m, align 1
  %vs = call i32 @llvm.bswap.i32(i32 %v)
  %r0n = zext i32 %vs to i64
  %r11n = add i64 %r11, 4
  %r3.p = getelementptr i8, ptr %thread, i64 48
  %r3 = load i64, ptr %r3.p, align 8
  %r3n = add i64 %r3, %r0n
  %r10.p = getelementptr i8, ptr %thread, i64 104
  %r10 = load i64, ptr %r10.p, align 8
  %c1 = trunc i64 %r11n to i32
  %c2 = trunc i64 %r10 to i32
  %lt = icmp slt i32 %c1, %c2
  %gt = icmp sgt i32 %c1, %c2
  %eq = icmp eq i32 %c1, %c2
  %so.p = getelementptr i8, ptr %thread, i64 1144
  %so = load i1, ptr %so.p, align 1
  %r0.p = getelementptr i8, ptr %thread, i64 24
  store i64 %r0n, ptr %r0.p, align 8
  store i64 %r11n, ptr %r11.p, align 8
  store i64 %r3n, ptr %r3.p, align 8
  %cr28 = getelementptr i8, ptr %thread, i64 1084
  store i1 %lt, ptr %cr28, align 1
  %cr29 = getelementptr i8, ptr %thread, i64 1085
  store i1 %gt, ptr %cr29, align 1
  %cr30 = getelementptr i8, ptr %thread, i64 1086
  store i1 %eq, ptr %cr30, align 1
  %cr31 = getelementptr i8, ptr %thread, i64 1087
  store i1 %so, ptr %cr31, align 1
  br i1 %eq, label %__next, label %__cond

__cond:
  tail call ghccc void @loop_block(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void

__next:
  tail call ghccc void @__next(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void
}

define ghccc void @loop_region(ptr %exec, ptr noalias %thread, i64 %seg0, ptr %base, i64 %r0, i64 %r1, i64 %r2) nounwind {
__entry:
  %state.p = getelementptr i8, ptr %thread, i64 20
  %r9.p = getelementptr i8, ptr %thread, i64 96
  %r9 = load i64, ptr %r9.p, align 8
  %r11.p = getelementptr i8, ptr %thread, i64 112
  %r11.0 = load i64, ptr %r11.p, align 8
  %r3.p = getelementptr i8, ptr %thread, i64 48
  %r3.0 = load i64, ptr %r3.p, align 8
  %r10.p = getelementptr i8, ptr %thread, i64 104
  %r10 = load i64, ptr %r10.p, align 8
  %c2 = trunc i64 %r10 to i32
  %r0.p = getelementptr i8, ptr %thread, i64 24
  br label %__loop

__loop:
  %r11 = phi i64 [ %r11.0, %__entry ], [ %r11n, %__latch ]
  %r3 = phi i64 [ %r3.0, %__entry ], [ %r3n, %__latch ]
  %a = add i64 %r9, %r11
  %m = getelementptr i8, ptr %base, i64 %a
  %v = load volatile i32, ptr %m, align 1
  %vs = call i32 @llvm.bswap.i32(i32 %v)
  %r0n = zext i32 %vs to i64
  %r11n = add i64 %r11, 4
  %r3n = add i64 %r3, %r0n
  %c1 = trunc i64 %r11n to i32
  %eq = icmp eq i32 %c1, %c2
  br i1 %eq, label %__exit, label %__latch

__latch:
  ; the branch back: the thread's state is still looked at once a turn
  %state = load volatile i32, ptr %state.p, align 4
  %z = icmp eq i32 %state, 0
  br i1 %z, label %__loop, label %__test, !prof !0

__test:
  ; leaving for the check: the registers go back to ppu_thread first
  store i64 %r0n, ptr %r0.p, align 8
  store i64 %r11n, ptr %r11.p, align 8
  store i64 %r3n, ptr %r3.p, align 8
  %old = atomicrmw or ptr %state.p, i32 4 acq_rel, align 4
  tail call void @__check(ptr %thread, i64 4096)
  ret void

__exit:
  %lt = icmp slt i32 %c1, %c2
  %gt = icmp sgt i32 %c1, %c2
  %so.p = getelementptr i8, ptr %thread, i64 1144
  %so = load i1, ptr %so.p, align 1
  store i64 %r0n, ptr %r0.p, align 8
  store i64 %r11n, ptr %r11.p, align 8
  store i64 %r3n, ptr %r3.p, align 8
  %cr28 = getelementptr i8, ptr %thread, i64 1084
  store i1 %lt, ptr %cr28, align 1
  %cr29 = getelementptr i8, ptr %thread, i64 1085
  store i1 %gt, ptr %cr29, align 1
  %cr30 = getelementptr i8, ptr %thread, i64 1086
  store i1 true, ptr %cr30, align 1
  %cr31 = getelementptr i8, ptr %thread, i64 1087
  store i1 %so, ptr %cr31, align 1
  tail call ghccc void @__next(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void
}

!0 = !{!"branch_weights", i32 666, i32 1}
