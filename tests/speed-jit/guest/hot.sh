# Short programs against how often a block runs before it is translated (RV_JIT_HOT; 200 is what rv does), and with the JIT off.
R=/rvbench/busybox-rv64
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { n=$1; shift; i=0; while [ $i -lt $n ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
for r in 1 2 3; do
	for h in 200 1000 5000 20000; do
		export RV_JIT_HOT=$h
		tm ls-x30-hot$h loop 30 $R ls -l /usr/bin
		tm find-x20-hot$h loop 20 $R find / -xdev -name "*.so*"
		tm sort-hot$h loop 1 $R sort -rn /rvbench/seq20000.txt
		tm lua-hot$h loop 1 /rvbench/lua /rvbench/lua-small.lua
		tm coremark-hot$h loop 1 /rvbench/coremark-rv 0 0 0x66 2000
	done
	unset RV_JIT_HOT
	export RV_JIT=0
	tm ls-x30-nojit loop 30 $R ls -l /usr/bin
	tm find-x20-nojit loop 20 $R find / -xdev -name "*.so*"
	unset RV_JIT
	tm ls-x30-native loop 30 /bin/busybox ls -l /usr/bin
	tm find-x20-native loop 20 /bin/busybox find / -xdev -name "*.so*"
done
for h in 200 5000; do RV_JIT_HOT=$h RV_VERBOSE=1 $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'making regions' | $R sed "s/^/V hot$h /" | $R cut -c1-200; done
echo "== hot done"
