#!/bin/sh
# Make a folder that any static web host can serve (docs/static-hosting.md): the machine's page, a rv-site.json,
# the disks (manifests and pieces) and a _headers file with the two headers the page needs.
#
#   tools/static-site.sh DIST OUT [options]
#
# DIST     a dist (www/ and disk/NAME/ as docker/release.sh or tools/pack-www.sh make it; disk/NAME/ holds
#          manifest.json and the pieces 000000, 000001, ...)
# OUT      the folder to make (new or empty). Put its contents on the host.
#
#   --disk NAME      the disk a page without ?disk= boots (default release)
#   --disks A,B      the disks to include (default: every one in DIST/disk)
#   --gpu-exec EXEC  rv-site.json gpu_exec: vrend (default), webgpu or auto
#   --net-url URL    rvRelay at this address (wss://HOST[:PORT][/PATH]; ws:// only for localhost). Default: no
#                    network ("net": "off" in rv-site.json, so the page does not look for a relay)
#   --dns ADDRESS    rv-site.json dns (with --net-url: the resolver the relay hands out, e.g. 10.0.5.1)
#   --packed DIR     keep the brotli-packed pieces of tools/pack-pieces.js (DIR/HASH.br.bin) next to the whole ones and
#                    send them with Content-Encoding: br (the _headers file says so). Only for hosts that send that header
#   --base URL       the pieces are on another server, at URL (ending in /disk/): not copied into OUT, the manifests
#                    name URL. Needs --pieces DIR
#   --pieces DIR     with --base: write the pieces (and packed ones) to DIR, laid out as URL expects them
#   --copy           copy files (default: hard links where DIST and OUT are on one file system)
#   --no-verify      do not check every piece's sha256 against the manifest
#   --partial        skip pieces the dist lacks instead of stopping (a machine that reads one fails; for tests)
#
# Whole pieces are the default: the manifests lose `enc` and `packed`, and `base` names the pieces' folder on the
# host itself (disk/, in files HASH.bin). Prints the number of files, the size and the largest file.
RV_TREE=$(cd "$(dirname "$0")/.." && pwd) exec python3 -I - "$@" << 'PYTHON'
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

ap = argparse.ArgumentParser(prog="tools/static-site.sh")
ap.add_argument("dist")
ap.add_argument("out")
ap.add_argument("--disk", default="release")
ap.add_argument("--disks")
ap.add_argument("--gpu-exec", default="vrend", choices=["vrend", "webgpu", "auto"])
ap.add_argument("--net-url")
ap.add_argument("--dns")
ap.add_argument("--packed")
ap.add_argument("--base")
ap.add_argument("--pieces")
ap.add_argument("--copy", action="store_true")
ap.add_argument("--no-verify", action="store_true")
ap.add_argument("--partial", action="store_true")
a = ap.parse_args()


made_out = False


def die(text):
    if made_out:
        shutil.rmtree(out, ignore_errors=True)   # (not left half made)
    sys.exit("static-site: " + text)


dist, out = os.path.abspath(a.dist), os.path.abspath(a.out)
www, disks_dir = os.path.join(dist, "www"), os.path.join(dist, "disk")
if not os.path.isfile(os.path.join(www, "dev.html")):
    die(f"{www}/dev.html is not there: DIST must hold www/ and disk/ (docker/release.sh, tools/pack-www.sh)")
if a.base and not a.pieces:
    die("--base needs --pieces DIR (where to write the pieces that URL will serve)")
if a.pieces and not a.base:
    die("--pieces is for --base")
if a.base and not re.match(r"^https?://", a.base):
    die("--base must be an http(s) address")
if a.net_url and not re.match(r"^wss?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9_/-]*)?$", a.net_url):
    die("--net-url must look like wss://HOST[:PORT][/PATH] (the page ignores any other)")
if a.dns and not re.match(r"^10\.0\.5\.\d{1,3}$", a.dns):
    die("--dns must be an address of rvRelay's network (10.0.5.N)")
if a.dns and not a.net_url:
    die("--dns goes with --net-url")
if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
    die(f"{out} exists and is not an empty folder")
names = a.disks.split(",") if a.disks else sorted(
    n for n in (os.listdir(disks_dir) if os.path.isdir(disks_dir) else []) if os.path.isfile(os.path.join(disks_dir, n, "manifest.json")))
if not names:
    die(f"no disks in {disks_dir}")
if a.disk not in names:
    die(f"the default disk {a.disk!r} is not among the disks {names} (--disk NAME)")
for n in names:
    if not os.path.isfile(os.path.join(disks_dir, n, "manifest.json")):
        die(f"no {disks_dir}/{n}/manifest.json")
packed_sizes = {}
if a.packed:
    with open(os.path.join(a.packed, "packed.json")) as f:
        packed_sizes = json.load(f)

made_out = not os.path.exists(out)
os.makedirs(out, exist_ok=True)
piece_root = os.path.abspath(a.pieces) if a.pieces else out
if a.pieces:
    os.makedirs(piece_root, exist_ok=True)
    if os.listdir(piece_root):
        die(f"{piece_root} is not empty")
use_link = not a.copy


