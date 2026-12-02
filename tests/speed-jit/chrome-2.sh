#!/bin/bash
# Run under with-browser.sh (second slot): the memories probe, the translation cache's shape, then one tier at a time.
S=${SCRATCH:-/tmp}/s4
T=$HOME/dev/rvwasm-wt/speed-jit/tools/region-bench-chrome.js
rm -f $S/chrome-probe.jsonl $S/chrome-pc8.jsonl $S/chrome-turbofan.jsonl $S/chrome-liftoff.jsonl
node $T --probe-memories --probe-limit 300 --out $S/chrome-probe.jsonl > /dev/null 2> $S/chrome-probe.err
echo "probe done: $(date)"
node $T --dumps $S/d3 --snaps $S/snaps3 --progs coremark,loops,list,stack,memcpyish,lua,qjs --variants today,pc8,l64g --rounds 3 --settle 1000 --warmup 100000000 --reps 3 --out $S/chrome-pc8.jsonl > /dev/null 2> $S/chrome-pc8.err
echo "pc8 done: $(date)"
node $T --dumps $S/d3 --snaps $S/snaps3 --progs jboxA,jboxB,jboxC,calls,fpmath,divmul,memcpyish,coremark,lua --variants today,tnh,pbh,l64,l64g,m32x --rounds 2 --settle 200 --warmup 30000000 --reps 5 --js-flags --no-liftoff --out $S/chrome-turbofan.jsonl > /dev/null 2> $S/chrome-turbofan.err
echo "turbofan done: $(date)"
node $T --dumps $S/d3 --snaps $S/snaps3 --progs coremark,list,lua,qjs --variants today,pbh,l64,l64g,m32x --rounds 2 --settle 0 --warmup 20000000 --reps 3 --js-flags --liftoff-only --out $S/chrome-liftoff.jsonl > /dev/null 2> $S/chrome-liftoff.err
echo "liftoff done: $(date)"
