#!/usr/bin/env python3
# boot-timeline.py OUTDIR [--all]: one visit's events on one clock (seconds after the page's navigate), from boot-waits.js's files.
import json, os, re, sys, collections
d = sys.argv[1]; full = "--all" in sys.argv
S = json.load(open(os.path.join(d, "summary.json")))
def rd(n):
    p = os.path.join(d, n)
    return open(p, errors="replace").read() if os.path.exists(p) else ""
# clocks: page seconds = performance.now()/1000 (the navigate is ~0). uptime u -> page: calib pair.
c = S.get("calib") or {}
u_read = float((c.get("uptime") or "0 0").split()[0]); now_mid = ((c.get("now_before") or 0) + (c.get("now_after") or 0)) / 2000.0
up2page = lambda u: now_mid + (u - u_read)
# wall -> uptime: /run/t.dateset (content = uptime when the date was set; mtime = wall then)
mi = rd("guest-marks-init.txt")
marks = []   # (page_s, source, text)
dateset_u = dateset_wall = None
for line in mi.splitlines():
    m = re.match(r"(/\S+) (\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d+) ([+-]\d{4})", line)
    if m:
        name = m.group(1); y = int(m.group(2))
        secs = int(m.group(5)) * 3600 + int(m.group(6)) * 60 + int(m.group(7)) + int(m.group(8)[:9].ljust(9, "0")) / 1e9
        if y == 1970:
            marks.append((up2page(secs + 86400 * 0), "init", name.replace("/t.", "t.").replace("/run/", "")))
        else:
            # wall: epoch seconds
            import datetime
            dt = datetime.datetime(int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)), int(m.group(7)))
            tz = m.group(9); off = (int(tz[1:3]) * 3600 + int(tz[3:5]) * 60) * (1 if tz[0] == "+" else -1)
            wall = (dt - datetime.datetime(1970, 1, 1)).total_seconds() - off + int(m.group(8)[:9].ljust(9, "0")) / 1e9
            if name.endswith("t.dateset"): dateset_wall = wall
            marks.append((None, "init", name.replace("/run/", ""), wall))
    elif re.match(r"^\d+\.\d+$", line.strip()):
        dateset_u = float(line.strip())
wall2up = (lambda w: dateset_u + (w - dateset_wall)) if dateset_u is not None and dateset_wall is not None else None
wall2page = (lambda w: up2page(wall2up(w))) if wall2up else None
ev = []
for m in marks:
    if m[0] is not None: ev.append((m[0], m[1], m[2]))
    elif wall2page: ev.append((wall2page(m[3]), m[1], m[2]))
# desktop marks and files: "name epoch.ns size"
for line in rd("guest-marks-desktop.txt").splitlines():
    m = re.match(r"(\S+) (\d+\.\d+) (\d+)$", line.strip())
    if m and wall2page:
        name = m.group(1)
        tag = "mark" if "/t." in name else "file"
        if tag == "file" and not full and not re.search(r"wayland-0$|rvgpu-0$|rvgpu-0.ready|bus$|wlserver.screen|desktop-status|ksycoca6_|xwayland.log|wlserver.log$", name): continue
        ev.append((wall2page(float(m.group(2))), tag, name.replace("/tmp/runtime-root/", "rt/") + (" (%s B)" % m.group(3) if tag == "file" else "")))
# dmesg
for line in rd("guest-dmesg.txt").splitlines():
    m = re.match(r"\[\s*(\d+\.\d+)\] (.*)", line)
    if m and (full or re.search(r"EXT4|Run /init|Unpacking|Freeing initrd|binfmt|wasm_blk|greatest stack|wda|wdb|wdc", m.group(2))):
        ev.append((up2page(float(m.group(1))), "dmesg", m.group(2)[:110]))
# processes: pid ppid (comm) state starttime_ticks
ps = rd("guest-ps.txt").splitlines()
tck = 100
for l in ps[:3]:
    if l.strip().isdigit(): tck = int(l.strip())
procs = []
for line in ps:
    m = re.match(r"(\d+) \((.*)\) (\S) (\d+)(?: (\d+) (\d+))? (\d+)$", line.strip())
    if m:
        u = int(m.group(7)) / tck
        cpu = ((int(m.group(5)) + int(m.group(6))) / tck) if m.group(5) else None
        procs.append((up2page(u), int(m.group(1)), m.group(2) + ("" if cpu is None else " cpu %.2fs" % cpu), int(m.group(4))))