def put(src, dst):
    """src to dst: a hard link when it can be one (a new file for every change, so DIST is never edited through OUT)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if use_link:
        try:
            os.link(src, dst)
            return
        except OSError:
            pass
    shutil.copyfile(src, dst)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


# 1. the page and everything the machine loads from www/
for root, _dirs, files in os.walk(www):
    for name in files:
        src = os.path.join(root, name)
        put(src, os.path.join(out, os.path.relpath(src, www)))
# the machine at /: dev.html, which boots by itself (it is also there as /dev.html)
put(os.path.join(www, "dev.html"), os.path.join(out, "index.html"))

# the start screen's pictures and the page's fonts (without them it is words in the system's fonts)
assets = os.path.join(os.environ["RV_TREE"], "site", "assets")
for folder in ("boot", "fonts"):
    for name in sorted(os.listdir(os.path.join(assets, folder)) if os.path.isdir(os.path.join(assets, folder)) else []):
        put(os.path.join(assets, folder, name), os.path.join(out, "assets", folder, name))

# 2. dl/libs.json: addresses of the library files that are in dl/ become relative to the file (the published one names the
# project's own bucket, whose cross-origin policy lets other sites' pages fail and fall back one by one)
libs = os.path.join(out, "dl", "libs.json")
if os.path.isfile(libs):
    with open(libs) as f:
        manifest = json.load(f)
    own = 0
    for lib in manifest.get("libs", []):
        if os.path.isfile(os.path.join(out, "dl", lib["key"] + ".wasm")):
            lib["url"] = lib["key"] + ".wasm"
            own += 1
    os.unlink(libs)
    write(libs, json.dumps(manifest, separators=(",", ":")))
    print(f"static-site: dl/libs.json: {own} of {len(manifest.get('libs', []))} libraries are served from dl/")

# 3. the disks
seen = set()
missing = 0
bad = []
jobs = []   # (piece source, hash)
for name in names:
    src_dir = os.path.join(disks_dir, name)
    with open(os.path.join(src_dir, "manifest.json")) as f:
        m = json.load(f)
    hashes = m.get("hashes")
    count = (m["size"] + m["piece"] - 1) // m["piece"]
    if not isinstance(hashes, list) or len(hashes) != count:
        die(f"{name}: the manifest has no `hashes` for its {count} pieces (tools/split-disk.py writes them)")
    m.pop("enc", None)
    m.pop("packed", None)
    m["base"] = a.base if a.base else "disk/"
    if m["base"] and not m["base"].endswith("/"):
        m["base"] += "/"
    bits = [0] * count
    for i, h in enumerate(hashes):
        if not h:
            continue
        if not re.match(r"^[0-9a-f]{64}$", h):
            die(f"{name}: piece {i} has the hash {h!r}")
        if h in seen:
            if h in packed_sizes and packed_sizes[h]:
                bits[i] = 1
            continue
        src = os.path.join(src_dir, "%06d" % i)
        if not os.path.isfile(src):
            missing += 1
            if not a.partial:
                die(f"{name}: piece {i} is not in {src_dir}/ (a dist keeps its pieces there; --partial skips the ones it lacks)")
            continue
        seen.add(h)
        want = min(m["piece"], m["size"] - i * m["piece"])
        if os.path.getsize(src) != want:
            die(f"{src} is {os.path.getsize(src)} bytes, the manifest says {want}")
        jobs.append((src, h))
        put(src, os.path.join(piece_root, "disk", h + ".bin"))
        if h in packed_sizes and packed_sizes[h]:
            bits[i] = 1
            put(os.path.join(a.packed, h + ".br.bin"), os.path.join(piece_root, "disk", h + ".br.bin"))
    if a.packed:
        m["enc"] = "br"
        m["packed"] = "".join("%x" % (bits[j] * 8 + bits[j + 1] * 4 + bits[j + 2] * 2 + bits[j + 3]) for j in range(0, count - count % 4, 4)) \
            + ("%x" % sum(bits[count - count % 4 + k] << (3 - k) for k in range(count % 4)) if count % 4 else "")
    write(os.path.join(out, "disk", name, "manifest.json"), json.dumps(m, separators=(",", ":")))
if not a.no_verify:
    def check(job):
        src, h = job
        d = hashlib.sha256()
        with open(src, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                d.update(chunk)
        return None if d.hexdigest() == h else src
    with ThreadPoolExecutor(4) as pool:
        bad = [x for x in pool.map(check, jobs) if x]
    if bad:
        die(f"{len(bad)} pieces are not what the manifest says (first: {bad[0]})")
    print(f"static-site: {len(jobs)} pieces checked against their sha256")
if missing:
    print(f"static-site: --partial: {missing} pieces are not in the dist and not in the folder", file=sys.stderr)

# 4. rv-site.json and _headers
site = {"disk": a.disk, "gpu_exec": a.gpu_exec}
if a.net_url:
    site["net_url"] = a.net_url
    if a.dns:
        site["dns"] = a.dns
else:
    site["net"] = "off"
write(os.path.join(out, "rv-site.json"), json.dumps(site) + "\n")
headers = """# Netlify and Cloudflare Pages format. The page needs both of the first two (shared memory only works when the page is
# cross-origin isolated). The pieces are named by their sha256, so they can be cached for ever.
/*
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Embedder-Policy: require-corp
/disk/*.bin
  Cache-Control: public, max-age=31536000, immutable
"""
if a.packed:
    headers += "/disk/*.br.bin\n  Content-Encoding: br\n"
write(os.path.join(out, "_headers"), headers)

# 5. the numbers
def scan(root):
    n = total = big = 0
    big_name = ""
    for r, _d, files in os.walk(root):
        for f in files:
            p = os.path.join(r, f)
            s = os.path.getsize(p)
            n += 1
            total += s
            if s > big:
                big, big_name = s, os.path.relpath(p, root)
    return n, total, big, big_name


n, total, big, big_name = scan(out)
print(f"static-site: {out}: {n} files, {total / 1048576:.1f} MiB, largest {big_name} ({big / 1048576:.2f} MiB)")
if a.pieces:
    n, total, big, big_name = scan(piece_root)
    print(f"static-site: {piece_root} (for {a.base}): {n} files, {total / 1048576:.1f} MiB, largest {big_name} ({big / 1048576:.2f} MiB)")
PYTHON
