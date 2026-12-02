#!/usr/bin/env python3
"""readlog-analyze.py OUT DIST MAPDIR [--until panel|end|EPOCH]: what a first visit fetched against what the guest read, from a firstvisit.sh run on a
mk-readlog-dist.py dist (OUT/linuxlog.json, net.jsonl, err.txt, site.log). MAPDIR holds ext4map.py's release.pkl / nqs.pkl.
Pieces fetched (net.jsonl: every .../disk/HASH.bin the page or a disk worker asked for, class by the manifests' boot / warm lists: boot = the cold boot's list,
warm = the programs' first starts, else other = read-ahead / demand beyond the lists), the 4 KiB pages of each the guest read (the `rd` lines) by the cut
(default the panel); --after-panel: only pieces fetched after it (--until end), files by bytes read (page owner from the ext4 map), the pieces fetched for under 64 KiB of use, what was fetched and not read at
all, and the time the guest's reads waited on pieces (trace lines: demand reads of a piece not yet there)."""
import collections
import json
import os
import pickle
import re
import sys

out, dist, mapdir = sys.argv[1:4]
until = "panel"
if "--until" in sys.argv:
    until = sys.argv[sys.argv.index("--until") + 1]
after = "--after-panel" in sys.argv   # only the pieces fetched after the panel (the first app's launch, with --until end)
err = open(os.path.join(out, "err.txt")).read()
ep = {}
for m in re.finditer(r"EPOCH ([\d.]+) (PANEL|LAUNCH (\w+)|WINDOW (\w+))", err):
    ep[m.group(2) if m.group(2) == "PANEL" else ("L:" + m.group(3) if m.group(3) else "W:" + m.group(4))] = float(m.group(1))
cut = ep["PANEL"] if until == "panel" else (float(until) if until != "end" else 1e12)
man = {n: json.load(open(os.path.join(dist, "disk", n, "manifest.json"))) for n in os.listdir(os.path.join(dist, "disk"))}
where = {}   # hash -> (disk, index)
cls = {}
for n, m in man.items():
    for i, h in enumerate(m.get("hashes", [])):
        if h:
            where.setdefault(h, (n, i))
    for kind in ("warm", "boot"):
        for i in m.get(kind, []):
            cls[(n, i)] = kind
maps = {}
for n in ("release", "nqs"):
    p = os.path.join(mapdir, n + ".pkl")
    if os.path.exists(p):
        maps[n] = pickle.load(open(p, "rb"))
L = json.load(open(os.path.join(out, "linuxlog.json")))
# the clock of the disk workers: epoch of each worker's start = epoch(rdsum) - ms
start = {}
rd = collections.defaultdict(list)    # (disk, piece) -> [(epoch s, hex)]
trace = []                            # (epoch s, disk, piece, fetch ms, how)
for line in L["log"]:
    m = re.match(r"\[Disk ([\w-]+)\]: rdsum (\d+) \S+ calls=\d+ bytes=\d+ epoch=(\d+)", line)
    if m:
        start[m.group(1)] = (int(m.group(3)) - int(m.group(2))) / 1000
for line in L["log"]:
    m = re.match(r"\[Disk ([\w-]+)\]: rd (\d+) \S+ (.*)", line)
    if m and m.group(1) in start:
        t = start[m.group(1)] + int(m.group(2)) / 1000
        for part in m.group(3).split():
            q, hx = part.split(":")
            rd[(m.group(1), int(q))].append((t, hx))
        continue
    m = re.match(r"\[Disk ([\w-]+)\]: trace (\d+) \S+ (\d+) (-?\d+) (\w+)", line)
    if m and m.group(1) in start:
        trace.append((start[m.group(1)] + int(m.group(2)) / 1000, m.group(1), int(m.group(3)), int(m.group(4)), m.group(5)))
if not start:
    sys.exit("no rd lines: was the run made on a mk-readlog-dist.py dist?")
t0 = min(start.values())
print("disk workers started at epoch", {k: round(v - t0, 2) for k, v in start.items()}, "(s after the first); panel at +%.1f s after the first" % (ep["PANEL"] - t0))


def pages_at(disk, piece, t):
    last = None
    for tt, hx in rd.get((disk, piece), []):
        if tt <= t:
            last = hx
    if last is None:
        return 0, 0
    bits = bin(int(last, 16))[2:].zfill(256)
    return bits.count("1"), int(last, 16)


