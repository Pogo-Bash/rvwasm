# The first launches of a short program in a machine against later ones, with the JIT and without.
R=/rvbench/busybox-rv64
X=${X:-/bin/rv}
now() { read up rest < /proc/uptime; echo "$(( ${up%.*} * 100 + 1${up#*.} - 100 ))"; }
loop() { cnt=$1; shift; i=0; while [ $i -lt $cnt ]; do "$@" > /dev/null 2>&1; i=$((i + 1)); done; }
tm() { name=$1; shift; t0=$(now); "$@"; t1=$(now); echo "T $name $(( (t1 - t0) * 10 ))"; }
export RV_JIT=0
tm ls-nojit-x5 loop 5 $X $R ls -l /usr/bin
tm grep-nojit-x5 loop 5 $X $R grep -r -c rvwasm /etc
unset RV_JIT
tm ls-first-x1 loop 1 $X $R ls -l /usr/bin
tm ls-next-x5 loop 5 $X $R ls -l /usr/bin
tm ls-later-x5 loop 5 $X $R ls -l /usr/bin
tm grep-first-x1 loop 1 $X $R grep -r -c rvwasm /etc
tm grep-next-x5 loop 5 $X $R grep -r -c rvwasm /etc
export RV_JIT=0
tm ls-nojit-x5 loop 5 $X $R ls -l /usr/bin
tm grep-nojit-x5 loop 5 $X $R grep -r -c rvwasm /etc
unset RV_JIT
echo "== cold done"
