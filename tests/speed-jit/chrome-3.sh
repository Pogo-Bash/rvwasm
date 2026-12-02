#!/bin/bash
# Run under with-browser.sh: the short-program table in Chrome (stock rv, the page as it is), the builds side by
# side in one boot with the store off, then the dispatcher's tier (first process of a page, and later ones).
S=${SCRATCH:-/tmp}/s4
T=$HOME/dev/rvwasm-wt/speed-jit/tools/machine-bench-chrome.js
node $T --stage $S/st0 --label stock-default --rounds 2 --cmd 'REPS=2 /rvbench/busybox-rv64 sh /rvbench/short.sh' --out $S/m-stock.jsonl > /dev/null 2> $S/m-stock.err
echo "stock done: $(date)"; tail -40 $S/m-stock.err
node $T --stage $S/st0 --label ab-nostore --rounds 3 --query jitcache=0 --cmd 'REPS=2 BUILDS="stock=/bin/rv a=/rvbench/rvA b=/rvbench/rvB" /rvbench/busybox-rv64 sh /rvbench/short.sh' --out $S/m-ab.jsonl > /dev/null 2> $S/m-ab.err
echo "ab done: $(date)"; tail -60 $S/m-ab.err
for b in A B; do
  node $T --stage $S/st0 --label tier-$b --rounds 3 --query jitcache=0 --first "/rvbench/rv$b /rvbench/sysloop-rv getppid 2000000 | /bin/busybox sed 's/^sysloop getppid [0-9]* [0-9]* /S getppid /'" --cmd "/rvbench/busybox-rv64 sh /rvbench/tier.sh /rvbench/rv$b later" --out $S/m-tier.jsonl > /dev/null 2> $S/m-tier-$b.err
  echo "tier $b done: $(date)"; tail -12 $S/m-tier-$b.err
done
node $T --stage $S/st0 --label tier-A-turbofan --rounds 1 --query jitcache=0 --js-flags --no-liftoff --first "/rvbench/rvA /rvbench/sysloop-rv getppid 2000000 | /bin/busybox sed 's/^sysloop getppid [0-9]* [0-9]* /S getppid /'" --cmd "/bin/busybox true" --out $S/m-tier.jsonl > /dev/null 2> $S/m-tier-tf.err
node $T --stage $S/st0 --label tier-A-trace --rounds 1 --query jitcache=0 --trace $S/m-trace-A.log --first "/rvbench/rvA /rvbench/sysloop-rv getppid 2000000 | /bin/busybox sed 's/^sysloop getppid [0-9]* [0-9]* /S getppid /'" --cmd "/rvbench/busybox-rv64 sh /rvbench/tier.sh /rvbench/rvA later" --out $S/m-tier.jsonl > /dev/null 2> $S/m-tier-trace.err
echo "all done: $(date)"
node $HOME/dev/rvwasm-wt/speed-jit/tools/region-bench-chrome.js --probe-install --dumps $S/d3 --snaps $S/snaps3 --progs lua,qjs --rounds 2 --out $S/chrome-install.jsonl > /dev/null 2> $S/chrome-install.err
echo "install probe done: $(date)"
node $T --stage $S/st0 --label min2-built --rounds 3 --query jitcache=0 --cmd 'REPS=2 X=/rvbench/rvB /rvbench/busybox-rv64 sh /rvbench/ab.sh' --out $S/m-fix.jsonl > /dev/null 2> $S/m-fix-built.err
node $T --stage $S/st0 --label min2-patched --rounds 3 --query jitcache=0 --override /linux-worker.js=$S/rt/linux-worker.js --cmd 'REPS=2 X=/rvbench/rvB /rvbench/busybox-rv64 sh /rvbench/ab.sh' --out $S/m-fix.jsonl > /dev/null 2> $S/m-fix-patched.err
echo "fix done: $(date)"; tail -14 $S/m-fix-built.err; tail -14 $S/m-fix-patched.err
node $T --stage $S/st0 --label keep-built --rounds 1 --query jitcache=0 --cmd 'X=/rvbench/rvB /rvbench/busybox-rv64 sh /rvbench/keep.sh' --out $S/m-keep.jsonl > /dev/null 2> $S/m-keep-built.err
node $T --stage $S/st0 --label keep-patched --rounds 1 --query jitcache=0 --override /linux-worker.js=$S/rt/linux-worker.js --cmd 'X=/rvbench/rvB /rvbench/busybox-rv64 sh /rvbench/keep.sh' --out $S/m-keep.jsonl > /dev/null 2> $S/m-keep-patched.err
echo "keep done: $(date)"
