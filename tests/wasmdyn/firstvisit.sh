#!/bin/bash
# One first visit (a fresh browser profile, nothing cached) on one of the two yardstick profiles, measured:
#   tests/wasmdyn/firstvisit.sh OUT fast|modest|cpu4|net20 [--apps dolphin|konsole|systemsettings|none] [--dist DIST] [--query '?x=y'] [coldboot.js options...]
#   fast   loopback, no throttle (the site's own files still go zstd-encoded as live sends them)
#   modest 20 Mbit/s down for everything the site sends (pieces, libraries, page files, manifests: one shared link), 40 ms round trip on every
#          request, and the browser's renderer processes (the page and all Workers) 4x slower (cpuslow.py). Overrides: RATE (bytes/s),
#          LATENCY_MS, SLOW. tests/wasmdyn/throttle-proof.js shows that each of them does what it says.
# One visit starts its own site server (serve-local-site.py on a free port; its log is OUT/site.log, class totals OUT/stats.json), its own cpuslow,
# and a new profile under $TMPDIR/rvnat-* (removed at the end unless KEEP_PROFILE=1). Run it under the browser slot:
#   (cd ~/dev/rvwasm-wt/release && tools/with-browser.sh WHO sh -c 'cd ~/dev/rvwasm-wt/speed-measure && WB=direct tests/wasmdyn/firstvisit.sh OUT modest --apps dolphin')
# (without WB=direct it takes the slot itself). Default DIST: the live-equal one, ~/dev/rvwasm-wt/vkwg-live/dist (pieces in ~/dev/rvwasm-wt/site-cache).
# OUT/: err.txt (T+ lines + the JSON summary: panel_s, apps.NAME.window_after_s, peak_rss_mb, ...), net.jsonl (every request of the page and its Workers),
# site.log (every response the server paced: epoch seconds, class, name, bytes), stats.json, load.txt, the screenshots.
# Summary of several: tests/wasmdyn/firstvisit-sum.py OUT...
OUT=${1:?usage: firstvisit.sh OUT fast|modest [options]}
PROFILE=${2:?fast or modest}
shift 2
HERE=$(cd "$(dirname "$0")" && pwd)
DIST=$HOME/dev/rvwasm-wt/vkwg-live/dist
QUERY=
APPS=none
ARGS=()
while [ $# -gt 0 ]; do
	case "$1" in
	--dist) DIST=$2; shift 2 ;;
	--query) QUERY=$2; shift 2 ;;
	--apps) APPS=$2; ARGS+=(--apps "$2"); shift 2 ;;
	*) ARGS+=("$1"); shift ;;
	esac
done
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
case "$PROFILE" in
fast) export RATE=0 LATENCY_MS=0; SLOW=1 ;;
modest) export RATE=${RATE:-2500000} LATENCY_MS=${LATENCY_MS:-40}; SLOW=${SLOW:-4} ;;
cpu4) export RATE=0 LATENCY_MS=0; SLOW=${SLOW:-4} ;;   # (to split modest's time: its CPU alone)
net20) export RATE=${RATE:-2500000} LATENCY_MS=${LATENCY_MS:-40}; SLOW=1 ;;   # (and its network alone)
*) echo "profile: fast, modest (or cpu4, net20: one half of modest)" >&2; exit 2 ;;
esac
PORT=${PORT:-$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')}
export PACE_DISKS=all PACE_STATIC=1 ENCODE=zstd SITE_LOG="$OUT/site.log"
: > "$SITE_LOG"
nice -n 5 python3 "$HERE/serve-local-site.py" "$PORT" "$DIST" > "$OUT/server.txt" 2>&1 &
SRV=$!
for i in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/__stats" && break; sleep 0.2; done
if [ -n "$PROFILE_DIR" ]; then PROF=$PROFILE_DIR; mkdir -p "$PROF"; KEEP_PROFILE=1; else PROF=$(mktemp -d "${TMPDIR:-/tmp}/rvnat-fv-XXXXXX"); fi   # (PORT=N: a fixed port, needed for a return visit: the browser's caches and the disks' files belong to the page's origin. PROFILE_DIR=DIR: a profile kept from an earlier visit = a return visit; under $TMPDIR/rvnat-* so that with-browser.sh clears it)
if [ "$SLOW" != 1 ]; then python3 "$HERE/cpuslow.py" "$PROF" "$SLOW" & SLP=$!; fi
{ echo "profile $PROFILE rate=$RATE latency_ms=$LATENCY_MS slow=$SLOW dist=$DIST apps=$APPS port=$PORT"; date -u +%FT%TZ; } > "$OUT/profile.txt"
# SETTLE (default 5 s): a person clicks a few seconds after the panel; BUDGET (300 s): how long the first window may take
export CHROME=${CHROME:-"${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"}
WB=${WB:-$HOME/dev/rvwasm-wt/release/tools/with-browser.sh}
load() { echo "$(date -u +%FT%TZ) $(sysctl -n vm.swapusage | tr -s ' ') | $(uptime | sed 's/.*load/load/')"; }
( while :; do load >> "$OUT/load.txt"; sleep 30; done ) &
LP=$!
if [ "$WB" = direct ]; then RUN=(node); else RUN=("$WB" "${WHO:-S2}" node); fi
# (the first occurrence of an option wins in coldboot.js: ours come first, so the caller's own --settle etc. after them are ignored; pass them as env)
(cd $HOME/dev/rvwasm-wt/release && "${RUN[@]}" "$HERE/coldboot.js" --url "http://127.0.0.1:$PORT/desktop$QUERY" --profile "$PROF" --site "http://127.0.0.1:$PORT" \
  --settle "${SETTLE:-5}" --dwell 5 --budget "${BUDGET:-300}" --ready-timeout "${READY_TIMEOUT:-1500}" --shot "$OUT" --net-out "$OUT/net.jsonl" --log-out "$OUT/linuxlog.json" "${ARGS[@]}") > "$OUT/out.txt" 2> "$OUT/err.txt"
echo "exit $?" >> "$OUT/err.txt"
kill $LP 2> /dev/null
date -u +%FT%TZ > "$OUT/end.txt"
curl -s "http://127.0.0.1:$PORT/__stats" > "$OUT/stats.json"
[ -n "$SLP" ] && kill $SLP 2> /dev/null
kill $SRV 2> /dev/null
[ -z "$KEEP_PROFILE" ] && rm -rf "$PROF"
tail -c 600 "$OUT/err.txt" | tail -3 | cut -c1-300
