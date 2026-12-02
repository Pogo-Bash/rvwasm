#!/usr/bin/env python3
# usage: cpio_append.py IMAGE.cpio.gz dst:src [dst:src ...]  - appends newc entries (the later entry wins), as patch-dist.sh does
import gzip, sys, os
img = sys.argv[1]
data = gzip.open(img, "rb").read()
# strip the trailer entry
pos = 0; last = None
while True:
    assert data[pos:pos+6] == b"070701", pos
    filesize = int(data[pos+54:pos+62], 16); namesize = int(data[pos+94:pos+102], 16)
    name = data[pos+110:pos+110+namesize-1].decode()
    hdr = 110 + namesize; hdr += (-hdr) % 4
    nxt = pos + hdr + filesize; nxt += (-nxt) % 4
    if name == "TRAILER!!!":
        data = data[:pos]; break
    pos = nxt
def entry(name, body, mode=0o100755):
    nm = name.encode() + b"\0"
    h = "070701" + "%08x" * 13
    h = h % (0, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(nm), 0)
    out = h.encode() + nm
    out += b"\0" * ((-len(out)) % 4)
    out += body
    out += b"\0" * ((-len(out)) % 4)
    return out
for e in sys.argv[2:]:
    dst, src = e.split(":", 1)
    data += entry(dst, open(src, "rb").read())
    print("appended", dst)
data += entry("TRAILER!!!", b"", 0)
gzip.open(img + ".tmp", "wb", 6).write(data)
os.replace(img + ".tmp", img)
