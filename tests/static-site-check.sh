#!/bin/bash
# tools/static-site.sh on a made-up dist (3 pieces of 4 bytes, one of them zeros, two disks sharing a piece): the layout,
# the manifests, _headers, and that a missing or wrong piece stops it. No browser. Run: tests/static-site-check.sh
set -e
T=$(mktemp -d "${TMPDIR:-/tmp}/static-site-check.XXXXXX"); trap 'rm -rf "$T"' EXIT
S=$(cd "$(dirname "$0")/.." && pwd)
python3 - "$T" << 'PY'
import hashlib, json, os, sys
t = sys.argv[1]
os.makedirs(t + "/dist/www/dl"); os.makedirs(t + "/dist/disk/release"); os.makedirs(t + "/dist/disk/home")
open(t + "/dist/www/dev.html", "w").write("<html>page</html>")
open(t + "/dist/www/dl/aa-3.wasm", "wb").write(b"\0asm")
json.dump({"libs": [{"key": "aa-3", "url": "https://elsewhere.example/dl/aa-3.wasm"}, {"key": "bb-1", "url": "https://elsewhere.example/dl/bb-1.wasm"}]}, open(t + "/dist/www/dl/libs.json", "w"))
sha = lambda b: hashlib.sha256(b).hexdigest()
a, b = b"AAAA", b"BBBB"
for name, pieces in (("release", [a, None, b]), ("home", [a])):
    h = [sha(p) if p else "" for p in pieces]
    for i, p in enumerate(pieces):
        if p:
            open(f"{t}/dist/disk/{name}/%06d" % i, "wb").write(p)
    json.dump({"size": 4 * len(pieces), "piece": 4, "id": name, "present": "a" if len(pieces) == 3 else "8", "hashes": h,
               "base": "https://elsewhere.example/disk/", "enc": "br", "packed": "8", "panel": [0]}, open(f"{t}/dist/disk/{name}/manifest.json", "w"))
PY
"$S/tools/static-site.sh" "$T/dist" "$T/out" --net-url wss://relay.example.com/relay --dns 10.0.5.1 | tail -1
python3 - "$T" << 'PY'
import hashlib, json, os, sys
t = sys.argv[1] + "/out"
ok = lambda c, m: c or sys.exit("FAIL: " + m)
ok(open(t + "/index.html").read() == "<html>page</html>", "index.html")
ok(os.path.isfile(t + "/dev.html"), "dev.html")
ok(os.path.isfile(t + "/assets/fonts/inter.woff2") and os.path.isfile(t + "/assets/boot/kernel-750.avif"), "the start screen's pictures and fonts")
files = sorted(os.listdir(t + "/disk"))
ok(files == sorted(["home", "release", hashlib.sha256(b"AAAA").hexdigest() + ".bin", hashlib.sha256(b"BBBB").hexdigest() + ".bin"]), "pieces " + str(files))
m = json.load(open(t + "/disk/release/manifest.json"))
ok(m["base"] == "disk/" and "enc" not in m and "packed" not in m and m["panel"] == [0] and len(m["hashes"]) == 3, "manifest " + str(m))
libs = json.load(open(t + "/dl/libs.json"))["libs"]
ok(libs[0]["url"] == "aa-3.wasm" and libs[1]["url"].startswith("https://elsewhere"), "libs.json")
ok(json.load(open(t + "/rv-site.json")) == {"disk": "release", "gpu_exec": "vrend", "net_url": "wss://relay.example.com/relay", "dns": "10.0.5.1"}, "rv-site.json")
h = open(t + "/_headers").read()
ok("Cross-Origin-Opener-Policy: same-origin" in h and "Cross-Origin-Embedder-Policy: require-corp" in h, "_headers")
# the default: no network
PY
"$S/tools/static-site.sh" "$T/dist" "$T/out2" > /dev/null
grep -q '"net": "off"' "$T/out2/rv-site.json" || { echo "FAIL: net off"; exit 1; }
# a missing piece stops it and leaves nothing behind; --partial goes on
rm "$T/dist/disk/release/000002"
if "$S/tools/static-site.sh" "$T/dist" "$T/out3" 2> /dev/null; then echo "FAIL: missing piece accepted"; exit 1; fi
[ ! -e "$T/out3" ] || { echo "FAIL: half-made folder left"; exit 1; }
"$S/tools/static-site.sh" "$T/dist" "$T/out4" --partial > /dev/null 2>&1 || { echo "FAIL: --partial"; exit 1; }
# a wrong piece stops it
printf 'XXXX' > "$T/dist/disk/release/000002"
if "$S/tools/static-site.sh" "$T/dist" "$T/out5" 2> /dev/null; then echo "FAIL: wrong piece accepted"; exit 1; fi
# an invalid relay address is refused
if "$S/tools/static-site.sh" "$T/dist" "$T/out6" --net-url http://x.example 2> /dev/null; then echo "FAIL: bad --net-url"; exit 1; fi
# --packed: the packed file is copied, `enc` and `packed` are kept (bit set for the pieces that have one), _headers sends br
rm "$T/dist/disk/release/000002"; printf 'BBBB' > "$T/dist/disk/release/000002"
mkdir "$T/pack"
python3 - "$T" << 'PY'
import hashlib, json, sys
t = sys.argv[1]
a = hashlib.sha256(b"AAAA").hexdigest()
open(f"{t}/pack/{a}.br.bin", "wb").write(b"packed-A")
json.dump({a: 8, hashlib.sha256(b"BBBB").hexdigest(): 0}, open(t + "/pack/packed.json", "w"))
PY
"$S/tools/static-site.sh" "$T/dist" "$T/out7" --packed "$T/pack" > /dev/null
python3 - "$T" << 'PY'
import hashlib, json, os, sys
t = sys.argv[1] + "/out7"
m = json.load(open(t + "/disk/release/manifest.json"))
ok = lambda c, x: c or sys.exit("FAIL: " + x)
ok(m["enc"] == "br" and m["packed"] == "8" and m["base"] == "disk/", "packed manifest " + str(m))
ok(os.path.isfile(t + "/disk/" + hashlib.sha256(b"AAAA").hexdigest() + ".br.bin"), "packed file copied")
ok("Content-Encoding: br" in open(t + "/_headers").read(), "_headers br rule")
PY
echo "static-site-check: OK"
