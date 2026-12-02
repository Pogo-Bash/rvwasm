#!/usr/bin/env python3
"""mk-image-dist.py DIST OUT [--extract PATH FILE] [--put PATH=FILE ...]: a copy of a dist (symlinks, except the boot image) whose boot image has files replaced, for trying a
change to the image's scripts without building one. The live boot image is several cpio archives one after another (4) and several of the files are in it more than once
(tools/x/desktop 7 times: the LAST one is the one the kernel leaves), so
  --extract usr/lib/wlserver/desktop FILE   writes the last copy of that path to FILE (edit it, then --put it back);
  --put usr/lib/wlserver/desktop=FILE       adds one more archive after all the others with the file (nothing in the image is dropped).
Serve OUT with serve-local-site.py as any dist. (tests/wasmdyn/cpio-append.py stops at the first trailer and drops the later archives: do not use it on the live image.) S6."""
import gzip, os, sys
args = sys.argv[1:]
src, out = os.path.abspath(args[0]), os.path.abspath(args[1])
extract, puts = [], []
i = 2
while i < len(args):
    if args[i] == "--extract": extract.append((args[i + 1], args[i + 2])); i += 3
    elif args[i] == "--put": puts.append(args[i + 1].split("=", 1)); i += 2
    else: raise SystemExit("bad option " + args[i])
name = "initramfs-wasm64_nommu.cpio.gz"
data = gzip.open(src + "/www/" + name, "rb").read()
def entries(d):
    pos = 0
    while pos + 110 <= len(d):
        if d[pos:pos + 6] != b"070701":
            pos += 1
            continue
        fs = int(d[pos + 54:pos + 62], 16); ns = int(d[pos + 94:pos + 102], 16)
        nm = d[pos + 110:pos + 110 + ns - 1].decode()
        hdr = 110 + ns; hdr += (-hdr) % 4
        yield nm, d[pos + hdr:pos + hdr + fs]
        pos += hdr + fs; pos += (-pos) % 4
for path, f in extract:
    last = None
    for nm, body in entries(data):
        if nm == path: last = body
    if last is None: raise SystemExit(path + ": not in the image")
    open(f, "wb").write(last); print("extracted", path, len(last), "->", f)
if puts:
    def entry(nm, body, mode=0o100755):
        n = nm.encode() + b"\0"
        e = (("070701" + "%08x" * 13) % (0, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(n), 0)).encode() + n
        e += b"\0" * ((-len(e)) % 4); e += body; e += b"\0" * ((-len(e)) % 4)
        return e
    data += b"\0" * ((-len(data)) % 4)
    for p, f in puts: data += entry(p, open(f, "rb").read())
    data += entry("TRAILER!!!", b"", 0)
    data += b"\0" * ((-len(data)) % 512)
    os.makedirs(out + "/www", exist_ok=True)
    for n in os.listdir(src):
        if n != "www" and not os.path.lexists(out + "/" + n): os.symlink(src + "/" + n, out + "/" + n)
    for n in os.listdir(src + "/www"):
        if n != name and not os.path.lexists(out + "/www/" + n): os.symlink(src + "/www/" + n, out + "/www/" + n)
    if os.path.lexists(out + "/www/" + name): os.remove(out + "/www/" + name)
    gzip.open(out + "/www/" + name, "wb", 6).write(data)
    print("wrote", out + "/www/" + name)
