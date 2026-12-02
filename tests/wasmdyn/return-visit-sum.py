#!/usr/bin/env python3
"""return-visit-sum.py OUT...: per visit of return-visit.sh runs (OUT/visitN/): the panel time, the start marks, and the server's request log as
bytes and request counts by kind (200 = sent, 304 = asked and answered unchanged; a file the browser used without asking has no line).
  python3 return-visit-sum.py OUT [OUT...]"""
import json
import os
import re
import sys


def kind(path):
    p = path.split("?")[0]
    if p.startswith("/disk/") and p.endswith("manifest.json"):
        return "manifests"
    if p.startswith("/disk/"):
        return "pieces"
    if p.startswith("/dl/"):
        return "libs"
    if p.startswith("/relay") or p == "/rv-site.json":
        return "site+relay"
    if p.endswith(".wasm"):
        return "kernel"
    if p.endswith(".cpio.gz"):
        return "bootimage"
    if p in ("/desktop", "/dev.html", "/"):
        return "page"
    return "scripts"


def visit(d):
    err = open(os.path.join(d, "err.txt")).read() if os.path.exists(os.path.join(d, "err.txt")) else ""
    summary = {}
    for line in err.splitlines():
        if line.startswith("{") and '"panel_s"' in line:
            try:
                summary = json.loads(line)
            except ValueError:
                pass
    rows = {}
    n304 = 0
    first = None
    first_piece = None
    for line in open(os.path.join(d, "req.log")) if os.path.exists(os.path.join(d, "req.log")) else []:
        t, code, length, enc, cond, path = line.rstrip("\n").split(" ", 5)
        k = kind(path)
        first = float(t) if first is None else first
        if k == "pieces" and first_piece is None:
            first_piece = float(t) - first   # (seconds after the visit's first request: when the first disk piece was asked for)
        r = rows.setdefault(k, {"n": 0, "n304": 0, "bytes": 0, "cond": 0})
        r["n"] += 1
        r["bytes"] += int(length or 0) if code == "200" else 0
        r["n304"] += code == "304"
        r["cond"] += cond == "cond"
    summary["first_piece_s"] = None if first_piece is None else round(first_piece, 2)
    return summary, rows


for out in sys.argv[1:]:
    print("==", out)
    for d in sorted(x for x in os.listdir(out) if re.match(r"visit\d+$", x)):
        s, rows = visit(os.path.join(out, d))
        total = sum(r["bytes"] for r in rows.values())
        print("%s: panel %s s, gate %s, start marks %s, peak %s MB, first piece asked %s s, wire %.2f MiB in %d requests" % (
            d, s.get("panel_s"), s.get("gate"), json.dumps(s.get("start_marks")), s.get("peak_rss_mb"), s.get("first_piece_s"), total / 1048576, sum(r["n"] for r in rows.values())))
        for k in ("page", "scripts", "kernel", "bootimage", "site+relay", "manifests", "libs", "pieces"):
            if k in rows:
                r = rows[k]
                print("    %-11s %4d requests (%d 304, %d conditional) %10.3f MiB" % (k, r["n"], r["n304"], r["cond"], r["bytes"] / 1048576))
