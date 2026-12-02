#!/bin/bash
# density.sh: guest instructions and system calls of a few programs under the native rv (interpreter + RV_JIT_FAKE),
# to say how often a program leaves translated code for a system call.
RV=$HOME/speed-jit/rv/build/rv
B=$(readlink -f $HOME/jit-tuning)/build/bench
R=$HOME/rvwasm/debian-root
one() { # name, command...
  name=$1; shift
  out=$(RV_JIT_FAKE=1 strace -f -c -o /tmp/s4-strace.txt "$@" 2>&1 >/dev/null | grep -E '^rv: [0-9]+ instructions|^rv: thread .* instructions' )
  insns=$(echo "$out" | grep -E '^rv: [0-9]+ instructions' | awk '{s+=$2} END{print s+0}')
  calls=$(awk '$NF=="total"{print $(NF-2)} ' /tmp/s4-strace.txt | tail -1)
  [ -z "$calls" ] && calls=$(awk 'NR>2 && $1 ~ /^[0-9.]+$/ {s+=$4} END{print s}' /tmp/s4-strace.txt)
  top=$(awk 'NR>2 && $1 ~ /^[0-9.]+$/ && $NF!="total" {print $4, $NF}' /tmp/s4-strace.txt | sort -rn | head -4 | tr '\n' ' ')
  echo "$name insns=$insns syscalls=$calls insns/syscall=$(( calls ? insns / calls : 0 )) top: $top"
}
cd $B
one coremark $RV -v bin/coremark-rv 0 0 0x66 400
one lua $RV -v bin/lua scripts/lua-small.lua
one bb-sort $RV -v bin/busybox sort -rn seq20000.txt
one bb-find $RV -v bin/busybox find /usr/share/doc -name '*.gz'
one bb-ls-lR $RV -v bin/busybox ls -lR /usr/share/doc
one bb-sh-loop $RV -v bin/busybox sh -c 'i=0; while [ $i -lt 300 ]; do bin/busybox true; i=$((i+1)); done'
one bb-dd-4k $RV -v bin/busybox dd if=/dev/zero of=/dev/null bs=4k count=20000
one bb-cat $RV -v bin/busybox cat /usr/share/dict/words
if [ -x $R/usr/bin/python3 ]; then
  one python3-start $RV -v -L $R $R/usr/bin/python3 -c 'pass'
  one python3-json $RV -v -L $R $R/usr/bin/python3 -c 'import json,os; print(len(json.dumps([os.stat("/").st_ino]*1000)))'
  one bash-ls $RV -v -L $R $R/bin/bash -c 'ls -l /usr/lib > /dev/null'
fi
