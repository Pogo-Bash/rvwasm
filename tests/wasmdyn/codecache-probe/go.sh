#!/bin/bash
# bash go.sh OUT : the variants A, B, D (run 8 s) and C (B with a 25 s run), two visits each, a fresh profile per variant; run under with-browser.sh
HERE=$(cd "$(dirname "$0")" && pwd); OUT=${1:?out}; mkdir -p "$OUT/dist/www" "$OUT/dist/disk"
python3 "$HERE/mkmod.py" "$OUT/dist/www/m.wasm" 60000 > /dev/null; python3 "$HERE/mkmod.py" "$OUT/dist/www/m64.wasm" 60000 mem64 > /dev/null; cp "$HERE/p.html" "$HERE/w.js" "$OUT/dist/www/"
export CHROME=${CHROME:-"${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"}
PORT=18920
ENCODE=zstd REQ_LOG="$OUT/req.log" python3 "$HERE/../serve-local-site.py" $PORT "$OUT/dist" > "$OUT/server.txt" 2>&1 & S=$!
sleep 2
for v in ${VARIANTS:-A:8000 B:8000 D:8000 B:25000}; do
  IFS=: read m r x <<< "$v"; P=$(mktemp -d "${TMPDIR:-/tmp}/rvnat-cc-XXXXXX")
  node "$HERE/run.js" --url http://127.0.0.1:$PORT --mode $m --run $r --profile $P --visits 2 --extra "$x" --out "$OUT/$m-$r-${x//[^a-z0-9]/}"
done | tee "$OUT/results.txt"
kill $S
