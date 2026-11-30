#!/bin/bash
# LLVM's Jaguar (btver2) numbers for single instructions: micro-operations, latency, reciprocal throughput
cd /mnt/c/Users/Shiro/AppData/Local/Temp/claude/e629bf63da83aeae/71e34024-378e-4527-8933-b741dbd69fd8/scratchpad/scripts
cat > insn.s <<'EOF'
vpshufb %xmm1, %xmm0, %xmm2
vpshufb (%rdi), %xmm0, %xmm2
vpshufd $27, %xmm0, %xmm2
vpshuflw $27, %xmm0, %xmm2
vpalignr $4, %xmm1, %xmm0, %xmm2
vpunpcklbw %xmm1, %xmm0, %xmm2
vpblendvb %xmm3, %xmm1, %xmm0, %xmm2
vpblendw $15, %xmm1, %xmm0, %xmm2
vpinsrd $1, %eax, %xmm0, %xmm2
vpinsrq $1, %rax, %xmm0, %xmm2
vpextrd $3, %xmm0, %eax
vmovd %xmm0, %eax
vmovd %eax, %xmm0
vmovq %rax, %xmm0
vmovdqa (%rdi), %xmm0
vmovdqa %xmm0, (%rdi)
movbel (%rdi), %eax
movbeq (%rdi), %rax
movbel %eax, (%rdi)
bswapq %rax
vpaddd %xmm1, %xmm0, %xmm2
vpor %xmm1, %xmm0, %xmm2
vpsllw $8, %xmm0, %xmm2
vpcmpeqd %xmm1, %xmm0, %xmm2
vpmovmskb %xmm0, %eax
vptest %xmm0, %xmm0
vinsertps $16, %xmm1, %xmm0, %xmm2
vpermilps %xmm1, %xmm0, %xmm2
vmulps %xmm1, %xmm0, %xmm2
vaddps %xmm1, %xmm0, %xmm2
vcvtps2pd %xmm0, %ymm2
vcvttps2dq %xmm0, %xmm2
vpmulld %xmm1, %xmm0, %xmm2
vpmullw %xmm1, %xmm0, %xmm2
addl %ecx, %eax
EOF
llvm-mca-21 -mtriple=x86_64-unknown-freebsd12 -mcpu=btver2 -instruction-info -iterations=1 insn.s 2>&1 | awk '/^Instruction Info/,/^$/' | head -8
llvm-mca-21 -mtriple=x86_64-unknown-freebsd12 -mcpu=btver2 -instruction-info -iterations=1 insn.s 2>&1 | grep -E "^ *[0-9]+ +[0-9]+ +[0-9.]+ " | cut -c1-110
