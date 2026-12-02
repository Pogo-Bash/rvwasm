# What the look at the emulator's stack guard costs every system call: RV_STACK_SCAN words looked at (512 is what rv does).
R=/rvbench/busybox-rv64
for r in 1 2 3; do
	for s in 512 8 0; do
		for m in getppid read none; do
			RV_STACK_SCAN=$s /rvbench/sysloop-rv $m 300000 | $R sed "s/^/S $s /"
		done
	done
	/rvbench/sysloop-native getppid 300000 | $R sed "s/^/S native /"
	for s in 512 0; do
		RV_STACK_SCAN=$s RV_JIT=0 /rvbench/sysloop-rv getppid 300000 | $R sed "s/^/S interp$s /"
	done
done
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
t() { n=$1; shift; s=$(now); "$@" > /dev/null 2>&1; e=$(now); echo "T $n $(( (e - s) * 10 ))"; }
for r in 1 2 3; do
	for s in 512 0; do
		export RV_STACK_SCAN=$s
		t find-scan$s $R find / -xdev -name "*.so*"
		t lslR-scan$s $R ls -lR /usr /lib /etc
		t dd-scan$s $R dd if=/dev/zero of=/dev/null bs=4k count=50000
	done
done
echo "== scan done"