for p in procs:
    if full or not re.match(r"kworker|rcu|cpuhp|migration|ksoftirqd|kthreadd|pool_work|kdevtmpfs|kswapd|khvcd|wasm-|jbd2|eth0", p[2]):
        ev.append((p[0], "proc", "pid %d %s (parent %d)" % (p[1], p[2], p[3])))
# autostart.log with Qt timestamps
for line in rd("guest-autostart.txt").splitlines():
    m = re.match(r"(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d\d\d) (.*)", line)
    if m and wall2page:
        import datetime
        local = datetime.datetime(*[int(m.group(i)) for i in range(1, 7)])
        # the guest's zone offset: from the first init mark line with a zone
        zn = re.search(r"autostart: \w+ \w+ +\d+ [\d:]+ (\w+) \d{4}", rd("guest-autostart.txt"))
        off = {"CST": -6 * 3600, "CDT": -5 * 3600, "UTC": 0, "GMT": 0}.get(zn.group(1) if zn else "UTC", 0)
        wall = (local - datetime.datetime(1970, 1, 1)).total_seconds() - off + int(m.group(7)) / 1000
        txt = m.group(8)
        if full or re.search(r"kscreen|kglobalaccel|session backend|Couldn't|timed out|activit|kded|Corona|containment|panel|Shell|ksplash|wayland", txt, re.I):
            ev.append((wall2page(wall), "qt", txt[:120]))
# dbus-monitor --profile: "type\ttimestamp\tserial\tsender\tdest\tpath\tinterface\tmember"
for line in rd("guest-dbusmon.txt").splitlines():
    f = line.split("\t")
    if len(f) >= 8 and re.match(r"\d+\.\d+", f[1]) and wall2page:
        kind, ts, sender, dest, iface, member = f[0], float(f[1]), f[3], f[4], f[6], f[7]
        if full or kind in ("mc",) and re.search(r"StartServiceByName|RequestName|GetConnectionUnixProcessID|Hello", member) or re.search(r"NameOwnerChanged|NameAcquired", member) and kind == "sig":
            ev.append((wall2page(ts), "dbus", "%s %s %s -> %s %s.%s" % (kind, f[2], sender, dest, iface.split(".")[-1], member)[:120]))
# the window server's log with Date.now() stamps (boot.diag.js): the page's wall clock, so page s = (t - origin)/1000
origin = S.get("origin") or 0
for line in rd("guest-wlserver.txt").splitlines():
    m = re.match(r"@(\d+\.\d+) (.*)", line)
    if m and origin: ev.append(((float(m.group(1)) * 1000 - origin) / 1000, "wls", m.group(2)[:120]))
# page log
for line in rd("pagelog.txt").splitlines():
    m = re.match(r"T\+(\S+) P(\S+) (.*)", line)
    if m and (full or not re.match(r"Starting cpu [1-9]", m.group(3))): ev.append((float(m.group(2)), "page", m.group(3)[:110]))
# Worker births (page records): C notes per 0.5 s, and totals between marks
sw = json.load(open(os.path.join(d, "switches.json"))) if os.path.exists(os.path.join(d, "switches.json")) else None
if sw:
    cs = sorted(s[0] / 1000 for s in sw["switches"] if s[1] == "C")
    ks = sorted(s[0] / 1000 for s in sw["switches"] if s[1] == "K")
    us = sorted(s[0] / 1000 for s in sw["switches"] if s[1] == "U")
    for u in us: ev.append((u, "page", "CPU started"))
    panel = S["panel_now_ms"] / 1000 if S.get("panel_now_ms") else None
    h = collections.Counter(int(x * 2) for x in cs if panel is None or x <= panel + 1)
    print("task births per 0.5 s:", " ".join("%d" % h.get(i, 0) for i in range(0, int(max(cs + [1]) * 2) + 1)))
    print("births before the panel: %d (Workers ended: %d)" % (sum(1 for x in cs if panel is None or x <= panel), sum(1 for x in ks if panel is None or x <= panel)))
ev.sort(key=lambda e: e[0])
print("panel %s s; navigate at %s; calib: uptime %.2f = page %.3f s (pair %s ms apart)" % (S.get("panel_s"), S.get("nav_T"), u_read, now_mid, round(((c.get("now_after") or 0) - (c.get("now_before") or 0)))))
last = None
for t, src, txt in ev:
    if S.get("panel_now_ms") and t > S["panel_now_ms"] / 1000 + 0.5 and not full: break
    births = ""
    if sw and last is not None and src in ("mark", "init"):
        n = sum(1 for x in cs if last < x <= t); births = "  [+%d births]" % n
    if src in ("mark", "init"): last = t
    print("%7.3f  %-5s %s%s" % (t, src, txt, births))
