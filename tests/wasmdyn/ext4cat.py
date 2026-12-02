#!/usr/bin/env python3
"""ext4cat.py DISTDIR NAME PKL PATH [PATH...]: print files of a disk (release, nqs, home) from the pieces without mounting (PKL = ext4map.py's pickle of
that disk, which must carry the extents). A path ending in / lists the directory's entries known to the map. PIECES as in ext4map.py."""
import json, os, pickle, sys
dist, name, pkl = sys.argv[1:4]
PIECES = os.environ.get("PIECES", os.path.expanduser("~/dev/rvwasm-wt/site-cache"))
man = json.load(open(os.path.join(dist, "disk", name, "manifest.json")))
H, PS = man["hashes"], man["piece"]
d = pickle.load(open(pkl, "rb"))
files, ext, size = d["files"], d["extents"], d["size"]
cache = {}
def piece(i):
    if i not in cache:
        if len(cache) > 40: cache.clear()
        f = PIECES + "/" + H[i] + ".bin"
        cache[i] = open(f, "rb").read() if H[i] and os.path.exists(f) else bytes(PS)
    return cache[i]
def read_file(idx):
    out = bytearray(size[files[idx]])
    for lb, st, ln in ext.get(idx, []):
        for k in range(ln):
            off = (st + k) * 4096; i, w = divmod(off, PS)
            o = (lb + k) * 4096
            if o < len(out): out[o:o + 4096] = piece(i)[w:w + 4096][:len(out) - o]
    return bytes(out)
for p in sys.argv[4:]:
    if p.endswith("/"):
        for f in files:
            if f.startswith(p) and "/" not in f[len(p):].rstrip("/"): print(f, size.get(f, ""))
    else:
        print("##### " + p, file=sys.stderr)
        sys.stdout.buffer.write(read_file(files.index(p)))
