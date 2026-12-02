#!/bin/bash
# apps.sh: real Debian programs (riscv64, dynamically linked) under the native rv: instructions, system calls,
# the memory that is the process's own against the files' memory that every process shares, and the regions made.
RV=$HOME/speed-jit/rv/build/rv
R=$HOME/rvwasm/debian-root-kde
export QT_QPA_PLATFORM=offscreen XDG_RUNTIME_DIR=/tmp HOME=/tmp
one() {
  name=$1; shift
  s=$(date +%s.%N)
  RV_JIT_FAKE=1 timeout 600 strace -f -c -o /tmp/s4-st.txt $RV -v -L $R "$@" > /tmp/s4-out.txt 2> /tmp/s4-err.txt
  rc=$?
  e=$(date +%s.%N)
  insns=$(grep -E '^rv: [0-9]+ instructions' /tmp/s4-err.txt | awk '{s+=$2} END{print s+0}')
  calls=$(awk '$NF=="total"{print $(NF-2)}' /tmp/s4-st.txt | tail -1)
  mem=$(grep 'rv: memory' /tmp/s4-err.txt | sed 's/rv: memory: //' | tr '\n' ';' | cut -c1-200)
  reg=$(grep -E 'rv: jit: [0-9]+ regions \(' /tmp/s4-err.txt | awk '{r+=$3; gsub("\\(","",$5); i+=$7; b+=$9} END{print r" regions, "i" insns in them, "b" bytes of wasm"}')
  tr=$(grep -E 'translated code ran' /tmp/s4-err.txt | head -3 | sed 's/rv: jit: translated code ran //' | cut -c1-60 | tr '\n' ';')
  echo "$name rc=$rc $(echo "$e - $s" | bc | cut -c1-5)s insns=$insns syscalls=$calls insns/syscall=$(( calls ? insns / calls : 0 )) | mem: $mem | $reg | $(head -c 60 /tmp/s4-out.txt | tr '\n' ' ')"
}
one python3-pass $R/usr/bin/python3 -c 'pass'
one python3-json $R/usr/bin/python3 -c 'import json, os; print(len(json.dumps([os.stat("/").st_ino] * 1000)))'
one bash-ls $R/bin/bash -c 'ls -l /usr/lib > /dev/null; echo done'
one konsole-version $R/usr/bin/konsole --version
one dolphin-version $R/usr/bin/dolphin --version
one kate-version $R/usr/bin/kate --version
