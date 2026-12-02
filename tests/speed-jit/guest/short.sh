# Short programs, system calls and long ones under rv, in one machine: each as it is, with the JIT off, and native
# where there is a native one. BUILDS="name=path ..." runs every rv test with each of those emulators in turn
# (invoked by path, so that two builds are compared in one boot); default: the machine's own /bin/rv.
# Lines: T name milliseconds (S name nanoseconds per call for the system-call loop).
R=/rvbench/busybox-rv64
N=/bin/busybox
BUILDS=${BUILDS:-rv=/bin/rv}
REPS=${REPS:-3}
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
r=0
while [ $r -lt $REPS ]; do
	r=$((r + 1))
	for b in $BUILDS; do
		n=${b%%=*}; X=${b#*=}
		tm ls-$n loop 30 $X $R ls -l /usr/bin
		tm find-$n loop 20 $X $R find / -xdev -name "*.so*"
		tm sort-$n loop 1 $X $R sort -rn /rvbench/seq20000.txt
		tm lua-$n loop 1 $X /rvbench/lua /rvbench/lua-small.lua
		tm coremark-$n loop 1 $X /rvbench/coremark-rv 0 0 0x66 2000
		tm dd4k-$n loop 1 $X $R dd if=/dev/zero of=/dev/null bs=4k count=200000
		$X /rvbench/sysloop-rv getppid 300000 | $R sed "s/^sysloop getppid [0-9]* [0-9]* /S getppid-$n /"
		export RV_JIT=0
		tm ls-nojit-$n loop 30 $X $R ls -l /usr/bin
		tm find-nojit-$n loop 20 $X $R find / -xdev -name "*.so*"
		unset RV_JIT
	done
	tm ls-native loop 30 $N ls -l /usr/bin
	tm find-native loop 20 $N find / -xdev -name "*.so*"
	tm dd4k-native loop 1 $N dd if=/dev/zero of=/dev/null bs=4k count=200000
	/rvbench/sysloop-native getppid 300000 | $R sed "s/^sysloop getppid [0-9]* [0-9]* /S getppid-native /"
done
for b in $BUILDS; do
	n=${b%%=*}; X=${b#*=}
	RV_VERBOSE=1 $X $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'making regions|regions \(|translated code ran|store of' | $R sed "s/^/V ls-$n /" | $R cut -c1-230
done
echo "== short done"
