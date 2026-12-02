#!/bin/bash
# gen.sh [prog...]: one run of each program under the native rv (RV_JIT_FAKE), dumping every region in today's
# shape (dumps/PROG/) and in each of RV_JIT_FLAT's (dumps/PROG/v-NAME/), with snapshots every EVERY instructions.
RV=$HOME/speed-jit/rv/build/rv
B=$(readlink -f $HOME/jit-tuning)/build/bench
OUT=${OUT:-$HOME/speed-jit/dumps}
progs=${*:-coremark loops list calls stack fpmath divmul memcpyish lua qjs}
for p in $progs; do
  d=$OUT/$p
  rm -rf $d; mkdir -p $d
  case $p in
    coremark) cmd="$B/bin/coremark-rv 0 0 0x66 400" ;;
    jbox) cmd="$HOME/wt/jitmem-bin/jbox 60 40 2" ;;
    lua) cmd="$B/bin/lua $B/scripts/lua-small.lua" ;;
    qjs) cmd="$B/bin/qjs $B/scripts/js-small.js" ;;
    list) cmd="$B/kernels/$p-O2 200" ;;
    calls) cmd="$B/kernels/$p-O2 48" ;;
    fpmath) cmd="$B/kernels/$p-O2 1600" ;;
    memcpyish) cmd="$B/kernels/$p-O2 4000" ;;
    *) cmd="$B/kernels/$p-O2" ;;
  esac
  export RV_JIT_FAKE=1 RV_JIT_DUMP=$d RV_JIT_FLAT_ALL=1 RV_JIT_SNAP=$d RV_JIT_SNAP_EVERY=${EVERY:-20000000} RV_JIT_SNAP_MAX=${SNAPMAX:-12}
  s=$(date +%s.%N)
  ( cd $B && nice -n 15 $RV $cmd ) > $d/stdout.txt 2> $d/stderr.txt
  rc=$?
  e=$(date +%s.%N)
  echo "$p rc=$rc $(echo "$e - $s" | bc)s regions=$(ls $d | grep -c '^region.*wasm$') m32=$(ls $d/v-m32 | grep -c 'wasm$') snaps=$(ls $d | grep -c '^snap') $(du -sh $d | cut -f1) $(head -c 90 $d/stdout.txt | tr '\n' ' ') $(tail -c 200 $d/stderr.txt | tr '\n' ' ')"
done
