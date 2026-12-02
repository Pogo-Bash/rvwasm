#!/usr/bin/env python3
"""mk-readlog-dist.py DIST OUT: a copy of a dist (symlinks, except one file) whose disk-worker.js tells what the guest really READS of each piece:
every 500 ms of reading, one `rd` line per few pieces whose 4 KiB pages read changed: "rd MS DISK piece:HEX ...", HEX = 256 bits, bit n = page n
of the piece was read (a read of any byte of a page marks the page; the guest's block reads are page-cache fills, with the kernel's read-ahead in them),
plus "rdsum MS DISK calls=N bytes=N epoch=EPOCHMS" (reads and bytes asked for since the start) and the worker's trace lines on ("trace MS DISK piece FETCHMS how":
first touch of a piece; FETCHMS = how long the read waited for it, how = demand|ahead|boot|kept). Nothing else changes: fetching, pools, order.
Serve OUT with serve-local-site.py as any dist; coldboot.js --log-out FILE writes the page's whole log (these lines too); readlog-analyze.py reads it."""
import os
import sys

src, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
os.makedirs(out + "/www", exist_ok=True)
for name in os.listdir(src):
    if name != "www" and not os.path.exists(out + "/" + name):
        os.symlink(src + "/" + name, out + "/" + name)
for name in os.listdir(src + "/www"):
    if name != "disk-worker.js" and not os.path.lexists(out + "/www/" + name):
        os.symlink(src + "/www/" + name, out + "/www/" + name)
s = open(src + "/www/disk-worker.js").read()
a = "const trace_on = !!globalThis.DISK_TRACE || /[?&]trace\\b/.test((self.location && self.location.search) || \"\");"
assert a in s
s = s.replace(a, "const trace_on = true;   // (mk-readlog-dist.py)")
b = "let last_piece = -1;\n"
assert b in s
s = s.replace(b, b + '''
// (mk-readlog-dist.py) what was read of each piece: 4 KiB pages touched, flushed as log lines
const rd_map = new Map(), rd_changed = new Set();
let rd_calls = 0, rd_bytes = 0, rd_flushed = 0;
const rd_note = (piece, within, count) => {
  rd_calls++; rd_bytes += count;
  let m = rd_map.get(piece);
  if (!m) { m = new Uint8Array(256); rd_map.set(piece, m); }
  for (let p = Math.floor(within / 4096), e = Math.floor((within + count - 1) / 4096); p <= e; p++) {
    if (!m[p]) { m[p] = 1; rd_changed.add(piece); }
  }
  const now = Date.now();
  if (now - rd_flushed >= 500) {
    rd_flushed = now;
    const parts = [];
    for (const q of rd_changed) {
      const m2 = rd_map.get(q); let hex = "";
      for (let i = 0; i < 256; i += 4) hex += (m2[i] | m2[i + 1] << 1 | m2[i + 2] << 2 | m2[i + 3] << 3).toString(16);
      parts.push(q + ":" + hex);
      if (parts.length == 6) { log("rd " + (now - started_at) + " " + disk_name + " " + parts.join(" ")); parts.length = 0; }
    }
    if (parts.length) log("rd " + (now - started_at) + " " + disk_name + " " + parts.join(" "));
    rd_changed.clear();
    log("rdsum " + (now - started_at) + " " + disk_name + " calls=" + rd_calls + " bytes=" + rd_bytes + " epoch=" + now);
  }
};
''',1)
c = "      bring(piece);\n      if (trace_on && !traced[piece]) {"
assert c in s
s = s.replace(c, "      if (!write) rd_note(piece, within, count);\n" + c)
open(out + "/www/disk-worker.js", "w").write(s)
print("wrote", out + "/www/disk-worker.js")
