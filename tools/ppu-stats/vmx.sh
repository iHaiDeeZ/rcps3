#!/bin/bash
# llc + llvm-mca per function of vmx.ll on the Jaguar model
cd /mnt/c/Users/Shiro/AppData/Local/Temp/claude/e629bf63da83aeae/71e34024-378e-4527-8933-b741dbd69fd8/scratchpad/scripts
llc-21 -O3 -mtriple=x86_64-unknown-freebsd12 -mcpu=btver2 -relocation-model=pic vmx.ll -o vmx.s || exit 1
for fn in vmaddfp_as_emitted vmaddfp_mul_add lvx vperm lwz stw; do
  # the function's body without directives and the ret
  awk -v fn="$fn" '$0 ~ "^"fn":" {on=1; next} on && /^\.Lfunc_end/ {on=0} on && !/^\s*\./ && !/^#/ && !/retq/ {print}' vmx.s > one_$fn.s
  n=$(grep -c . one_$fn.s)
  echo "== $fn: $n instructions"
  sed 's/^/   /' one_$fn.s | cut -c1-110
  llvm-mca-21 -mtriple=x86_64-unknown-freebsd12 -mcpu=btver2 -iterations=200 one_$fn.s 2>&1 | grep -E "^Total uOps|^Block RThroughput|^Total Cycles" | tr '\n' ' '
  echo
done
