#!/usr/bin/env python3
"""bootset.py [--dist DIST] [--boot-dir DIR] RUNDIR...: the boot set of each disk, from recorded first visits.

RUNDIR is the output of tests/wasmdyn/firstvisit.sh made on a mk-readlog-dist.py dist (linuxlog.json with the disk workers' `trace` and `rdsum` lines,
err.txt with the EPOCH lines of the panel, of the click on the first app and of its window), one visit per first app (dolphin, konsole, systemsettings).
Every piece the guest touched (a read or a write: both need the piece) is placed by its first touch:

  panel  the pieces touched before the panel (>= 2 windows of the window server), in the order of first touch (visits side by side: each
         visit's touch time as a fraction of its time to the panel; a piece touched in any visit is in the list)
  after  the pieces touched between the panel and the first app's window that are not in `panel`, of all the visits: the ones every app
         touched first, then those of two, then one, each in the order of first touch
  apps   the same per app (for the report; not used by the disk worker)

Writes DIR/NAME-panel.json {"disk", "id", "panel": [...], "hashes": [...]} and DIR/NAME-after.json {"disk", "id", "after": [...], "hashes": [...],
"apps": {...}} for each disk of the dist that has a hash for its pieces (release, nqs; the home disk is a copy of an empty file system: all its pieces
are brought before the machine starts, so it has no lists), the shape of tools/boot-list.py's lists: tools/r2-publish.py puts them in the manifests
(`panel`, `after`) and, when a disk's id is not the list's, carries them over by hash. DIR is docker/boot unless --boot-dir. Prints the sizes and the
overlap with the old `boot` and `warm` lists of the manifests. Regenerate for a new disk id with tests/wasmdyn/bootset.sh."""
import collections
import json
import os
import re
import sys

args = sys.argv[1:]
dist = os.path.expanduser("~/dev/rvwasm-wt/vkwg-live/dist")
boot_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docker", "boot")
runs = []
prune = False
while args:
    a = args.pop(0)
    if a == "--dist":
        dist = os.path.abspath(args.pop(0))
    elif a == "--prune":
        prune = True
    elif a == "--boot-dir":
        boot_dir = os.path.abspath(args.pop(0))
    else:
        runs.append(a)
if not runs:
    sys.exit(__doc__)

man = {n: json.load(open(os.path.join(dist, "disk", n, "manifest.json"))) for n in sorted(os.listdir(os.path.join(dist, "disk")))
       if os.path.exists(os.path.join(dist, "disk", n, "manifest.json"))}


def disk_dir(name):
    return name if name in man else ("home" if name.startswith("home-") and "home" in man else name)


def has_object(d, i):
    m = man[d]
    return bool((int(m["present"][i >> 2], 16) >> (3 - (i & 3))) & 1) and bool(m.get("hashes", [""] * (i + 1))[i])


visits = []   # {app, panel, window, touches: {(disk, piece): epoch s}}
for out in runs:
    err = open(os.path.join(out, "err.txt"), errors="replace").read()
    ep = {}
    for m in re.finditer(r"EPOCH ([\d.]+) (PANEL|LAUNCH (\w+)|WINDOW (\w+))", err):
        ep[m.group(2) if m.group(2) == "PANEL" else ("L:" + m.group(3) if m.group(3) else "W:" + m.group(4))] = float(m.group(1))
    apps = [k[2:] for k in ep if k.startswith("W:")]
    if "PANEL" not in ep or not apps:
        sys.exit("%s: no PANEL and WINDOW lines in err.txt (the visit did not get to the first app's window)" % out)
    L = json.load(open(os.path.join(out, "linuxlog.json")))
    start = {}
    for line in L["log"]:
        m = re.match(r"\[Disk ([\w-]+)\]: rdsum (\d+) \S+ calls=\d+ bytes=\d+ epoch=(\d+)", line)
        if m:
            start[m.group(1)] = (int(m.group(3)) - int(m.group(2))) / 1000
    if not start:
        sys.exit("%s: no rdsum lines: was the visit made on a mk-readlog-dist.py dist?" % out)
    touches = {}
    for line in L["log"]:
        m = re.match(r"\[Disk ([\w-]+)\]: trace (\d+) \S+ (\d+) (-?\d+) (\w+)", line)
        if m and m.group(1) in start:
            d = disk_dir(m.group(1))
            if d not in man:
                continue
            key = (d, int(m.group(3)))
            t = start[m.group(1)] + int(m.group(2)) / 1000
            if key not in touches or t < touches[key]:
                touches[key] = t
    t0 = min(start.values())
    visits.append({"out": out, "app": apps[0], "t0": t0, "panel": ep["PANEL"], "window": ep["W:" + apps[0]], "touches": touches})
    print("%s: first app %s, panel at +%.1f s, window at +%.1f s, %d pieces touched" % (out, apps[0], ep["PANEL"] - t0, ep["W:" + apps[0]] - t0, len(touches)))