# pieces fetched (the page's/disk worker's requests for a piece by its hash; epoch = the harness's T+ clock is not epoch: use the server's log for times)
fetched = {}   # (disk, i) -> first completion epoch (site.log: logged when the response is done)
for line in open(os.path.join(out, "site.log")):
    f = line.split()
    if len(f) == 4 and f[1].startswith("disk-") and not f[1].endswith("-site"):
        h8 = f[2]
        t = float(f[0])
        for h, (d, i) in where.items():
            pass
hash8 = collections.defaultdict(list)
for h, (d, i) in where.items():
    hash8[h[:8]].append((d, i))
for line in open(os.path.join(out, "site.log")):
    f = line.split()
    if len(f) == 4 and f[1].startswith("disk-"):
        cand = hash8.get(f[2])
        if not cand:
            continue
        # (a hash in several disks: the one the class of the log line names)
        d, i = next((c for c in cand if f[1] == "disk-" + c[0]), cand[0])
        fetched.setdefault((d, i), float(f[0]))
tot = collections.Counter()
rows = []
for (d, i), t in fetched.items():
    if t > cut or (after and t <= ep["PANEL"]):
        continue
    k = cls.get((d, i), "other")
    pg, bits = pages_at(d if d != "release" else "release", i, cut)
    rows.append((d, i, k, pg))
disknames = set(start)
print("\nfetched before the cut (%s): %d pieces" % (until, len(rows)))
for d in ("release", "nqs", "home"):
    for k in ("boot", "warm", "other"):
        sel = [r for r in rows if r[0] == d and r[2] == k]
        if not sel:
            continue
        read = sum(r[3] for r in sel) * 4096
        small = sum(1 for r in sel if r[3] * 4096 < 65536)
        none = sum(1 for r in sel if r[3] == 0)
        print("  %-8s %-6s pieces %4d  fetched %6.0f MiB  read by the guest %6.1f MiB (%2.0f%%)  pieces <64 KiB used %4d (%3.0f MiB fetched), never read %4d" %
              (d, k, len(sel), len(sel), read / 1048576, 100 * read / (len(sel) * 1048576), small, small, none))
# files by bytes read (before the cut)
for d, mp in maps.items():
    owner, files = mp["owner"], mp["files"]
    per = collections.Counter()
    meta = 0
    for (dd, i, k, pg) in rows:
        if dd != d or not pg:
            continue
    for (dk, q), lst in rd.items():
        if dk.split("-")[0] != d and dk != d:
            continue
        pg, bits = pages_at(dk, q, cut)
        for b in range(256):
            if bits >> b & 1:
                blk = q * 256 + b
                o = owner[blk] if blk < len(owner) else -1
                if o >= 0:
                    per[files[o]] += 4096
                else:
                    meta += 4096
    tot_read = sum(per.values()) + meta
    print("\n%s: pages read by the guest %.0f MiB, of it in files %.0f MiB, metadata/free %.0f MiB; top files:" % (d, tot_read / 1048576, sum(per.values()) / 1048576, meta / 1048576))
    for f, n in per.most_common(25):
        print("   %7.1f MiB  %s (file %.1f MiB)" % (n / 1048576, f, mp["size"].get(f, 0) / 1048576))
    cat = collections.Counter()
    for f, n in per.items():
        c = ("plasma/plasmashell" if "plasmashell" in f else "libraries .so" if re.search(r"\.so(\.|$)", f) else "QML/qmlc" if re.search(r"\.qml|\.qmlc|/qml/", f) else
             "icons" if "/icons/" in f else "fonts" if "/fonts/" in f else "locale/translations" if "/locale/" in f else "usr/share other" if "/share/" in f else "binaries" if "/bin/" in f or "/libexec/" in f else "other")
        cat[c] += n
    print("   by kind: " + ", ".join("%s %.0f" % (k, v / 1048576) for k, v in cat.most_common()))
# waits
wait = [(t, d, p, ms, how) for (t, d, p, ms, how) in trace if t <= cut]
bywhy = collections.defaultdict(lambda: [0, 0])
for t, d, p, ms, how in wait:
    bywhy[(d, how)][0] += 1
    bywhy[(d, how)][1] += max(ms, 0)
print("\nfirst touches of pieces by the guest before the cut, by how the piece was there (n, summed read wait ms):")
for k, v in sorted(bywhy.items()):
    print("  %-12s %-8s n=%4d  wait %7d ms" % (k[0], k[1], v[0], v[1]))
