# One emulator ($X), one way of batching (G=min2: batches of two or more only), in a page of its own: short programs
# started many times, long ones started three times (the first start of a page against the next ones), and what
# starting a process costs before and after. Lines: T name milliseconds.
R=/rvbench/busybox-rv64
X=${X:-/bin/rv}
[ "$G" = min2 ] && export RV_JIT_GROUP=2:1:9
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
tm true-start loop 50 $X $R true
tm ls-first5 loop 5 $X $R ls -l /usr/bin
tm ls loop 30 $X $R ls -l /usr/bin
tm find loop 20 $X $R find / -xdev -name "*.so*"
for k in 1 2 3; do tm lua-run$k loop 1 $X /rvbench/lua /rvbench/lua-small.lua; done
for k in 1 2 3; do tm sort-run$k loop 1 $X $R sort -rn /rvbench/seq20000.txt; done
for k in 1 2; do tm coremark-run$k loop 1 $X /rvbench/coremark-rv 0 0 0x66 2000; done
tm ls loop 30 $X $R ls -l /usr/bin
tm find loop 20 $X $R find / -xdev -name "*.so*"
tm true-end loop 50 $X $R true
unset RV_JIT_GROUP
export RV_JIT=0
tm ls-nojit loop 30 $X $R ls -l /usr/bin
tm find-nojit loop 20 $X $R find / -xdev -name "*.so*"
unset RV_JIT
echo "== fix done"
