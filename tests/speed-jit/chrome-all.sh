#!/bin/bash
# Run under with-browser.sh: a smoke round over every shape, then the matrix in the test Chrome's default tiering (set 2).
S=${SCRATCH:-/tmp}/s4
T=$HOME/dev/rvwasm-wt/speed-jit/tools/region-bench-chrome.js
rm -f $S/chrome-smoke.jsonl
node $T --dumps $S/d2 --snaps $S/snaps2 --progs coremark --variants today,tnh,pb,pbh,c64,l64,l64g,m64,m64x,m32,m32x,m32b,m32bx,m32s,m32sx --rounds 1 --settle 300 --warmup 20000000 --reps 1 --out $S/chrome-smoke.jsonl > /dev/null 2> $S/chrome-smoke.err
if ! [ -s $S/chrome-smoke.jsonl ] || [ "$(grep -c '"error"' $S/chrome-smoke.jsonl)" -gt 5 ]; then echo "SMOKE FAILED"; head -c 900 $S/chrome-smoke.jsonl; tail -5 $S/chrome-smoke.err; exit 1; fi
echo "smoke: $(grep -c '"error"' $S/chrome-smoke.jsonl) errors of 15: $(date)"
node $T --dumps $S/d2 --snaps $S/snaps2 --progs coremark,loops,list,calls,stack,fpmath,divmul,memcpyish,lua,qjs,jboxA,jboxB,jboxC --variants today,tnh,pb,pbh,l64,l64g,m64,m64x,m32,m32x,m32sx,m32bx --rounds 3 --settle 1000 --warmup 100000000 --reps 3 --out $S/chrome-default.jsonl > /dev/null 2> $S/chrome-default.err
echo "matrix done: $(date)"; tail -18 $S/chrome-default.err
