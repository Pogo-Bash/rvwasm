# One emulator, short programs: with the JIT, with batches of two or more only, and with the JIT off.
R=/rvbench/busybox-rv64
X=${X:-/bin/rv}
REPS=${REPS:-3}
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
r=0
while [ $r -lt $REPS ]; do
	r=$((r + 1))
	tm ls loop 30 $X $R ls -l /usr/bin
	tm find loop 20 $X $R find / -xdev -name "*.so*"
	export RV_JIT_GROUP=2:1:9
	tm ls-min2 loop 30 $X $R ls -l /usr/bin
	tm find-min2 loop 20 $X $R find / -xdev -name "*.so*"
	unset RV_JIT_GROUP
	export RV_JIT=0
	tm ls-nojit loop 30 $X $R ls -l /usr/bin
	tm find-nojit loop 20 $X $R find / -xdev -name "*.so*"
	unset RV_JIT
	tm sort loop 1 $X $R sort -rn /rvbench/seq20000.txt
	tm lua loop 1 $X /rvbench/lua /rvbench/lua-small.lua
	tm coremark loop 1 $X /rvbench/coremark-rv 0 0 0x66 2000
done
RV_VERBOSE=1 $X $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'making regions|batches made' | $R sed "s/^/V ls /" | $R cut -c1-230
RV_JIT_GROUP=2:1:9 RV_VERBOSE=1 $X $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'making regions|batches made' | $R sed "s/^/V ls-min2 /" | $R cut -c1-230
echo "== ab done"
