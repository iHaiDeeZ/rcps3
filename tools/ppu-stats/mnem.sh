#!/bin/bash
# mnemonic census over all objects: vector / float instruction use in the translated PPU code
S=/mnt/c/Users/Shiro/AppData/Local/Temp/claude/e629bf63da83aeae/71e34024-378e-4527-8933-b741dbd69fd8/scratchpad
out=$S/all.mnem
: > $out
for f in $S/ppuobj/*.obj; do
  llvm-objdump-21 -d --no-show-raw-insn "$f" | awk '/^ +[0-9a-f]+:/ { m=$2; y = ($0 ~ /%ymm/) ? "_ymm" : ""; print m y }' >> $out
done
total=$(wc -l < $out)
echo "instructions (all paths): $total"
echo "--- 256-bit (ymm) instructions:"
grep "_ymm" $out | sort | uniq -c | sort -rn | head -20
echo "--- vector/float mnemonics (top 45):"
grep -E "^v|^p[a-z]+|sd$|ss$" $out | sort | uniq -c | sort -rn | head -45
echo "--- selected:"
for m in vpshufb vpblendvb vcvtps2pd_ymm vcvtpd2ps_ymm vmulpd_ymm vaddpd_ymm vsubpd_ymm vmulps vaddps vsubps vmulsd vaddsd vsubsd vdivsd vsqrtsd vcvtsd2ss vcvtss2sd movbel movbeq movbew bswapl bswapq rolw; do
  printf "%-16s %s\n" $m $(grep -c "^$m\$" $out)
done
