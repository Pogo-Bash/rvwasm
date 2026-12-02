#!/usr/bin/env python3
"""storage-timeline.py OUT [BIN_SECONDS]: a coldboot-run.sh visit's requests for disk pieces over time, by what answered them: the object
storage's kind (/disk/HASH.bin: 200, or failed) and the site's own (/disk/NAME/NNNNNN), made by the disk workers (not the page's fetch-ahead).
Shows when a worker leaves the storage alone after it failed, and when it comes back (serve-local-site.py's PIECE_DROP_FILE makes the failure)."""
import collections
import json
import os
import re
import sys

run = sys.argv[1]
width = float(sys.argv[2]) if len(sys.argv) > 2 else 10
err = open(os.path.join(run, "err.txt")).read()
m = re.search(r"T\+([\d.]+) PANEL UP", err)
print("%s: panel %s" % (run, m.group(1) if m else "never"))
for line in err.splitlines():
    if "HOST " in line or "INJECT " in line or "object storage failed" in line or "trying again" in line or "cannot fetch" in line:
        print("  " + line[:200])
bins = collections.defaultdict(collections.Counter)
for line in open(os.path.join(run, "net.jsonl")):
    r = json.loads(line)
    u = r.get("url", "")
    if r.get("who") == "page" or "/disk/" not in u or u.endswith("manifest.json"):
        continue
    kind = "storage" if re.search(r"/disk/[0-9a-f]{64}\.bin", u) else "site"
    ok = "ok" if r.get("status") == 200 and not r.get("failed") else "FAIL"
    bins[int(r["t"] // width)][kind + " " + ok] += 1
print("  s     storage ok / FAIL    site ok / FAIL")
for b in sorted(bins):
    c = bins[b]
    print("  %4d  %6d %6d       %6d %6d" % (b * width, c["storage ok"], c["storage FAIL"], c["site ok"], c["site FAIL"]))
