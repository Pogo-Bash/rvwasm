#!/usr/bin/env python3
"""boot-split.py DISK RUN... [--boot-dir docker/boot] [--margin SECONDS] [--dry-run]: the boot list cut at the panel.

A cold boot fetches the manifest's `boot` list ahead; at the panel it had touched (read or written) 480 MiB of the 1.1 GiB the page had
fetched: the rest is the list's tail (pieces that something touches later, or in another boot) and read-ahead. This puts the pieces the
boot touched BEFORE the panel in `boot` (docker/boot/DISK.json), in the order the boot touched them, and the old list's other pieces at the
end of the `warm` list (docker/boot/DISK-warm.json: the page fetches those once the desktop is up and idle), so that nothing is lost,
only moved behind the panel.

RUN is a tests/wasmdyn/coldboot-run.sh output dir of a visit with ?trace on the address (err.txt has the LOG lines
"[Disk NAME]: trace MS DISK PIECE FETCH_MS HOW" that coldboot.js dumps every 6 s, and the PANEL UP line). A piece counts as before the
panel when the dump that carried its line was made up to --margin seconds (default 6: one dump) after the panel came up. With several runs a
piece counts when any run had it, ordered by its median time.
--manifest: the disk's manifest.json (its id must be the lists'), the source of the hashes.
"""
import argparse
import json
import os
import re
import statistics
import sys

ap = argparse.ArgumentParser()
ap.add_argument("disk")
ap.add_argument("runs", nargs="+")
ap.add_argument("--boot-dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docker", "boot"))
ap.add_argument("--margin", type=float, default=6)
ap.add_argument("--manifest", required=True, help="the disk's manifest.json (a dist's: its id must be the lists')")
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()

boot_file = os.path.join(a.boot_dir, a.disk + ".json")
warm_file = os.path.join(a.boot_dir, a.disk + "-warm.json")
boot = json.load(open(boot_file))
warm = json.load(open(warm_file)) if os.path.exists(warm_file) else {"disk": a.disk, "id": boot["id"], "warm": [], "hashes": []}
assert boot["id"] == warm["id"], "the boot and warm lists are of different disks"
manifest = json.load(open(a.manifest))
assert manifest["id"] == boot["id"], "the manifest is of disk %s, the lists of %s" % (manifest["id"], boot["id"])
hashes = {i: h for i, h in enumerate(manifest["hashes"]) if h}

times = {}  # piece -> [worker ms, ...]
for run in a.runs:
    err = open(os.path.join(run, "err.txt")).read()
    pm = re.search(r"T\+([\d.]+) PANEL UP", err)
    if not pm:
        sys.exit("%s: no PANEL UP line" % run)
    panel = float(pm.group(1))
    n = 0
    for line in err.splitlines():
        m = re.match(r"T\+([\d.]+) LOG \[Disk [^\]]*\]: trace (\d+) (\S+) (\d+) (-?\d+) (\w+)", line)
        if not m or m.group(3) != a.disk or float(m.group(1)) > panel + a.margin:
            continue
        times.setdefault(int(m.group(4)), []).append(int(m.group(2)))
        n += 1
    print("%s: panel at %.1f s, %d pieces of %s touched before it" % (run, panel, n, a.disk))

touched = sorted(times, key=lambda p: statistics.median(times[p]))
tset = set(touched)
tail = [p for p in boot["boot"] if p not in tset]
missing = [p for p in touched if p not in hashes]  # (a piece of zeros has no hash and is never fetched)
touched = [p for p in touched if p in hashes]
tset = set(touched)
tail = [p for p in boot["boot"] if p not in tset]
print("%s: boot list %d -> %d pieces (%d touched, of which %d were not on the old list); %d moved behind the panel (warm list %d -> %d)" % (
    a.disk, len(boot["boot"]), len(touched), len(touched), len(tset - set(boot["boot"])), len(tail),
    len(warm["warm"]), len(warm["warm"]) + len([p for p in tail if p not in set(warm["warm"])])))
if a.dry_run:
    sys.exit(0)
have = set(warm["warm"])
warm["warm"] = warm["warm"] + [p for p in tail if p not in have]
warm["hashes"] = [hashes[p] for p in warm["warm"]]
boot["boot"] = touched
boot["hashes"] = [hashes[p] for p in touched]
json.dump(boot, open(boot_file, "w"))
json.dump(warm, open(warm_file, "w"))
