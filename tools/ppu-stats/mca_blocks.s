# Hot paths taken from llc-21 -O3 -mtriple=x86_64-unknown-freebsd12 -mcpu=btver2 on block.ll / loop.ll
	.text
# LLVM-MCA-BEGIN block_as_emitted
	cmpl	$0, 20(%rbp)
	jne	.L1
	movq	224(%rbp), %rax
	movbel	104(%rax,%rbx), %r14d
	movl	48(%rbp), %edx
	movzbl	1144(%rbp), %ecx
	movbel	%edx, 100(%rax,%rbx)
	cmpl	$17, %r14d
	setge	1085(%rbp)
	cmpl	$16, %r14d
	movq	%r14, 24(%rbp)
	setl	1084(%rbp)
	sete	1086(%rbp)
	movb	%cl, 1087(%rbp)
	je	.L1
	jmp	.L1
# LLVM-MCA-END
.L1:
# LLVM-MCA-BEGIN block_cr_dead
	cmpl	$0, 20(%rbp)
	jne	.L2
	movq	224(%rbp), %rax
	movbel	104(%rax,%rbx), %r14d
	movl	48(%rbp), %ecx
	movbel	%ecx, 100(%rax,%rbx)
	cmpl	$16, %r14d
	movq	%r14, 24(%rbp)
	je	.L2
	jmp	.L2
# LLVM-MCA-END
.L2:
# LLVM-MCA-BEGIN block_cr_dead_no_state_check
	movq	224(%rbp), %rax
	movbel	104(%rax,%rbx), %r14d
	movl	48(%rbp), %ecx
	movbel	%ecx, 100(%rax,%rbx)
	cmpl	$16, %r14d
	movq	%r14, 24(%rbp)
	je	.L3
	jmp	.L3
# LLVM-MCA-END
.L3:
# LLVM-MCA-BEGIN loop_block_form
	cmpl	$0, 20(%rbp)
	jne	.L4
	movq	112(%rbp), %rax
	movq	96(%rbp), %rcx
	addq	%rax, %rcx
	addq	$4, %rax
	movbel	(%rbx,%rcx), %r14d
	addq	%r14, 48(%rbp)
	cmpl	104(%rbp), %eax
	movzbl	1144(%rbp), %ecx
	movq	%r14, 24(%rbp)
	movq	%rax, 112(%rbp)
	setl	1084(%rbp)
	setg	1085(%rbp)
	sete	1086(%rbp)
	movb	%cl, 1087(%rbp)
	jne	.L4
# LLVM-MCA-END
.L4:
# LLVM-MCA-BEGIN loop_function_form
	movbel	-4(%r9,%rcx), %r14d
	movl	%r8d, %r10d
	addq	%r14, %rax
	addl	%ecx, %r10d
	je	.L5
	addq	$4, %rcx
	cmpl	$0, 20(%rbp)
	je	.L5
# LLVM-MCA-END
.L5:
	ret
