; One PPU basic block as RPCS3's PPUTranslator emits it (Tekken 6, 0x23601c):
;   lwz r0, 0x68(r25) ; cmpwi cr7, r0, 16 ; stw r3, 0x64(r25) ; bne cr7, 0x236184
; ppu_thread offsets as in the PC build's objects: state 0x14, gpr 0x18 + 8n, cr bits 0x420 + n, lr 0x460, xer.so 0x478
target triple = "x86_64-unknown-freebsd12"

declare ghccc void @__0x236030(ptr, ptr, i64, ptr, i64, i64, i64)
declare ghccc void @__0x236184(ptr, ptr, i64, ptr, i64, i64, i64)
declare void @__check(ptr, i64)
declare i32 @llvm.bswap.i32(i32)

define ghccc void @__0x23601c(ptr %exec, ptr noalias %thread, i64 %seg0, ptr %base, i64 %r0, i64 %r1, i64 %r2) nounwind {
__entry:
  %state.p = getelementptr i8, ptr %thread, i64 20
  %state = load volatile i32, ptr %state.p, align 4
  %z = icmp eq i32 %state, 0
  br i1 %z, label %__body, label %__test, !prof !0

__test:
  %old = atomicrmw or ptr %state.p, i32 4 acq_rel, align 4
  tail call void @__check(ptr %thread, i64 2318364)
  ret void

__body:
  %r25.p = getelementptr i8, ptr %thread, i64 224
  %r25 = load i64, ptr %r25.p, align 8
  %a1 = add i64 %r25, 104
  %m1 = getelementptr i8, ptr %base, i64 %a1
  %v = load volatile i32, ptr %m1, align 1
  %vs = call i32 @llvm.bswap.i32(i32 %v)
  %r0n = zext i32 %vs to i64
  %lt = icmp slt i32 %vs, 16
  %gt = icmp sgt i32 %vs, 16
  %eq = icmp eq i32 %vs, 16
  %so.p = getelementptr i8, ptr %thread, i64 1144
  %so = load i1, ptr %so.p, align 1
  %r3.p = getelementptr i8, ptr %thread, i64 48
  %r3 = load i64, ptr %r3.p, align 8
  %r3t = trunc i64 %r3 to i32
  %r3s = call i32 @llvm.bswap.i32(i32 %r3t)
  %a2 = add i64 %r25, 100
  %m2 = getelementptr i8, ptr %base, i64 %a2
  store volatile i32 %r3s, ptr %m2, align 1
  %r0.p = getelementptr i8, ptr %thread, i64 24
  store i64 %r0n, ptr %r0.p, align 8
  %cr28 = getelementptr i8, ptr %thread, i64 1084
  store i1 %lt, ptr %cr28, align 1
  %cr29 = getelementptr i8, ptr %thread, i64 1085
  store i1 %gt, ptr %cr29, align 1
  %cr30 = getelementptr i8, ptr %thread, i64 1086
  store i1 %eq, ptr %cr30, align 1
  %cr31 = getelementptr i8, ptr %thread, i64 1087
  store i1 %so, ptr %cr31, align 1
  br i1 %eq, label %__next, label %__cond

__next:
  tail call ghccc void @__0x236030(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void

__cond:
  tail call ghccc void @__0x236184(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void
}

; The same block without the state check (no call in it at all)
define ghccc void @nocheck_0x23601c(ptr %exec, ptr noalias %thread, i64 %seg0, ptr %base, i64 %r0, i64 %r1, i64 %r2) nounwind {
__body:
  %r25.p = getelementptr i8, ptr %thread, i64 224
  %r25 = load i64, ptr %r25.p, align 8
  %a1 = add i64 %r25, 104
  %m1 = getelementptr i8, ptr %base, i64 %a1
  %v = load volatile i32, ptr %m1, align 1
  %vs = call i32 @llvm.bswap.i32(i32 %v)
  %r0n = zext i32 %vs to i64
  %lt = icmp slt i32 %vs, 16
  %gt = icmp sgt i32 %vs, 16
  %eq = icmp eq i32 %vs, 16
  %so.p = getelementptr i8, ptr %thread, i64 1144
  %so = load i1, ptr %so.p, align 1
  %r3.p = getelementptr i8, ptr %thread, i64 48
  %r3 = load i64, ptr %r3.p, align 8
  %r3t = trunc i64 %r3 to i32
  %r3s = call i32 @llvm.bswap.i32(i32 %r3t)
  %a2 = add i64 %r25, 100
  %m2 = getelementptr i8, ptr %base, i64 %a2
  store volatile i32 %r3s, ptr %m2, align 1
  %r0.p = getelementptr i8, ptr %thread, i64 24
  store i64 %r0n, ptr %r0.p, align 8
  %cr28 = getelementptr i8, ptr %thread, i64 1084
  store i1 %lt, ptr %cr28, align 1
  %cr29 = getelementptr i8, ptr %thread, i64 1085
  store i1 %gt, ptr %cr29, align 1
  %cr30 = getelementptr i8, ptr %thread, i64 1086
  store i1 %eq, ptr %cr30, align 1
  %cr31 = getelementptr i8, ptr %thread, i64 1087
  store i1 %so, ptr %cr31, align 1
  br i1 %eq, label %__next, label %__cond

__next:
  tail call ghccc void @__0x236030(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void

__cond:
  tail call ghccc void @__0x236184(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void
}

; The same block with the state check but cr7 known dead after it (no flag bytes written)
define ghccc void @deadcr_0x23601c(ptr %exec, ptr noalias %thread, i64 %seg0, ptr %base, i64 %r0, i64 %r1, i64 %r2) nounwind {
__entry:
  %state.p = getelementptr i8, ptr %thread, i64 20
  %state = load volatile i32, ptr %state.p, align 4
  %z = icmp eq i32 %state, 0
  br i1 %z, label %__body, label %__test, !prof !0

__test:
  %old = atomicrmw or ptr %state.p, i32 4 acq_rel, align 4
  tail call void @__check(ptr %thread, i64 2318364)
  ret void

__body:
  %r25.p = getelementptr i8, ptr %thread, i64 224
  %r25 = load i64, ptr %r25.p, align 8
  %a1 = add i64 %r25, 104
  %m1 = getelementptr i8, ptr %base, i64 %a1
  %v = load volatile i32, ptr %m1, align 1
  %vs = call i32 @llvm.bswap.i32(i32 %v)
  %r0n = zext i32 %vs to i64
  %eq = icmp eq i32 %vs, 16
  %r3.p = getelementptr i8, ptr %thread, i64 48
  %r3 = load i64, ptr %r3.p, align 8
  %r3t = trunc i64 %r3 to i32
  %r3s = call i32 @llvm.bswap.i32(i32 %r3t)
  %a2 = add i64 %r25, 100
  %m2 = getelementptr i8, ptr %base, i64 %a2
  store volatile i32 %r3s, ptr %m2, align 1
  %r0.p = getelementptr i8, ptr %thread, i64 24
  store i64 %r0n, ptr %r0.p, align 8
  br i1 %eq, label %__next, label %__cond

__next:
  tail call ghccc void @__0x236030(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void

__cond:
  tail call ghccc void @__0x236184(ptr %exec, ptr %thread, i64 %seg0, ptr %base, i64 %r0n, i64 %r1, i64 %r2)
  ret void
}

!0 = !{!"branch_weights", i32 666, i32 1}
