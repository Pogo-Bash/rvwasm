#!/usr/bin/env python3
# dbus-waits.py RUNDIR [MIN_MS] (a boot-waits.js directory of a boot whose desktop script ran `dbus-monitor --session > /root/dbus-monitor.log`): the session bus's method calls (dbus-monitor's default output, guest-dbusmon.txt) with the time
# each waited for its reply, on the page's clock (seconds after the navigate), and the bus names as they were taken.
import json, os, re, sys
d = sys.argv[1]; min_ms = float(sys.argv[2]) if len(sys.argv) > 2 else 40
S = json.load(open(os.path.join(d, "summary.json")))
c = S["calib"]; u_read = float(c["uptime"].split()[0]); now_mid = (c["now_before"] + c["now_after"]) / 2000.0
mi = open(os.path.join(d, "guest-marks-init.txt"), errors="replace").read()
import datetime
dateset_u = dateset_wall = None
for line in mi.splitlines():
    m = re.match(r"(/\S+) (\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d+) ([+-]\d{4})", line)
    if m and m.group(1).endswith("t.dateset"):
        dt = datetime.datetime(*[int(m.group(i)) for i in range(2, 8)]); tz = m.group(9)
        off = (int(tz[1:3]) * 3600 + int(tz[3:5]) * 60) * (1 if tz[0] == "+" else -1)
        dateset_wall = (dt - datetime.datetime(1970, 1, 1)).total_seconds() - off + int(m.group(8)[:9].ljust(9, "0")) / 1e9
    elif re.match(r"^\d+\.\d+$", line.strip()): dateset_u = float(line.strip())
w2p = lambda w: now_mid + (dateset_u + (w - dateset_wall) - u_read)
text = open(os.path.join(d, "guest-dbusmon.txt"), errors="replace").read()
if text.lstrip().startswith("H4sI"):
    import base64, gzip
    raw = re.sub(r"\s", "", text)
    try: text = gzip.decompress(base64.b64decode(raw + "=" * (-len(raw) % 4))).decode(errors="replace")
    except Exception as e: text = gzip.GzipFile(fileobj=__import__("io").BytesIO(base64.b64decode(raw[:len(raw) - len(raw) % 4]))).read(10**8).decode(errors="replace")
msgs = []
cur = None
for line in text.splitlines():
    m = re.match(r"(method call|method return|signal|error) time=(\d+\.\d+) sender=(\S+) -> destination=(\S+(?: destination\))?) (.*)", line)
    if m:
        kind, t, sender, dest, rest = m.groups()
        f = dict(re.findall(r"(\w+)=([^\s;]+)", rest))
        cur = {"kind": kind, "t": float(t), "sender": sender, "dest": dest.replace("(null destination)", "-"), "serial": f.get("serial"), "reply": f.get("reply_serial"), "member": f.get("member", ""), "iface": (f.get("interface", "") or "").split(".")[-1], "args": []}
        msgs.append(cur)
    elif cur is not None and re.match(r"\s+(string|uint32|int32|boolean|object path) ", line):
        cur["args"].append(line.strip().split(" ", 1)[1].strip('"'))
names = {}
calls = {}
rows = []
for m in msgs:
    if m["kind"] == "signal" and m["member"] == "NameOwnerChanged" and len(m["args"]) >= 3 and m["args"][2]:
        names[m["args"][2]] = m["args"][0] if not m["args"][0].startswith(":") else names.get(m["args"][2], m["args"][2])
        if not m["args"][0].startswith(":"): rows.append((w2p(m["t"]), "name %s taken by %s" % (m["args"][0], m["args"][2])))
    if m["kind"] == "method call": calls[(m["sender"], m["serial"])] = m
    if m["kind"] in ("method return", "error") and m["reply"]:
        callm = calls.pop((m["dest"], m["reply"]), None)
        if callm:
            ms = (m["t"] - callm["t"]) * 1000
            if ms >= min_ms or callm["member"] in ("StartServiceByName",):
                rows.append((w2p(callm["t"]), "%7.0f ms  %s -> %s %s.%s %s%s" % (ms, callm["sender"], callm["dest"], callm["iface"], callm["member"], callm["args"][:1], " ERROR" if m["kind"] == "error" else "")))
for k, callm in calls.items():
    rows.append((w2p(callm["t"]), "  no reply  %s -> %s %s.%s %s" % (callm["sender"], callm["dest"], callm["iface"], callm["member"], callm["args"][:1])))
rows.sort()
nm = lambda s: s
print("panel %s s; unique names: %s" % (S.get("panel_s"), ", ".join("%s=%s" % (k, v) for k, v in names.items() if not v.startswith(":"))))
for t, txt in rows: print("%7.3f  %s" % (t, txt[:150]))
