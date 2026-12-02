#!/bin/bash
# node-matrix.sh OUT FLAGS ROUNDS REPS WARMUP SETTLE "progs" "variants": the region bench in node 22, interleaved rounds.
out=$1; flags=$2; rounds=$3; reps=$4; warm=$5; settle=$6; progs=$7; vars=$8
: > $out
for r in $(seq 1 $rounds); do for p in $progs; do for v in $vars; do
  RV_BENCH_JSON=1 node --experimental-wasm-memory64 $flags $HOME/dev/rvwasm-wt/speed-jit/tools/region-bench.js ${SCRATCH:-/tmp}/s4/d3/$p-$v ${SCRATCH:-/tmp}/s4/snaps3/$p.bin 150000000 --warmup=$warm --settle=$settle --reps=$reps 2>/dev/null | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{const r=JSON.parse(s);r.prog=process.argv[1];r.variant=process.argv[2];r.load=require("os").loadavg()[0].toFixed(1);console.log(JSON.stringify(r))}catch(e){console.log(JSON.stringify({prog:process.argv[1],variant:process.argv[2],error:s.slice(0,200)}))}})' $p $v >> $out
done; done; done
