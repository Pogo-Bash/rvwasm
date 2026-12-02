#!/usr/bin/env python3
"""mkmod.py OUT [N]: a wasm module of N small functions (default 24000, ~3 MB) and one exported hot loop `hot(n)` (an i64 xorshift loop) plus `cold`
callers, with no imports: the smallest module the code cache test (cache-probe2.js) needs. Hand-encoded, no toolchain."""
import sys


def leb(n):
    out = bytearray()
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def sleb(n):
    out = bytearray()
    while True:
        b = n & 0x7f
        n >>= 7
        if (n == 0 and not b & 0x40) or (n == -1 and b & 0x40):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def sec(i, body):
    return bytes([i]) + leb(len(body)) + body


N = int(sys.argv[2]) if len(sys.argv) > 2 else 24000
types = sec(1, leb(2) + bytes([0x60, 1, 0x7f, 1, 0x7f]) + bytes([0x60, 1, 0x7e, 1, 0x7e]))   # type0 i32->i32, type1 i64->i64
nfun = N + 1
funcs = sec(3, leb(nfun) + bytes([0] * N) + bytes([1]))
exports = sec(7, leb(2) + bytes([3]) + b"hot" + bytes([0]) + leb(N) + bytes([4]) + b"cold" + bytes([0, 0]))
bodies = []
for i in range(N):
    # f_i(x) = ((x * (i|1)) ^ (x >> 3)) + i, a straight line of a few operations; every 50th calls the next one
    code = bytearray([0x20, 0, 0x41]) + sleb((i | 1) & 0x3fff) + bytearray([0x6c, 0x20, 0, 0x41, 3, 0x75, 0x73, 0x41]) + sleb(i & 0x3fff) + bytearray([0x6a])
    for k in range(6):
        code += bytearray([0x41]) + sleb((i * 7 + k) & 0x3fff) + bytearray([0x73, 0x41, (k % 5) + 1, 0x74])
    if i % 50 == 0 and i + 1 < N:
        code += bytearray([0x10]) + leb(i + 1)
    code.append(0x0b)
    bodies.append(leb(len(code) + 1) + b"\x00" + bytes(code))
# hot(n: i64) -> i64: loop n times: x = x*6364136223846793005 + 1442695040888963407 ; x ^= x >> 29
hot = bytearray()
hot += bytes([1, 1, 0x7e])   # one local (i64 x) after the param n
hot += bytes([0x03, 0x40])   # loop
for fi in range(96):   # call 96 small functions per iteration so that they get hot and tier up: enough top-tier code (the caching threshold is 1000 bytes of it)
    hot += bytes([0x20, 0, 0xa7, 0x10]) + leb(fi) + bytes([0x1a])
hot += bytes([0x20, 1, 0x42]) + sleb(6364136223846793005) + bytes([0x7e, 0x42]) + sleb(1442695040888963407) + bytes([0x7c, 0x21, 1])
hot += bytes([0x20, 1, 0x20, 1, 0x42, 29, 0x88, 0x85, 0x21, 1])
hot += bytes([0x20, 0, 0x42, 1, 0x7d, 0x22, 0, 0x42, 0, 0x52, 0x0d, 0])   # n -= 1; br_if n != 0
hot += bytes([0x0b, 0x20, 1, 0x0b])
bodies.append(leb(len(hot)) + bytes(hot))
memsec = sec(5, leb(1) + bytes([0x07]) + leb(1) + leb(16)) if len(sys.argv) > 3 and sys.argv[3] == "mem64" else b""   # (a shared 64-bit memory declared by the module, as the kernel's: flags max|shared|memory64)
code_sec = sec(10, leb(nfun) + b"".join(bodies))
open(sys.argv[1], "wb").write(b"\0asm\1\0\0\0" + types + funcs + memsec + exports + code_sec)
print("wrote", sys.argv[1], len(b"".join(bodies)), "bytes of code,", nfun, "functions")
