#!/usr/bin/env python3
"""ext4map.py DISTDIR NAME OUT.pkl: which file owns each 4 KiB block of a disk (NAME: release, nqs, home), read from the manifest's pieces (the content-addressed
pieces in PIECES, default ~/dev/rvwasm-wt/site-cache) without mounting anything: the ext4 superblock, group descriptors, inodes (extents, depth 0..n) and
directories are parsed here. Absent / missing pieces read as zeros. Writes a pickle {"files": [path...], "owner": array('i') per 4 KiB block: index into files,
-1 free or unknown, -2 file-system metadata (superblock, group descriptors, bitmaps, inode tables, directory and extent blocks, journal), "size": {path: bytes}, "extents": {file index: [(file block, start block, length)]}}."""
import array
import json
import os
import pickle
import struct
import sys

dist, name, out = sys.argv[1], sys.argv[2], sys.argv[3]
PIECES = os.environ.get("PIECES", os.path.expanduser("~/dev/rvwasm-wt/site-cache"))
man = json.load(open(os.path.join(dist, "disk", name, "manifest.json")))
hashes, PS = man["hashes"], man["piece"]
cache = {}


def piece(i):
    if i in cache:
        return cache[i]
    h = hashes[i] if i < len(hashes) else ""
    f = os.path.join(PIECES, h + ".bin")
    d = open(f, "rb").read() if h and os.path.exists(f) else bytes(PS)
    if len(cache) > 64:
        cache.clear()
    cache[i] = d
    return d


def block(b, n=1):
    off = b * 4096
    out = b""
    while n > 0:
        i, w = divmod(off, PS)
        take = min(PS - w, n * 4096)
        out += piece(i)[w:w + take]
        off += take
        n -= take // 4096
    return out


sb = block(0)[1024:2048]
icount, bcount = struct.unpack_from("<II", sb, 0)
bpg, ipg = struct.unpack_from("<II", sb, 32)[0], struct.unpack_from("<II", sb, 40)[0]
isize = struct.unpack_from("<H", sb, 88)[0]
dsize = struct.unpack_from("<H", sb, 254)[0] or 32
groups = (bcount + bpg - 1) // bpg
gdt = block(1, (groups * dsize + 4095) // 4096)
owner = array.array("i", [-1]) * bcount
meta = lambda a, n: [owner.__setitem__(slice(a, a + n), array.array("i", [-2]) * n)] if a + n <= bcount else None
meta(0, 1)
meta(1, (groups * dsize + 4095) // 4096)
itable = []
for g in range(groups):
    d = gdt[g * dsize:(g + 1) * dsize]
    bb, ib, it = struct.unpack_from("<III", d, 0)
    if dsize >= 64:
        bb |= struct.unpack_from("<I", d, 0x20)[0] << 32
        ib |= struct.unpack_from("<I", d, 0x24)[0] << 32
        it |= struct.unpack_from("<I", d, 0x28)[0] << 32
    itable.append(it)
    meta(bb, 1)
    meta(ib, 1)
    meta(it, (ipg * isize + 4095) // 4096)
files, sizes, extmap = [], {}, {}


def inode(n):
    g, i = divmod(n - 1, ipg)
    off = itable[g] * 4096 + i * isize
    return piece(off // PS)[off % PS: off % PS + isize] if (off % PS) + isize <= PS else block(off // 4096, 2)[off % 4096: off % 4096 + isize]


def extents(raw, flags):
    """[(file block, start, length)] and the blocks of the extent tree itself."""
    if not (flags & 0x80000):
        return [], []
    tree = []
    res = []

    def node(data):
        magic, n, mx, depth = struct.unpack_from("<HHHH", data, 0)
        if magic != 0xF30A:
            return
        for k in range(n):
            e = data[12 + 12 * k: 24 + 12 * k]
            if depth == 0:
                lb, ln, hi, lo = struct.unpack("<IHHI", e)
                ln = ln - 32768 if ln > 32768 else ln
                res.append((lb, (hi << 32) | lo, ln))
            else:
                lb, lo, hi = struct.unpack_from("<IIH", e, 0)
                leaf = (hi << 32) | lo
                tree.append(leaf)
                node(block(leaf))

    node(raw)
    return res, tree


def walk(ino, path, depth=0):
    raw = inode(ino)
    mode = struct.unpack_from("<H", raw, 0)[0]
    size_lo = struct.unpack_from("<I", raw, 4)[0]
    flags = struct.unpack_from("<I", raw, 0x20)[0]
    size = size_lo | (struct.unpack_from("<I", raw, 0x6C)[0] << 32)
    ext, tree = extents(raw[0x28:0x28 + 60], flags)
    typ = mode & 0xF000
    if typ not in (0x8000, 0x4000):
        return
    idx = len(files)
    files.append(path if typ == 0x8000 else path + "/")
    if typ == 0x8000:
        sizes[path] = size
    if typ == 0x8000 and ext:
        extmap[idx] = ext
    for t in tree:
        meta(t, 1) if owner[t] == -1 else None
    for lb, st, ln in ext:
        if 0 < ln and st + ln <= bcount:
            owner[st:st + ln] = array.array("i", [idx if typ == 0x8000 else -2]) * ln
    if typ == 0x4000:
        for lb, st, ln in ext:
            data = block(st, ln)
            p = 0
            while p + 8 <= len(data):
                child, rec, nl = struct.unpack_from("<IHB", data, p)
                if rec < 8:
                    p = (p // 4096 + 1) * 4096
                    continue
                nm = data[p + 8:p + 8 + nl].decode("utf8", "replace")
                if child and nm not in (".", "..") and depth < 40 and child != ino:
                    if child not in seen:
                        seen.add(child)
                        walk(child, path.rstrip("/") + "/" + nm, depth + 1)
                p += rec


seen = {2}
walk(2, "")
for j in (8,):   # the journal
    raw = inode(j)
    ext, tree = extents(raw[0x28:0x28 + 60], struct.unpack_from("<I", raw, 0x20)[0])
    for lb, st, ln in ext:
        if 0 < ln and st + ln <= bcount:
            owner[st:st + ln] = array.array("i", [-2]) * ln
pickle.dump({"files": files, "owner": owner, "size": sizes, "disk": name, "extents": extmap}, open(out, "wb"))
used = sum(1 for x in owner if x >= 0)
print("%s: %d groups, %d files+dirs, %d blocks owned by files (%.0f MiB), %d metadata" % (name, groups, len(files), used, used * 4 / 1024, sum(1 for x in owner if x == -2)))
