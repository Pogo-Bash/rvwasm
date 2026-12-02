# Short and long programs against how regions are batched: as rv does it, batches of two or more only
# (RV_JIT_GROUP=2:1:9), no batches (RV_JIT_BATCH=0), and the JIT off. X: the emulator (default /bin/rv).
R=/rvbench/busybox-rv64
X=${X:-/bin/rv}
REPS=${REPS:-3}
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
all() {
	tm ls-$1 loop 30 $X $R ls -l /usr/bin
	tm find-$1 loop 20 $X $R find / -xdev -name "*.so*"
	tm sort-$1 loop 1 $X $R sort -rn /rvbench/seq20000.txt
	tm lua-$1 loop 1 $X /rvbench/lua /rvbench/lua-small.lua
	tm coremark-$1 loop 1 $X /rvbench/coremark-rv 0 0 0x66 2000
}
r=0
while [ $r -lt $REPS ]; do
	r=$((r + 1))
	all today
	export RV_JIT_GROUP=2:1:9; all min2; unset RV_JIT_GROUP
	export RV_JIT_BATCH=0; all nobatch; unset RV_JIT_BATCH
	export RV_JIT=0
	tm ls-nojit loop 30 $X $R ls -l /usr/bin
	tm find-nojit loop 20 $X $R find / -xdev -name "*.so*"
	unset RV_JIT
done
for e in "" RV_JIT_GROUP=2:1:9 RV_JIT_BATCH=0; do
	env $e RV_VERBOSE=1 $X $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'making regions|batches made' | $R sed "s/^/V ls $e /" | $R cut -c1-230
done
echo "== group done"
