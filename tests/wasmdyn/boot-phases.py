#!/usr/bin/env python3
# boot-phases.py RUNDIR... (boot-waits.js output directories): one row per visit: the time (s after navigate) each mark was reached and the panel; then per variant
# (the directory name before -rN) the median and minimum of each column.
import json, os, re, sys, statistics, collections
KEYS = ["init", "devn", "wda", "wdb", "dtrue", "auto", "start", "sound", "kenv", "sbus", "wls", "wsock", "psh", "panel", "p2p"]
def one(d):
    S = json.load(open(os.path.join(d, "summary.json")))
    c = S.get("calib") or {}
    if not c.get("uptime"): return None
    u_read = float(c["uptime"].split()[0]); now_mid = (c["now_before"] + c["now_after"]) / 2000.0
    up2page = lambda u: now_mid + (u - u_read)
    r = {"panel": S["panel_now_ms"] / 1000 if S.get("panel_now_ms") else None}
    mi = open(os.path.join(d, "guest-marks-init.txt"), errors="replace").read()
    dateset_u = dateset_wall = None
    import datetime
    def wall_of(m):
        dt = datetime.datetime(int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)), int(m.group(7)))
        tz = m.group(9); off = (int(tz[1:3]) * 3600 + int(tz[3:5]) * 60) * (1 if tz[0] == "+" else -1)
        return (dt - datetime.datetime(1970, 1, 1)).total_seconds() - off + int(m.group(8)[:9].ljust(9, "0")) / 1e9
    pre = {}; post = {}
    for line in mi.splitlines():
        m = re.match(r"(/\S+) (\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d+) ([+-]\d{4})", line)
        if not m:
            if re.match(r"^\d+\.\d+$", line.strip()): dateset_u = float(line.strip())
            continue
        name = m.group(1)
        if int(m.group(2)) == 1970: pre[name] = int(m.group(5)) * 3600 + int(m.group(6)) * 60 + int(m.group(7)) + int(m.group(8)[:9].ljust(9, "0")) / 1e9
        else:
            post[name] = wall_of(m)
            if name.endswith("t.dateset"): dateset_wall = post[name]
    for k, pat in (("init", "t.00-init-start"), ("devn", "t.01-devnodes"), ("wda", "t.04-wda"), ("wdb", "t.05-wdb")):
        for n, u in pre.items():
            if n.endswith(pat): r[k] = up2page(u)
    if dateset_u is not None and dateset_wall is not None:
        w2p = lambda w: up2page(dateset_u + (w - dateset_wall))
        for k, pat in (("dtrue", "t.09-debian-true"), ("auto", "t.10-autostart-launched")):
            for n, w in post.items():
                if n.endswith(pat): r[k] = w2p(w)
        for line in open(os.path.join(d, "guest-marks-desktop.txt"), errors="replace").read().splitlines():
            m = re.match(r"(\S+) (\d+\.\d+) (\d+)$", line.strip())
            if not m: continue
            n, w = m.group(1), float(m.group(2))
            for k, pat in (("start", "t.00-start"), ("sound", "t.02-sound-done"), ("kenv", "t.06-kdeenv-done"), ("sbus", "t.08-sessionbus-done"),
                           ("wls", "t.10-wlserver-started"), ("wsock", "t.11-wayland-socket"), ("psh", "t.13-plasmashell-exec-0")):
                if n.endswith(pat): r[k] = w2p(w)
    if r.get("panel") is not None and r.get("psh") is not None: r["p2p"] = r["panel"] - r["psh"]
    return r
rows = collections.OrderedDict()
for d in sys.argv[1:]:
    if not os.path.isdir(d): continue
    try: r = one(d)
    except Exception as e: print(d, "error", e); continue
    if r: rows[d] = r
print("%-22s" % "visit" + "".join("%7s" % k for k in KEYS))
for d, r in rows.items():
    print("%-22s" % os.path.basename(d)[-22:] + "".join("%7s" % ("%.2f" % r[k] if r.get(k) is not None else "-") for k in KEYS))
by = collections.defaultdict(list)
for d, r in rows.items(): by[re.sub(r"-r\d+$", "", os.path.basename(d))].append(r)
print()
for v, rs in by.items():
    for stat, f in (("median", statistics.median), ("min", min)):
        print("%-22s" % (v + " " + stat + " n=%d" % len(rs)) + "".join("%7s" % ("%.2f" % f([r[k] for r in rs if r.get(k) is not None]) if any(r.get(k) is not None for r in rs) else "-") for k in KEYS))
