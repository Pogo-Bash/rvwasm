#!/bin/bash
# A first visit followed by return visits, in ONE kept browser profile (HTTP cache, code cache and the disks' OPFS files all stay), with the server's
# own log of every request (serve-local-site.py REQ_LOG) as the evidence of what each visit asked for. Under the browser slot, once for the whole run:
#   (cd ~/dev/rvwasm-wt/release && tools/with-browser.sh S7 env WB=direct ~/dev/rvwasm-wt/speed-firstfiles/tests/wasmdyn/return-visit.sh OUT fast|modest DIST [--visits 3] [--query '?x=y'])
# Each visit is one coldboot.js run (Chrome started on the profile, the page opened, the panel waited for, --settle s later Chrome is closed with
# Browser.close: a person who closes the browser and comes back); the same server and port throughout (a new port is a new origin: nothing kept).
# OUT/visitN/: err.txt (panel_s and the summary), req.log (the server's request log of that visit), linuxlog.json (the page's log), site.log, load.txt.
# `fast` / `modest` are firstvisit.sh's (loopback; 20 Mbit/s + 40 ms + renderers 4x slower).
# RV_VISIT_MODE=tab: one browser, the tab closed and a new one opened (reload-visit.js style) is NOT done here: see tests/wasmdyn/reload-visit.js.
OUT=${1:?usage: return-visit.sh OUT fast|modest DIST [--visits N] [--query ?x=y]}
PROFILE=${2:?fast or modest}
DIST=${3:?dist}
shift 3
VISITS=3
QUERY=
while [ $# -gt 0 ]; do
	case "$1" in
	--visits) VISITS=$2; shift 2 ;;
	--query) QUERY=$2; shift 2 ;;
	*) echo "unknown option $1" >&2; exit 2 ;;
	esac
done
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
case "$PROFILE" in
fast) export RATE=0 LATENCY_MS=0; SLOW=1 ;;
modest) export RATE=${RATE:-2500000} LATENCY_MS=${LATENCY_MS:-40}; SLOW=${SLOW:-4} ;;
*) echo "profile: fast or modest" >&2; exit 2 ;;
esac
PORT=$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
export PACE_DISKS=all PACE_STATIC=1 ENCODE=zstd SITE_LOG="$OUT/site.log" REQ_LOG="$OUT/req.log"
: > "$SITE_LOG"; : > "$REQ_LOG"
nice -n 5 python3 "$HERE/serve-local-site.py" "$PORT" "$DIST" > "$OUT/server.txt" 2>&1 &
SRV=$!
for i in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/__stats" && break; sleep 0.2; done
PROF=$(mktemp -d "${TMPDIR:-/tmp}/rvnat-rv-XXXXXX")
if [ "$SLOW" != 1 ]; then python3 "$HERE/cpuslow.py" "$PROF" "$SLOW" & SLP=$!; fi
{ echo "profile $PROFILE rate=$RATE latency_ms=$LATENCY_MS slow=$SLOW dist=$DIST port=$PORT query=$QUERY visits=$VISITS"; date -u +%FT%TZ; } > "$OUT/profile.txt"
export CHROME=${CHROME:-"${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"}
for v in $(seq 1 "$VISITS"); do
	D="$OUT/visit$v"; mkdir -p "$D"
	: > "$REQ_LOG"; : > "$SITE_LOG"
	( while :; do echo "$(date -u +%FT%TZ) $(uptime | sed 's/.*load/load/')" >> "$D/load.txt"; sleep 30; done ) & LP=$!
	node "$HERE/coldboot.js" --url "http://127.0.0.1:$PORT/desktop$QUERY" --profile "$PROF" --site "http://127.0.0.1:$PORT" \
		--settle "${SETTLE:-8}" --dwell 3 --budget "${BUDGET:-300}" --ready-timeout "${READY_TIMEOUT:-1500}" --apps none --shot "$D" ${TRACE:+--trace-wasm "$D/wasmtrace.json"} --net-out "$D/net.jsonl" --log-out "$D/linuxlog.json" > "$D/out.txt" 2> "$D/err.txt"
	echo "exit $?" >> "$D/err.txt"
	kill $LP 2> /dev/null
	cp "$REQ_LOG" "$D/req.log"; cp "$SITE_LOG" "$D/site.log"; curl -s "http://127.0.0.1:$PORT/__stats" > "$D/stats.json"
	rm -rf "$D/codecache"; cp -R "$PROF/Default/Code Cache" "$D/codecache" 2> /dev/null
	du -sk "$PROF/Default/Cache" "$PROF/Default/Code Cache" "$PROF/Default/File System" "$PROF/Default/Storage" 2> /dev/null > "$D/profile-du.txt"
	echo "visit $v: $(grep -o '"panel_s":[^,]*' "$D/err.txt" | head -1) $(wc -l < "$D/req.log") requests, $(awk '{s+=$3} END {printf "%.1f MiB", s/1048576}' "$D/req.log") on the wire"
done
[ -n "$SLP" ] && kill $SLP 2> /dev/null
kill $SRV 2> /dev/null
[ -z "$KEEP_PROFILE" ] && rm -rf "$PROF" || echo "profile kept: $PROF"
