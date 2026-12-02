#!/usr/bin/env python3
# cpio-devnodes.py IMAGE.cpio.gz: appends to the boot image the device nodes, directories and symlinks of /dev that /init and
# `debian` (tools/debian-enter) used to make at every boot with one process each (mknod, mkdir, ln: a process is a Worker
# birth, 40-50 ms apiece on this machine, 0.6 s in /init and about as much again in the chroot's /dev, measured 2026-11-05
# with tests/wasmdyn/boot-waits.js). The kernel's unpacker makes them from the archive. Run again it changes nothing
# (docker/patch-dist.sh and tools/mk-initramfs.sh run it on every image).
import gzip, sys, os
img = sys.argv[1]
data = gzip.open(img, "rb").read()
# (The image can be several archives one after another, each with its own trailer: the live one is four. Walk them all: the check for
# an image that has its /dev already must see every archive, and the entries are appended after the last one, never over a later archive.)
pos = 0
while pos + 110 <= len(data):
    if data[pos:pos+6] != b"070701":
        assert data[pos] == 0, pos      # (zero padding between archives)
        pos += 1
        continue
    filesize = int(data[pos+54:pos+62], 16); namesize = int(data[pos+94:pos+102], 16)
    name = data[pos+110:pos+110+namesize-1].decode()
    hdr = 110 + namesize; hdr += (-hdr) % 4
    nxt = pos + hdr + filesize; nxt += (-nxt) % 4
    if name == "dev/null" and (int(data[pos+14:pos+22], 16) & 0o170000) == 0o020000:
        print("cpio-devnodes: the image has its /dev already"); sys.exit(0)
    pos = nxt
data += b"\0" * ((-len(data)) % 4)
ino = [900000]
def entry(name, body=b"", mode=0o100644, rmaj=0, rmin=0):
    ino[0] += 1
    nm = name.encode() + b"\0"
    h = "070701" + "%08x" * 13
    h = h % (ino[0], mode, 0, 0, 1, 0, len(body), 0, 0, rmaj, rmin, len(nm), 0)
    out = h.encode() + nm
    out += b"\0" * ((-len(out)) % 4)
    out += body
    out += b"\0" * ((-len(out)) % 4)
    return out
S_IFCHR, S_IFDIR, S_IFLNK = 0o020000, 0o040000, 0o120000
nodes = [("dev/null", 1, 3, 0o666), ("dev/zero", 1, 5, 0o666), ("dev/full", 1, 7, 0o666), ("dev/random", 1, 8, 0o666), ("dev/urandom", 1, 9, 0o666),
         ("dev/tty", 5, 0, 0o666), ("dev/fb0", 29, 0, 0o666), ("dev/ptmx", 5, 2, 0o666)]
nodes += [("dev/tty%d" % n, 4, n, 0o620) for n in range(9)]
nodes += [("dev/input/event%d" % n, 13, 64 + n, 0o660) for n in range(3)]
out = b""
for d, mode in (("dev/input", 0o755), ("dev/pts", 0o755), ("dev/shm", 0o1777)):
    out += entry(d, b"", S_IFDIR | mode)
for name, maj, mn, mode in nodes:
    out += entry(name, b"", S_IFCHR | mode, maj, mn)
for name, target in (("dev/fd", "/proc/self/fd"), ("dev/stdin", "/proc/self/fd/0"), ("dev/stdout", "/proc/self/fd/1"), ("dev/stderr", "/proc/self/fd/2")):
    out += entry(name, target.encode(), S_IFLNK | 0o777)
data += out + entry("TRAILER!!!", b"", 0)
data += b"\0" * ((-len(data)) % 512)
gzip.open(img + ".tmp", "wb", 6).write(data)
os.replace(img + ".tmp", img)
print("cpio-devnodes: %d /dev entries appended to %s" % (len(nodes) + 7, os.path.basename(img)))
