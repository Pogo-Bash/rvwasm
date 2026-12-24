#!/usr/bin/env python3
"""serve-local-site.py PORT DIST: a local dist as the live site serves it, for the browser gates (localhost only, nothing leaves the Mac
but the Debian disk's pieces, fetched once from the public bucket and kept).

  - DIST/www/* are the site's files, with the live headers (COOP/COEP, application/wasm, no-cache for the page and runtime, immutable for
    /dl/*.wasm and /disk/); /desktop is dev.html; /rv-site.json says disk=release.
  - /disk/NAME/manifest.json is DIST/disk/NAME/manifest.json with "base" pointed at /disk/ (so the page's fetcher pool runs, as it does
    against the bucket: the live manifests name the bucket, a local nqs disk has no bucket to name).
  - /disk/HASH.bin is a piece by content: from the dist's own pieces (DIST/disk/NAME/NNNNNN, indexed by the manifests' hashes) if it has
    it, else from the public bucket (https://disk.plasmaontheweb.com/disk/HASH.bin), kept in CACHE (default ~/dev/rvwasm-wt/site-cache).
    /disk/NAME/NNNNNN (a page that fetches by number) is the same piece looked up by its hash.
  - RATE (bytes per second, env): the pieces of the disks in PACE_DISKS (default "nqs": the native programs' libraries) and every
    /dl/ file share this much bandwidth, as one visitor connection would. Debian's boot pieces are not paced (the gates are about what
    the native programs add). Unset or 0: as fast as the loopback goes.
  - RELAY=HOST:PORT (env, e.g. localhost:8001 = the build VM's dev relay, tools/net-relay.py): /relay/... is passed to it (GET /relay/address and the
    WebSocket), with the Origin header it accepts (RELAY_ORIGIN, default http://localhost:8000 = the dev server's), so that the guest has a
    network (the dev relay is open: the real internet) and no dns= (the dev relay does not answer DNS). Without RELAY the page has none.
    While the file RELAY_DROP_FILE (default /tmp/rv-relay-drop) exists the relay is down for the page (open WebSockets closed, new ones refused).
  - /dl/libs.json: a live-equal dist's urls (https://disk.plasmaontheweb.com/dl/NAME.wasm) are made the site's own (/dl/NAME.wasm: the files are in DIST/www/dl).
  - SITE_HANG_FILE (env, default /tmp/rv-site-hang): while this file exists, a request for a piece by number (the site's own copy) is never
    answered (the connection is held for 10 minutes): the site that accepts and says nothing, which a synchronous request waits on for ever.
  - LATENCY_MS (env): every response to a GET of /disk/ or /dl/ waits this long first, a round trip's worth (a visitor is not on the loopback).
  - PIECE_DROP_FILE (env, default /tmp/rv-piece-drop): while this file exists, a request for a piece by content (/disk/HASH.bin: what the
    page sends to the object storage) is answered 502, and the pieces by number (/disk/NAME/NNNNNN, the site's own copy, which the
    disk workers fall back to) still are served: the storage down, the site up. PACE_DISKS=all paces every disk's pieces; pieces served
    by number are counted as class disk-NAME-site in SITE_LOG, the dropped ones as "dropped".
  - PACKED_DIR (env): tools/pack-pieces.js's output (HASH.br.bin + packed.json). The manifests then say `enc: "br"` and `packed` (the pieces
    that have a packed file here), and /disk/HASH.br.bin is that file with "Content-Encoding: br", as the bucket serves it
    once tools/r2-publish.py --pack has put it there; pacing and SITE_LOG count the bytes on the wire (the packed ones). Unset: whole pieces only.
  - ENCODE=zstd (env): the site's text and wasm files (DIST/www/*, /dl/*.wasm, the manifests) are sent zstd-encoded when the browser accepts it, level ZSTD_LEVEL
    (default 3: what the live Caddy / object storage send, checked 2026-11-10: a 285118-byte library 67776 live, 68684 at level 3; the kernel's wasm 2492830 / 2426435),
    kept in ENCODE_CACHE; already-compressed files (.gz, .png, ...) and the disk pieces go as they are, as live. The pacing and the byte counts are of the encoded size.
  - PACE_STATIC=1 (env): the site's own files (www, manifests: class "static") share the RATE too, not only the pieces and /dl/. (The yardstick's modest profile.)
  - SITE_LOG=FILE: one line per paced or fetched response: epoch seconds, class (disk-nqs, disk-release, dl, other), name, bytes.
    /__stats answers the cumulative bytes per class as JSON."""
