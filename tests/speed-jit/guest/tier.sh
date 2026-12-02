# The dispatcher's tier: work that comes round the dispatcher often, in one emulator given as $1 (label $2).
# Run as the first rv process of a page it shows what a process started before the engine optimized anything
# gets; run again in the same page, what a later process gets.
X=$1; n=$2
N=/bin/busybox
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
tm() { name=$1; shift; t0=$(now); "$@" > /dev/null 2>&1; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
k=0
while [ $k -lt 3 ]; do
	k=$((k + 1))
	$X /rvbench/sysloop-rv getppid 1000000 | $N sed "s/^sysloop getppid [0-9]* [0-9]* /S getppid-$n /"
	export RV_JIT_OFF=2
	tm lua-nochain-$n $X /rvbench/lua /rvbench/lua-small.lua
	unset RV_JIT_OFF
	tm lua-$n $X /rvbench/lua /rvbench/lua-small.lua
	tm coremark-$n $X /rvbench/coremark-rv 0 0 0x66 4000
done
echo "== tier done"
