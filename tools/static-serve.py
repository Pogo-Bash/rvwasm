#!/usr/bin/env python3
"""A generic static file server, for testing what a static host would do with a tree made by tools/static-site.sh:
it serves files from ROOT and nothing else (no rv-site.json of its own, no /desktop, no relay), and adds the headers
that ROOT/_headers asks for (Netlify and Cloudflare Pages format: a path pattern, then indented `Name: value` lines;
`*` matches anything). _headers itself is not served, as on those hosts.

  static-serve.py ROOT [PORT] [--cors ORIGIN]    (127.0.0.1 only; PORT default 8000)

--cors ORIGIN: also send Access-Control-Allow-Origin: ORIGIN for /disk/ (a second server playing the object storage).
Requests are counted: GET /__count?prefix=/disk/ answers how many were made (and /__count answers all of them)."""
import http.server
import json
import os
import re
import sys
import threading
import urllib.parse

args = sys.argv[1:]
cors = None
if "--cors" in args:
    i = args.index("--cors")
    cors = args[i + 1]
    del args[i:i + 2]
root = os.path.abspath(args[0])
port = int(args[1]) if len(args) > 1 else 8000
rules = []
try:
    with open(os.path.join(root, "_headers")) as f:
        pattern = None
        for line in f:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line[0].isspace():
                pattern = re.compile("^" + ".*".join(re.escape(x) for x in line.strip().split("*")) + "$")
                rules.append((pattern, []))
            else:
                name, value = line.strip().split(":", 1)
                rules[-1][1].append((name.strip(), value.strip()))
except FileNotFoundError:
    pass
paths = []
lock = threading.Lock()


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *a, **k):
        super().__init__(*a, directory=root, **k)

    def end_headers(self):
        path = urllib.parse.urlsplit(self.path).path
        for pattern, headers in rules:
            if pattern.match(path):
                for name, value in headers:
                    self.send_header(name, value)
        if cors and path.startswith("/disk/"):
            self.send_header("Access-Control-Allow-Origin", cors)
        super().end_headers()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/__count":
            prefix = urllib.parse.parse_qs(url.query).get("prefix", [""])[0]
            with lock:
                n = sum(1 for p in paths if p.startswith(prefix))
            body = json.dumps({"count": n}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        with lock:
            paths.append(url.path)
        if url.path.rstrip("/").endswith("/_headers") or url.path == "/_headers":
            self.send_error(404)
            return
        super().do_GET()

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
server.daemon_threads = True
print(f"static-serve.py: {root} on 127.0.0.1:{port}", flush=True)
server.serve_forever()
