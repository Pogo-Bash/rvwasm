#!/usr/bin/env python3
"""coldboot-pieces.py DISTDIR OUT...: what a cold visit downloaded before its panel, from coldboot-run.sh's output dirs.

DISTDIR holds disk/NAME/manifest.json of the disks that were booted (a dist, or the live manifests saved in a dir): each piece fetched from
.../disk/HASH.bin is classed by the manifest's lists (`boot`: the pieces a cold boot reads, fetched ahead by the disk worker; `warm`: what
the programs' first starts read, fetched ahead by the page once the desktop is up), else "other" (a demand read, or the disk worker's
read-ahead of the pieces after a run of reads). Bytes are the transferred sizes (DevTools encodedDataLength), MiB.
  --after-panel    also the totals after the panel up to the end of the run
"""
import collections
import json
import os
import re
import sys

args = [a for a in sys.argv[1:] if not a.startswith("--")]
dist, runs = args[0], args[1:]
man = {}
for d in sorted(os.listdir(os.path.join(dist, "disk"))):
    f = os.path.join(dist, "disk", d, "manifest.json")
    if os.path.exists(f):
        man[d] = json.load(open(f))
cls = {}
for d, m in man.items():
    h = m.get("hashes") or []
    for kind in ("boot", "warm"):
        for i in m.get(kind, []):
            cls.setdefault(h[i], set()).add(d + ":" + kind)
    for x in h:
        if x:
            cls.setdefault(x, set())


def klass(hh):
    c = cls.get(hh)
    return "unknown (not in the manifests)" if c is None else ("+".join(sorted(c)) if c else "other")


for run in runs:
    err = open(os.path.join(run, "err.txt")).read()
    m = re.search(r"T\+([\d.]+) PANEL UP", err)
    panel = float(m.group(1)) if m else None
    pre, post = collections.Counter(), collections.Counter()
    first = {}
    for line in open(os.path.join(run, "net.jsonl")):
        r = json.loads(line)
        mm = re.match(r"https?://[^/]+/disk/([0-9a-f]{64})\.bin", r.get("url", ""))
        if not mm:
            continue
        k = (klass(mm.group(1)), "page" if r.get("who") == "page" else "disk worker")
        b = r.get("bytes") or 0
        (pre if panel and r["t"] <= panel else post)[k] += b
    gm = re.search(r'"gate":"(\w+)"', err)
    print("%s: panel %s s, %s" % (run, panel, "gate " + gm.group(1) if gm else "no summary"))
    print("  before the panel: %.0f MiB" % (sum(pre.values()) / 1048576))
    for k, v in sorted(pre.items(), key=lambda x: -x[1]):
        print("    %-12s %-34s %6.0f" % (k[1], k[0], v / 1048576))
    if "--after-panel" in sys.argv:
        print("  after the panel: %.0f MiB" % (sum(post.values()) / 1048576))
        for k, v in sorted(post.items(), key=lambda x: -x[1]):
            print("    %-12s %-34s %6.0f" % (k[1], k[0], v / 1048576))