import functools
import hashlib
import http.server
import json
import os
import select
import socket
import socketserver
import sys
import threading
import time
import urllib.request

port, dist = int(sys.argv[1]), os.path.abspath(sys.argv[2])
www = os.path.join(dist, "www")
RATE = float(os.environ.get("RATE", "0"))
PACE = set((os.environ.get("PACE_DISKS", "nqs")).split(","))
CACHE = os.environ.get("SITE_CACHE", os.path.expanduser("~/dev/rvwasm-wt/site-cache"))
RELAY = os.environ.get("RELAY")
RELAY_ORIGIN = os.environ.get("RELAY_ORIGIN", "http://localhost:8000")
# While this file exists the relay is "down" for the page: open WebSockets are closed, new ones refused (a gate that needs to lose and get back the relay: touch/rm it).
RELAY_DROP_FILE = os.environ.get("RELAY_DROP_FILE", "/tmp/rv-relay-drop")
LATENCY = float(os.environ.get("LATENCY_MS", "0")) / 1000
SITE_DIR = os.environ.get("SITE_DIR", "")   # the tree's site/: then / is the landing page (else the machine, as before)
SITE_HANG_FILE = os.environ.get("SITE_HANG_FILE", "/tmp/rv-site-hang")
PIECE_DROP_FILE = os.environ.get("PIECE_DROP_FILE", "/tmp/rv-piece-drop")
PACKED_DIR = os.environ.get("PACKED_DIR", "")
ENCODE = os.environ.get("ENCODE", "")
ZSTD_LEVEL = int(os.environ.get("ZSTD_LEVEL", "3"))
ENCODE_CACHE = os.environ.get("ENCODE_CACHE", os.path.expanduser("~/dev/rvwasm-wt/site-cache-zst"))
PACE_STATIC = os.environ.get("PACE_STATIC", "") not in ("", "0")
LOG = open(os.environ["SITE_LOG"], "a", buffering=1) if os.environ.get("SITE_LOG") else None
# REQ_LOG=FILE: one line per request answered (any kind): epoch seconds, status, bytes of the body on the wire (Content-Length), encoding, the request's
# path with its query, and "cond" when the request was conditional (If-None-Match / If-Modified-Since): the evidence of what a visit really asked the
# server for (a file the browser kept and did not ask about has no line at all).
REQ_LOG = open(os.environ["REQ_LOG"], "a", buffering=1) if os.environ.get("REQ_LOG") else None
os.makedirs(CACHE, exist_ok=True)
if ENCODE:
    import hashlib
    import zstandard
    os.makedirs(ENCODE_CACHE, exist_ok=True)
ENCODABLE = (".js", ".wasm", ".html", ".css", ".json", ".txt", ".map")


def zstd_of(data):
    """The zstd form of `data`, from the cache when it was made before (keyed by content and level)."""
    f = os.path.join(ENCODE_CACHE, "%s-%d.zst" % (hashlib.sha256(data).hexdigest(), ZSTD_LEVEL))
    if os.path.exists(f):
        return open(f, "rb").read()
    z = zstandard.ZstdCompressor(level=ZSTD_LEVEL).compress(data)
    open(f + ".tmp", "wb").write(z)
    os.replace(f + ".tmp", f)
    return z

_lock = threading.Lock()
_next = [0.0]
_stats = {}


def pace(n):
    if RATE <= 0:
        return
    with _lock:
        t = max(time.time(), _next[0])
        _next[0] = t + n / RATE
    time.sleep(max(0.0, t - time.time()))


def count(kind, name, n):
    with _lock:
        _stats[kind] = _stats.get(kind, 0) + n
    if LOG:
        LOG.write("%.3f %s %s %d\n" % (time.time(), kind, name, n))