os.makedirs(boot_dir, exist_ok=True)
MiB = 1
for d, m in man.items():
    if not m.get("hashes"):
        continue
    panel_rank = {}
    per_app_rank = {}
    per_app = collections.defaultdict(dict)
    in_panel = collections.defaultdict(set)
    for v in visits:
        for (dd, i), t in v["touches"].items():
            if dd != d or not has_object(d, i):
                continue
            if t <= v["panel"]:
                frac = (t - v["t0"]) / max(v["panel"] - v["t0"], 1e-6)
                panel_rank[i] = min(panel_rank.get(i, 9e9), frac)
                in_panel[v["app"]].add(i)
    for v in visits:
        for (dd, i), t in v["touches"].items():
            if dd != d or not has_object(d, i) or i in panel_rank:
                continue
            if v["panel"] < t <= v["window"]:
                frac = (t - v["panel"]) / max(v["window"] - v["panel"], 1e-6)
                per_app[v["app"]][i] = min(per_app[v["app"]].get(i, 9e9), frac)
    panel = sorted(panel_rank, key=lambda i: (panel_rank[i], i))
    count = collections.Counter(i for a in per_app.values() for i in a)
    best = {i: min(a[i] for a in per_app.values() if i in a) for i in count}
    after = sorted(count, key=lambda i: (-count[i], best[i], i))
    apps = {a: sorted(per_app[a], key=lambda i: (per_app[a][i], i)) for a in sorted(per_app)}
    hashes = m["hashes"]
    print("\n%s (id %s): panel %d pieces (%d MiB), after %d pieces (%d MiB)" % (d, m["id"][:8], len(panel), len(panel), len(after), len(after)))
    for a in sorted(in_panel):
        print("   touched before the panel in the %s visit: %d" % (a, len(in_panel[a])))
    sets = [in_panel[a] for a in in_panel]
    if len(sets) > 1:
        print("   in every visit's panel set: %d, in any: %d" % (len(set.intersection(*sets)), len(set.union(*sets))))
    for a, lst in apps.items():
        print("   after the panel, for %s: %d pieces" % (a, len(lst)))
    print("   after: in all apps %d, in two %d, in one %d" % tuple(sum(1 for i in count if count[i] == n) for n in (len(per_app), 2, 1))
          if len(per_app) >= 3 else "   after: %d pieces" % len(after))
    for key in ("boot", "warm"):
        old = set(m.get(key, []))
        if old:
            print("   old %s list: %d pieces; of them in panel %d, in after %d, in neither %d (%d MiB); of panel not in it %d, of after not in it %d" % (
                key, len(old), len(old & set(panel)), len(old & set(after)), len(old - set(panel) - set(after)), len(old - set(panel) - set(after)),
                len(set(panel) - old), len(set(after) - old)))
    if prune and d in ("release", "nqs"):
        # --prune: the held old lists (boot, warm) keep only what the new lists name: a piece in neither is read by no visit's boot or first app
        keep = set(panel) | set(after)
        for key, suffix in (("boot", ""), ("warm", "-warm")):
            old = m.get(key, [])
            new = [i for i in old if i in keep]
            drop = [i for i in old if i not in keep]
            json.dump({"disk": d, "id": m["id"], key: new, "hashes": [hashes[i] for i in new]}, open(os.path.join(boot_dir, d + suffix + ".json"), "w"),
                      separators=(",", ":"))
            print("   --prune: %s list %d -> %d pieces (%d MiB dropped)" % (key, len(old), len(new), len(drop)))
        dropped = (set(m.get("boot", [])) | set(m.get("warm", []))) - keep
        print("   --prune: %d distinct pieces (%d MiB) no longer fetched after the panel" % (len(dropped), len(dropped)))
    if d == "release" or d == "nqs":
        json.dump({"disk": d, "id": m["id"], "panel": panel, "hashes": [hashes[i] for i in panel]}, open(os.path.join(boot_dir, d + "-panel.json"), "w"),
                  separators=(",", ":"))
        json.dump({"disk": d, "id": m["id"], "after": after, "hashes": [hashes[i] for i in after], "apps": apps},
                  open(os.path.join(boot_dir, d + "-after.json"), "w"), separators=(",", ":"))
        print("   wrote %s/%s-panel.json and %s-after.json" % (boot_dir, d, d))
# the home disk: how much of its copy the boot touches before the panel (the whole copy is made before the machine starts)
if "home" in man:
    present = [i for i in range(len(man["home"]["hashes"])) if has_object("home", i)]
    for v in visits:
        n = sum(1 for (dd, i), t in v["touches"].items() if dd == "home" and has_object("home", i) and t <= v["panel"])
        print("home: %d of its %d pieces touched before the panel (%s visit)" % (n, len(present), v["app"]))
