#!/bin/bash
# Run under with-browser.sh: the runtime as built against the changed one, rv batching as it does against batches
# of two or more, each in a page of its own, one round after the other (interleaved).
S=${SCRATCH:-/tmp}/s4
T=$HOME/dev/rvwasm-wt/speed-jit/tools/machine-bench-chrome.js
for r in 1 2 3; do
  for cfg in built-default patched-default built-min2 patched-min2; do
    rt=${cfg%%-*}; g=${cfg##*-}
    ov=""; [ $rt = patched ] && ov="--override /linux-worker.js=$S/rt/linux-worker.js"
    node $T --stage $S/st0 --label $cfg --rounds 1 --query jitcache=0 $ov --cmd "G=$g X=/rvbench/rvB /rvbench/busybox-rv64 sh /rvbench/fix.sh" --out $S/m-fix2.jsonl > /dev/null 2>> $S/m-fix2.err
  done
  echo "round $r done: $(date) load $(uptime | sed 's/.*load averages: //')"
done
echo "fix2 done"
