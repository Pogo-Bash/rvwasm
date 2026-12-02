# The stack-guard look per system call, on whole commands: RV_STACK_SCAN words (512 is what rv does).
R=/rvbench/busybox-rv64
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
t() { n=$1; shift; t0=$(now); "$@" > /dev/null 2>&1; t1=$(now); echo "T $n $(( (t1 - t0) * 10 ))"; }
for r in 1 2 3 4; do
	for w in 512 8; do
		export RV_STACK_SCAN=$w
		t dd4k-scan$w $R dd if=/dev/zero of=/dev/null bs=4k count=200000
		t dd64-scan$w $R dd if=/dev/zero of=/dev/null bs=64 count=200000
		t lslR-scan$w $R ls -lR /usr /lib /etc
	done
	unset RV_STACK_SCAN
	t dd4k-native /bin/busybox dd if=/dev/zero of=/dev/null bs=4k count=200000
	t dd64-native /bin/busybox dd if=/dev/zero of=/dev/null bs=64 count=200000
	for w in 512 8; do
		RV_STACK_SCAN=$w /rvbench/sysloop-rv getppid 300000 | $R sed "s/^/S $w /"
	done
	/rvbench/sysloop-native getppid 300000 | $R sed "s/^/S native /"
done
echo "== scan2 done"
