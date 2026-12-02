#!/usr/bin/env python3
"""firstvisit-sum.py OUT...: the yardstick numbers of firstvisit.sh's output dirs, one block per visit:
panel_s (seconds after the page was asked for), MiB the site sent before the panel by class (static = page files, kernel, boot image; dl = libraries;
disk-NAME = pieces), per app: seconds from the click to the window, MiB sent between the click and the window, peak memory (MB, `footprint`).
Bytes are what the site's server wrote (its encoded sizes: what a link carries, headers aside), from OUT/site.log, cut at the epoch of the
panel / the click / the window that err.txt records. With several dirs a final table (min / median) per profile and app."""
import collections
import json
import os
import re
import statistics
import sys


def load(run):
    err = open(os.path.join(run, "err.txt")).read()
    prof = open(os.path.join(run, "profile.txt")).read().split()[1]
    ep = {}
    for m in re.finditer(r"T\+([\d.]+) EPOCH ([\d.]+) (PANEL|LAUNCH (\w+)|WINDOW (\w+))", err):
        key = m.group(3) if m.group(3) == "PANEL" else (("L:" + m.group(4)) if m.group(4) else ("W:" + m.group(5)))
        ep[key] = float(m.group(2))
    js = [l for l in err.splitlines() if l.startswith('{"gate"')]
    summ = json.loads(js[0]) if js else {}
    log = []
    p = os.path.join(run, "site.log")
    if os.path.exists(p):
        for l in open(p):
            f = l.split()
            if len(f) == 4:
                log.append((float(f[0]), f[1], int(f[3])))
    return prof, ep, summ, log


def mib(log, lo, hi):
    c = collections.Counter()
    for t, k, n in log:
        if lo <= t < hi:
            c[k] += n
    return c


rows = collections.defaultdict(list)
for run in sys.argv[1:]:
    prof, ep, summ, log = load(run)
    t_nav = None
    start = log[0][0] if log else 0
    panel = summ.get("panel_s")
    # (the first byte logged is the page's own file, a few ms after the navigation)
    pre = mib(log, 0, ep["PANEL"]) if "PANEL" in ep else collections.Counter()
    print("%s [%s] gate %s panel %s s, peak %s MB (at the panel %s)" % (os.path.basename(run.rstrip("/")), prof, summ.get("gate"), panel, summ.get("peak_rss_mb"), summ.get("rss_at_panel_mb")))
    print("   before the panel: %.0f MiB  %s" % (sum(pre.values()) / 1048576, ", ".join("%s %.0f" % (k, v / 1048576) for k, v in sorted(pre.items(), key=lambda x: -x[1]))))
    rows[(prof, "panel")].append(panel)
    for app, a in (summ.get("apps") or {}).items():
        lo, hi = ep.get("L:" + app), ep.get("W:" + app)
        mm = mib(log, lo, hi) if lo and hi else collections.Counter()
        print("   %s: window %s s after the click; sent in between %.0f MiB %s; peak %s MB" % (app, a.get("window_after_s"), sum(mm.values()) / 1048576, dict((k, round(v / 1048576)) for k, v in mm.items()), a.get("rss_mb")))
        rows[(prof, app)].append(a.get("window_after_s"))
    rows[(prof, "peak_mb")].append(summ.get("peak_rss_mb"))
    rows[(prof, "premib")].append(sum(pre.values()) / 1048576)
if len(sys.argv) > 2:
    print("\nprofile, what: n, min, median, all")
    for (prof, what), v in sorted(rows.items()):
        v = [x for x in v if x is not None]
        if v:
            print("%s %s: n=%d min %.1f median %.1f  %s" % (prof, what, len(v), min(v), statistics.median(v), v))
