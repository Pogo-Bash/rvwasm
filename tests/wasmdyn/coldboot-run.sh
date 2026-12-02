#!/bin/bash
# One cold-profile visit, measured (tests/wasmdyn/coldboot.js under tools/with-browser.sh), into OUT/:
#   out.txt/err.txt (the harness: err.txt has the T+ lines and the JSON summary), net.jsonl (every request), load.txt (load/swap every 30 s),
#   guest-end.txt (the guest's logs at the end), the screenshots.
#   tests/wasmdyn/coldboot-run.sh OUT URL [coldboot.js options...]
# Env: WHO (the with-browser name, default coldboot), CHROME (the test Chrome), WB (with-browser.sh, default the release worktree's: its queue
# is the one that counts; WB=direct when the caller already holds the slot: `with-browser.sh WHO sh series.sh`, where series.sh makes several visits). Summary: tests/wasmdyn/coldboot-pieces.py OUT...
OUT=${1:?usage: coldboot-run.sh OUT URL [options]}
URL=${2:?}
shift 2
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
WB=${WB:-$HOME/dev/rvwasm-wt/release/tools/with-browser.sh}
export CHROME=${CHROME:-"${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"}
load() { echo "$(date -u +%FT%TZ) $(sysctl -n vm.swapusage | tr -s ' ') | $(uptime | sed 's/.*load/load/') | free%=$(memory_pressure 2>/dev/null | awk '/free percentage/{print $5}')"; }
( while :; do load >> "$OUT/load.txt"; sleep 30; done ) &
LP=$!
if [ "$WB" = direct ]; then RUN=(node); else RUN=("$WB" "${WHO:-coldboot}" node); fi
(cd $HOME/dev/rvwasm-wt/release && "${RUN[@]}" "$HERE/coldboot.js" --url "$URL" --apps none --settle 20 --ready-timeout "${READY_TIMEOUT:-900}" \
  --shot "$OUT" --net-out "$OUT/net.jsonl" "$@") > "$OUT/out.txt" 2> "$OUT/err.txt"
echo "exit $?" >> "$OUT/err.txt"
kill $LP 2> /dev/null
date -u +%FT%TZ > "$OUT/end.txt"
