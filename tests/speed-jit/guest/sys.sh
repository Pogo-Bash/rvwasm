# Timings of syscall-heavy commands, native BusyBox against the riscv64 one under rv, in the same machine.
# Run with the riscv64 BusyBox as the shell (the native shell cannot fork for $(...)).
N=/bin/busybox
R=/rvbench/busybox-rv64
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
t() { n=$1; shift; s=$(now); "$@" > /dev/null 2>&1; e=$(now); echo "T $n $(( (e - s) * 10 ))"; }
for r in 1 2 3; do
	t native-find $N find / -xdev -name "*.so*"
	t rv-find $R find / -xdev -name "*.so*"
	t native-lslR $N ls -lR /usr /lib /etc
	t rv-lslR $R ls -lR /usr /lib /etc
	t native-dd $N dd if=/dev/zero of=/dev/null bs=4k count=50000
	t rv-dd $R dd if=/dev/zero of=/dev/null bs=4k count=50000
	t native-sort $N sort -rn /rvbench/seq20000.txt
	t rv-sort $R sort -rn /rvbench/seq20000.txt
	t rv-coremark /rvbench/coremark-rv 0 0 0x66 4000
	t rv-lua /rvbench/lua /rvbench/lua-small.lua
done
echo "N find $(RV_STRACE=1 $R find / -xdev -name "*.so*" 2>&1 > /dev/null | $R grep -c 'rv\[')"
echo "N lslR $(RV_STRACE=1 $R ls -lR /usr /lib /etc 2>&1 > /dev/null | $R grep -c 'rv\[')"
echo "N dd $(RV_STRACE=1 $R dd if=/dev/zero of=/dev/null bs=4k count=50000 2>&1 > /dev/null | $R grep -c 'rv\[')"
echo "N sort $(RV_STRACE=1 $R sort -rn /rvbench/seq20000.txt 2>&1 > /dev/null | $R grep -c 'rv\[')"
echo "N coremark $(RV_STRACE=1 /rvbench/coremark-rv 0 0 0x66 4000 2>&1 > /dev/null | $R grep -c 'rv\[')"
echo "FILES $($N find / -xdev | $R wc -l)"
for c in "find / -xdev -name *.so*" "ls -lR /usr /lib /etc" "sort -rn /rvbench/seq20000.txt"; do
	echo "V $c"
	RV_VERBOSE=1 $R $c 2>&1 > /dev/null | $R grep -E 'instructions|left for|making regions' | $R cut -c1-230
done
echo "V coremark"; RV_VERBOSE=1 /rvbench/coremark-rv 0 0 0x66 4000 2>&1 > /dev/null | $R grep -E 'instructions|left for|making regions' | $R cut -c1-230
echo "V lua"; RV_VERBOSE=1 /rvbench/lua /rvbench/lua-small.lua 2>&1 > /dev/null | $R grep -E 'instructions|left for|making regions' | $R cut -c1-230
echo "== sys done"
