#!/usr/bin/env python3
"""readattr.py OUT MAPDIR FILEPAT...: which guest task was created just before the first reads of a file (S6).
OUT = a firstvisit.sh run on a mk-readlog-dist.py dist, with OUT/linuxlog.json and linuxlog.json.switches.json (tasks made: time, parent, child, and the
comm each task ended with). MAPDIR = ext4map.py's release.pkl / nqs.pkl. For each file whose path contains a FILEPAT: pages read, first and last read time
(seconds after the first disk worker started), and the tasks (name, parent) created in the 3 s before the first read and during the burst."""
import collections, json, os, pickle, re, sys
out, mapdir = sys.argv[1:3]
pats = sys.argv[3:]
L = json.load(open(os.path.join(out, "linuxlog.json")))
S = json.load(open(os.path.join(out, "linuxlog.json.switches.json")))
page_epoch = lambda ms: (L["epoch"] - (L["now"] - ms)) / 1000
start = {}
for line in L["log"]:
    m = re.match(r"\[Disk ([\w-]+)\]: rdsum (\d+) \S+ calls=\d+ bytes=\d+ epoch=(\d+)", line)
    if m: start[m.group(1)] = (int(m.group(3)) - int(m.group(2))) / 1000
t0 = min(start.values())
err = open(os.path.join(out, "err.txt")).read()
EP = {}
for m in re.finditer(r"EPOCH ([\d.]+) (PANEL|LAUNCH (\w+)|WINDOW (\w+))", err):
    EP[m.group(2).split()[0]] = float(m.group(1))
print("(times are seconds relative to the PANEL, LAUNCH = click %.1f, WINDOW %.1f)" % (EP.get("LAUNCH", 0) - EP["PANEL"], EP.get("WINDOW", 0) - EP["PANEL"]))
t0 = EP["PANEL"]
maps = {n: pickle.load(open(os.path.join(mapdir, n + ".pkl"), "rb")) for n in ("release", "nqs")}
ev = collections.defaultdict(list)   # file -> [(t, pages new)]
seen = collections.defaultdict(int)
for line in L["log"]:
    m = re.match(r"\[Disk ([\w-]+)\]: rd (\d+) \S+ (.*)", line)
    if not m or m.group(1) not in start: continue
    d = m.group(1); t = start[d] + int(m.group(2)) / 1000
    if d not in maps: continue
    owner, files = maps[d]["owner"], maps[d]["files"]
    for part in m.group(3).split():
        q, hx = part.split(":"); q = int(q); bits = int(hx, 16)
        # (the log line carries the pages read since the last line of that piece)
        for b in range(256):
            if bits >> b & 1:
                blk = q * 256 + b
                o = owner[blk] if blk < len(owner) else -1
                if o >= 0: ev[(d, files[o])].append(t)
names = S["names"]
tasks = [(page_epoch(ms), parent, child) for ms, k, parent, child in S["switches"] if k == "C"]
def nm(a):
    return names.get(str(a), "?")
for (d, f), ts in sorted(ev.items(), key=lambda x: -len(x[1])):
    if not any(p in f for p in pats): continue
    ts.sort()
    print("\n%s:%s  pages %d (%.1f MiB)  first %.2f s  last %.2f s" % (d, f, len(ts), len(ts) * 4096 / 1048576, ts[0] - t0, ts[-1] - t0))
    h = collections.Counter(int((t - t0) // 1) for t in ts)
    print("    MiB per second:", " ".join("%d:%.1f" % (k, v * 4096 / 1048576) for k, v in sorted(h.items())))
    near = [(t - t0, nm(c), nm(p)) for t, p, c in tasks if ts[0] - 4 <= t <= ts[-1] + 0.5]
    for t, c, p in near[-12:]:
        print("    task %.2f s  %s  (parent %s)" % (t, c, p))
