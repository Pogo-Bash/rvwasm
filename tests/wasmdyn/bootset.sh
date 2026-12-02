#!/bin/bash
# The boot set of a dist's disks (docker/boot/NAME-panel.json and NAME-after.json), regenerated from three recorded first visits:
#   tests/wasmdyn/bootset.sh DIST [WORKDIR] [--boot-dir DIR]
# DIST is the dist whose disks the lists are for (www + disk/NAME/manifest.json with `hashes`; a new disk id = a new dist: run this again, then
# tools/r2-publish.py DIST --boot-only, which docker/patch-dist.sh does, puts the lists in the manifests; if the id of a list is not the disk's it
# is carried over by hash, which loses the pieces that changed). WORKDIR (default $TMPDIR/bootset-$$) keeps the visits' outputs.
# What it does: mk-readlog-dist.py makes DIST's copy whose disk worker logs the pieces the guest touches; firstvisit.sh makes one fast first visit
# (fresh profile, loopback) for each of Dolphin, Konsole and System Settings as the first app (through the browser queue, one at a time, a few
# minutes each); bootset.py reads the three logs. A visit that does not reach the app's window stops the run (nothing is written).
set -e
DIST=${1:?usage: bootset.sh DIST [WORKDIR] [--boot-dir DIR]}
shift
WORK=
BOOT=()
while [ $# -gt 0 ]; do
	case "$1" in
	--boot-dir) BOOT+=(--boot-dir "$2"); shift 2 ;;
	--prune) BOOT+=(--prune); shift ;;
	*) WORK=$1; shift ;;
	esac
done
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-${TMPDIR:-/tmp}/bootset-$$}
mkdir -p "$WORK"
DIST=$(cd "$DIST" && pwd)
python3 "$HERE/mk-readlog-dist.py" "$DIST" "$WORK/dist-rd"
RUNS=()
for app in dolphin konsole systemsettings; do
	OUT=$WORK/rd-fast-$app
	if [ ! -f "$OUT/end.txt" ]; then
		WHO=${WHO:-bootset} nice -n 5 caffeinate -dims "$HERE/firstvisit.sh" "$OUT" fast --apps $app --dist "$WORK/dist-rd" --query '?hold=0'
	fi
	grep -aq "WINDOW $app" "$OUT/err.txt" || { echo "bootset.sh: the $app visit did not reach its window: $OUT/err.txt" >&2; exit 1; }
	# (a visit whose programs ran emulated has worker_loads 0 and its reads are not the native programs' reads: tests/wasmdyn/mk-image-dist.py pitfall)
	grep -aq '"worker_loads":[1-9]' "$OUT/err.txt" || { echo "bootset.sh: the $app visit has worker_loads 0 (the program ran emulated): $OUT/err.txt" >&2; exit 1; }
	RUNS+=("$OUT")
done
python3 "$HERE/bootset.py" --dist "$DIST" "${BOOT[@]}" "${RUNS[@]}"
