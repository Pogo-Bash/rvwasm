#!/bin/bash
# suite.sh [RV]: the native rv against its own interpreter, in the Lima VM (the test programs are the ones the JIT
# cards built: ~/jit-tuning/tests/build, ~/jit-tuning/build/extra, the bench set).
#   ref     RV_JIT=0                                  the interpreter's output is what every other way must print
#   check   RV_JIT_EMU=1 RV_JIT_CHECK=1 RV_JIT_HOT=2  the oracle: every translated block against the interpreter
#   emu     RV_JIT_EMU=1 RV_JIT_HOT=2                 translated code run (wasm_emu.c) with jumps from region to region
#   fake    RV_JIT_FAKE=1                             regions made and kept, the interpreter runs
# and the stack guard's test (RV_STACK_TEST). Prints a line per program, then the counts; exit 1 on any failure.
RV=${1:-$HOME/speed-jit/rv/build/rv}
J=$(readlink -f $HOME/jit-tuning)
B=$J/build/bench
T=$(mktemp -d)
fail=0; ok=0; blocks=0
one() { # name, program and arguments
  name=$1; shift
  RV_JIT=0 timeout 600 $RV "$@" > $T/ref 2> /dev/null; rref=$?
  for how in check emu fake; do
    case $how in
      check) env="RV_JIT_EMU=1 RV_JIT_CHECK=1 RV_JIT_HOT=2" ;;
      emu) env="RV_JIT_EMU=1 RV_JIT_HOT=2" ;;
      fake) env="RV_JIT_FAKE=1" ;;
    esac
    env $env timeout 1200 $RV -v "$@" > $T/out 2> $T/err; rc=$?
    n=$(sed -n 's/^rv: jit check: \([0-9]*\) blocks agreed.*/\1/p' $T/err | awk '{s+=$1} END{print s+0}')
    blocks=$((blocks + n))
    # (CoreMark prints how long it took: only its checksums are compared.)
    case $name in coremark) grep crc $T/ref > $T/ref.c; grep crc $T/out > $T/out.c; same=$(cmp -s $T/ref.c $T/out.c && echo 1) ;; *) same=$(cmp -s $T/ref $T/out && echo 1) ;; esac
    if [ $rc = $rref ] && [ "$same" = 1 ] && ! grep -q 'disagree\|stale translation\|translated code failed' $T/err; then
      ok=$((ok + 1))
    else
      fail=$((fail + 1)); echo "FAIL $name ($how): rc $rc (interpreter $rref) $(grep -m1 'disagree\|stale\|failed\|ran out' $T/err | cut -c1-160)"
    fi
  done
  echo "ok   $name (rc $rref, $(wc -c < $T/ref) bytes of output)"
}
for t in arith-O0 arith-O1 arith-O2 arith-c-O2 arith-c-Os mm mm-c codegen bitmanip bitmanip-loop atomic-gc signal-gc fp-gc; do
  one $t $J/tests/build/$t
done
for t in threads-static forkfd-static sigmask-static bigmem-static; do
  one $t $J/build/extra/$t
done
one selfmod $J/build/extra/selfmod
one selfmod-twice $J/build/extra/selfmod twice
( cd $B && one coremark bin/coremark-rv 0 0 0x66 100 )
one list $B/kernels/list-O2 20
one calls $B/kernels/calls-O2 4
one fpmath $B/kernels/fpmath-O2 40
( cd $B && one lua-small bin/lua scripts/lua-small.lua )
# The stack guard: nothing without a test; a write over the highest word, and over 300 bytes anywhere, noticed at the
# very next system call (257); over one word that a system call does not look at, at the next look at all of them (512).
S=$HOME/speed-jit/sysloop-rv
st() { # what, RV_STACK_TEST, the call it must be noticed at (0: not at all)
  ( RV_STACK_TEST=$2 $RV $S getppid 2000 > $T/out 2> $T/err ) 2> /dev/null; rc=$?
  at=$(sed -n 's/^rv: stack test: noticed at system call \([0-9]*\).*/\1/p' $T/err)
  good=0
  if [ "$3" = 0 ]; then [ $rc = 0 ] && [ -z "$at" ] && good=1; else [ "$at" = "$3" ] && grep -q "the emulator's stack ran out" $T/err && good=1; fi
  if [ $good = 1 ]; then
    ok=$((ok + 1)); echo "ok   stack guard: $1 (noticed at call ${at:-none})"
  else
    fail=$((fail + 1)); echo "FAIL stack guard: $1: rc $rc, noticed at '${at}', wanted $3: $(head -c 200 $T/err)"
  fi
}
st "untouched" "" 0
st "the highest word" 4088:8 257
st "the second highest word" 4080:8 257
st "300 bytes in the middle" 1000:300 257
st "one word a call does not look at" 1000:8 512
st "one word a call does look at" 2048:8 257
st "the lowest word" 0:8 257
echo "== $ok ways passed, $fail failed; $blocks blocks agreed with the interpreter"
rm -rf $T
[ $fail = 0 ]
