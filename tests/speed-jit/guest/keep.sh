# What starting a process costs before and after the page has come to keep many compiled modules.
R=/rvbench/busybox-rv64
X=${X:-/bin/rv}
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
tm true-before loop 50 $X $R true
tm true-before loop 50 $X $R true
tm fill loop 1 $X /rvbench/lua /rvbench/lua-small.lua
loop 1 $X $R sort -rn /rvbench/seq20000.txt
loop 1 $X $R ls -lR /usr /lib /etc
loop 1 $X $R find / -xdev -name "*.so*"
loop 1 $X /rvbench/coremark-rv 0 0 0x66 400
loop 1 $X $R awk '{ s += $1 * $1 } END { print s }' /rvbench/seq20000.txt
loop 1 $X $R sh -c "$R gzip -c $R | $R md5sum"
tm true-after loop 50 $X $R true
tm true-after loop 50 $X $R true
echo "== keep done"
