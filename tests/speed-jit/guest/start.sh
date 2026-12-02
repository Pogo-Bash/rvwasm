# What starting a program costs: 50 starts of `true` native, under rv, and under rv without its JIT.
R=/rvbench/busybox-rv64
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { i=0; while [ $i -lt 50 ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
for r in 1 2 3; do
	t0=$(now); loop /bin/busybox true; t1=$(now); echo "T native-true-x50 $(( (t1 - t0) * 10 ))"
	t0=$(now); loop $R true; t1=$(now); echo "T rv-true-x50 $(( (t1 - t0) * 10 ))"
	t0=$(now); RV_JIT=0 loop $R true; t1=$(now); echo "T rvinterp-true-x50 $(( (t1 - t0) * 10 ))"
	t0=$(now); loop $R ls -l /usr/bin; t1=$(now); echo "T rv-ls-x50 $(( (t1 - t0) * 10 ))"
	t0=$(now); RV_JIT=0 loop $R ls -l /usr/bin; t1=$(now); echo "T rvinterp-ls-x50 $(( (t1 - t0) * 10 ))"
	t0=$(now); loop /bin/busybox ls -l /usr/bin; t1=$(now); echo "T native-ls-x50 $(( (t1 - t0) * 10 ))"
done
RV_VERBOSE=1 $R ls -l /usr/bin 2>&1 > /dev/null | $R grep -E 'instructions|making regions' | $R cut -c1-200
echo "== start done"
