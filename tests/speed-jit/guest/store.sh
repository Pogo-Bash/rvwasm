# What the store of translations saves a program's start: each program twice in one machine, the store empty at
# the first run (regions are made) and holding the program's regions at the second (they are found).
R=/rvbench/busybox-rv64
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
t() { n=$1; shift; s=$(now); "$@" > /dev/null 2> /tmp/err.txt; e=$(now); echo "T $n $(( (e - s) * 10 ))"; $R grep -E 'making regions|store of translations|instructions, ' /tmp/err.txt | $R cut -c1-260 | $R sed "s/^/V $n /"; }
export RV_VERBOSE=1
for k in 1 2 3; do
	t lua-run$k /rvbench/lua /rvbench/lua-small.lua
done
for k in 1 2 3; do
	t sort-run$k $R sort -rn /rvbench/seq20000.txt
done
for k in 1 2 3; do
	t coremark-run$k /rvbench/coremark-rv 0 0 0x66 2000
done
echo "== store done"