manifests = {}   # disk name -> manifest
by_hash = {}     # hash -> (disk name, local path or None)
for name in sorted(os.listdir(os.path.join(dist, "disk"))):
    m = json.load(open(os.path.join(dist, "disk", name, "manifest.json")))
    manifests[name] = m
    for i, h in enumerate(m.get("hashes", [])):
        if not h:
            continue
        local = os.path.join(dist, "disk", name, "%06d" % i)
        by_hash.setdefault(h, (name, local if os.path.exists(local) else None))
        if os.path.exists(local):
            by_hash[h] = (name, local)


# The pieces in a manifest's `warm` list (what the native programs' first starts read, besides the disks in PACE_DISKS) are paced too
warm_hashes = set()
for _name, _m in manifests.items():
    for _i in _m.get("warm", []):
        if _i < len(_m.get("hashes", [])) and _m["hashes"][_i]:
            warm_hashes.add(_m["hashes"][_i])


def packed_manifest(m):
    """The manifest with `enc` and `packed` for the pieces PACKED_DIR has (see the top)."""
    if not PACKED_DIR or not m.get("hashes"):
        return m
    has = [bool(h) and os.path.exists(os.path.join(PACKED_DIR, h + ".br.bin")) for h in m["hashes"]]
    bits = "".join("%x" % sum((1 << (3 - j)) if (i + j < len(has) and has[i + j]) else 0 for j in range(4)) for i in range(0, len(has), 4))
    return dict(m, enc="br", packed=bits)


class H(http.server.SimpleHTTPRequestHandler):
    # HTTP/1.1: Chrome sends If-None-Match (revalidates by ETag) only to a server that answers HTTP/1.1 or later: an HTTP/1.0 answer's validators are
    # "weak" to it and it sends only If-Modified-Since (found 2026-11-11 with tests/wasmdyn/cache-probe.js). Live is HTTP/2. Every answer here
    # has a Content-Length (or closes the connection: the relay, the hung request), so keep-alive is safe.
    protocol_version = "HTTP/1.1"
    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map,
                          **{".wasm": "application/wasm", ".js": "text/javascript", ".json": "application/json"})

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        p = self.path.split("?")[0]
        if (p.startswith("/dl/") and p.endswith(".wasm")) or (p.startswith("/disk/") and not p.endswith("manifest.json")):
            # PIECE_CC (env): what the pieces' Cache-Control says instead (the experiment of keeping pieces out of the browser's HTTP cache: "no-store")
            self.send_header("Cache-Control", os.environ.get("PIECE_CC", "") if (p.startswith("/disk/") and os.environ.get("PIECE_CC")) else "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args):
        pass

    def send_response(self, code, message=None):
        self._rl = {"code": code, "len": 0, "enc": "-"}
        super().send_response(code, message)

    def send_header(self, keyword, value):
        if REQ_LOG and hasattr(self, "_rl"):
            if keyword.lower() == "content-length":
                self._rl["len"] = value
            elif keyword.lower() == "content-encoding":
                self._rl["enc"] = value
        super().send_header(keyword, value)

    def parse_request(self):
        self._t0 = time.time()   # (REQ_LOG's time is when the request arrived, not when its answer was done)
        return super().parse_request()

    def handle_one_request(self):
        self._rl = None
        super().handle_one_request()
        if REQ_LOG and self._rl:
            cond = "cond" if (self.headers.get("If-None-Match") or self.headers.get("If-Modified-Since")) else "-"
            if os.environ.get("REQ_LOG_HEADERS") and cond == "cond":
                cond = "cond[INM=%s|IMS=%s]" % (self.headers.get("If-None-Match"), self.headers.get("If-Modified-Since"))
            REQ_LOG.write("%.3f %s %s %s %s %s\n" % (getattr(self, "_t0", time.time()), self._rl["code"], self._rl["len"], self._rl["enc"], cond, self.path))

    def translate_path(self, path):
        p = path.split("?")[0].split("#")[0]
        if SITE_DIR and not p.startswith(("/dl/", "/disk/")):   # (the landing page and its files first, as Caddy's @site matcher)
            f = os.path.join(SITE_DIR, os.path.normpath(p).lstrip("/"))
            f = os.path.join(f, "index.html") if os.path.isdir(f) else f
            if os.path.isfile(f):
                return f
        if p in ("/", "/desktop", "/desktop/"):
            p = "/dev.html"
        return os.path.join(www, os.path.normpath(p).lstrip("/"))

    def not_modified(self, tag, mtime):
        """304 (and True) when the request's If-None-Match names `tag`: what Caddy's file server answers for a revalidation (no body)."""
        if tag and self.headers.get("If-None-Match") and tag in [t.strip().replace("W/", "") for t in self.headers.get("If-None-Match").split(",")]:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", "0")
            self.end_headers()
            count("revalidated", self.path.split("?")[0].lstrip("/")[:60], 0)
            return True
        return False

    def body(self, data, ctype="application/octet-stream", kind=None, name="", paced=False, encodable=False, encoding=None, validators=None):
        # validators = (etag, last-modified) of the file: sent as Caddy sends them (ETag with a -zstd suffix when the body is zstd-encoded),
        # and a matching If-None-Match gets a 304 with no body (the live site's pages are no-cache + ETag: a return visit revalidates)
        zst = not encoding and encodable and ENCODE == "zstd" and "zstd" in self.headers.get("Accept-Encoding", "")
        if validators:
            tag = validators[0][:-1] + '-zstd"' if zst else validators[0]
            if self.not_modified(tag, validators[1]):
                return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if validators:
            self.send_header("ETag", tag)
            self.send_header("Last-Modified", validators[1])
        if encoding:
            self.send_header("Content-Encoding", encoding)
        elif zst:
            data = zstd_of(data)
            self.send_header("Content-Encoding", "zstd")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            for i in range(0, len(data), 65536):
                chunk = data[i:i + 65536]
                if paced or kind == "dl":
                    pace(len(chunk))
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return
        if kind:
            count(kind, name, len(data))

    def piece(self, h):
        name, local = by_hash.get(h, (None, None))
        if local:
            return open(local, "rb").read(), name, "all" in PACE or name in PACE or h in warm_hashes
        c = os.path.join(CACHE, h + ".bin")
        if not os.path.exists(c):
            req = urllib.request.Request("https://disk.plasmaontheweb.com/disk/" + h + ".bin", headers={"User-Agent": "curl/8.4"})
            with urllib.request.urlopen(req, timeout=120) as r, open(c + ".tmp", "wb") as f:
                f.write(r.read())
            os.replace(c + ".tmp", c)
        return open(c, "rb").read(), name or "bucket", "all" in PACE or name in PACE or h in warm_hashes

    def relay(self):
        """/relay/PATH -> the dev relay's /PATH (a plain GET or the WebSocket upgrade), the bytes passed both ways until either side closes."""
        host, rport = RELAY.rsplit(":", 1)
        if os.path.exists(RELAY_DROP_FILE):
            self.send_error(503, "relay: dropped by %s" % RELAY_DROP_FILE)
            return
        try:
            up = socket.create_connection((host, int(rport)), timeout=10)
        except OSError as error:
            self.send_error(502, "relay: %s" % error)
            return
        path = self.path[len("/relay"):]
        if not path.startswith("/"):
            path = "/" + path
        lines = ["GET %s HTTP/1.1" % path]
        for k, v in self.headers.items():
            if k.lower() == "origin":
                v = RELAY_ORIGIN
            elif k.lower() == "host":
                v = "%s:%s" % (host, rport)
            lines.append("%s: %s" % (k, v))
        if not any(l.lower().startswith("origin:") for l in lines):
            lines.append("Origin: " + RELAY_ORIGIN)   # (a plain GET of the page's own address carries none; the dev relay wants one)
        up.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        up.settimeout(None)
        self.close_connection = True
        a = self.connection
        try:
            while True:
                r, _, _ = select.select([a, up], [], [], 1)
                if os.path.exists(RELAY_DROP_FILE):
                    return
                if not r:
                    continue
                for src, dst in ((a, up), (up, a)):
                    if src in r:
                        data = src.recv(65536)
                        if not data:
                            return
                        dst.sendall(data)
        except OSError:
            pass
        finally:
            up.close()

    def do_GET(self):
        p = self.path.split("?")[0]
        if LATENCY and (p.startswith("/disk/") or p.startswith("/dl/") or (PACE_STATIC and not p.startswith("/relay") and p != "/__stats")):
            time.sleep(LATENCY)
        if RELAY and (p == "/relay" or p.startswith("/relay/")):
            return self.relay()
        if p == "/__stats":
            with _lock:
                return self.body(json.dumps(_stats).encode(), "application/json")
        if p == "/rv-site.json":
            site = {"net_path": "/relay", "dns": "10.0.5.1", "disk": "release"}
            if RELAY:
                del site["dns"]   # (the dev relay is no resolver: the machine keeps the one /etc/resolv.conf was made with)
            return self.body(json.dumps(site).encode(), "application/json")
        parts = p.strip("/").split("/")
        numbered = False
        if parts[0] == "disk" and len(parts) == 2 and parts[1].endswith(".bin") and os.path.exists(PIECE_DROP_FILE):
            self.send_error(502, "storage: dropped by %s" % PIECE_DROP_FILE)
            count("dropped", parts[1][:8], 0)
            return
        if parts[0] == "disk" and len(parts) == 3 and parts[2].isdigit() and os.path.exists(SITE_HANG_FILE):
            count("hung", p, 0)
            time.sleep(600)
            self.close_connection = True
            return
        if parts[0] == "disk" and len(parts) == 3 and parts[1] in manifests:
            if parts[2] == "manifest.json":
                m = packed_manifest(dict(manifests[parts[1]]))
                if m.get("hashes"):
                    m["base"] = "/disk/"
                data = json.dumps(m).encode()
                return self.body(data, "application/json", kind="static" if PACE_STATIC else None, name="manifest-" + parts[1], paced=PACE_STATIC, encodable=True,
                                 validators=('"%s"' % hashlib.sha256(data).hexdigest()[:16], self.date_time_string(0)))
            if parts[2].isdigit():
                hashes = manifests[parts[1]].get("hashes", [])
                i = int(parts[2])
                if i < len(hashes) and hashes[i]:
                    p = "/disk/" + hashes[i] + ".bin"
                    parts = p.strip("/").split("/")
                    numbered = True
        if PACKED_DIR and parts[0] == "disk" and len(parts) == 2 and parts[1].endswith(".br.bin"):
            h = parts[1][:-7]
            f = os.path.join(PACKED_DIR, h + ".br.bin")
            if not os.path.exists(f) or not all(c in "0123456789abcdef" for c in h):
                self.send_error(404, "no packed file")
                return
            name, _ = by_hash.get(h, (None, None))
            return self.body(open(f, "rb").read(), kind="disk-" + str(name or "bucket"), name=h[:8],
                             paced="all" in PACE or name in PACE or h in warm_hashes, encoding="br")
        if parts[0] == "disk" and len(parts) == 2 and parts[1].endswith(".bin"):
            try:
                data, name, paced = self.piece(parts[1][:-4])
            except Exception as error:
                self.send_error(502, str(error))
                return
            return self.body(data, kind="disk-" + str(name) + ("-site" if numbered else ""), name=parts[1][:8], paced=paced)
        if p == "/dl/libs.json" and os.path.exists(self.translate_path(p)):
            # (a live-equal dist's list names the object storage's copy of every library, cross-origin: here they are the site's own, in dist/www/dl)
            text = open(self.translate_path(p)).read().replace("https://disk.plasmaontheweb.com/dl/", "/dl/")
            return self.body(text.encode(), "application/json", encodable=True)
        if parts[0] == "dl" and p.endswith(".wasm") and os.path.exists(self.translate_path(p)):
            return self.body(open(self.translate_path(p), "rb").read(), "application/wasm", kind="dl", name=os.path.basename(p), encodable=True)
        fp = self.translate_path(p)
        if (PACE_STATIC or ENCODE) and os.path.isfile(fp) and "Range" not in self.headers:
            ctype = self.guess_type(fp)
            st = os.stat(fp)
            v = ('"%x-%x"' % (st.st_mtime_ns, st.st_size), self.date_time_string(st.st_mtime))
            return self.body(open(fp, "rb").read(), ctype, kind="static" if PACE_STATIC else None, name=p.lstrip("/"), paced=PACE_STATIC,
                             encodable=fp.endswith(ENCODABLE), validators=v)
        super().do_GET()


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 128


print("serving %s on 127.0.0.1:%d (rate %s)" % (dist, port, RATE or "unlimited"), flush=True)
S(("127.0.0.1", port), H).serve_forever()
