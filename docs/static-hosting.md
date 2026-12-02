# Hosting it without Docker

rvwasm runs in the visitor's browser. What a server does is hand out files: the page, the kernel, the boot image, the
disks. The only part that is more than files is rvRelay, the machine's network. This page is for people who want to
host the files themselves without Docker: on their own computer with one Python command, or on any static web host.

Both ways start from a **dist**: a folder with `www/` (the page, the kernel, the GPU programs, `dl/`) and `disk/NAME/`
(each disk's `manifest.json` and its pieces `000000`, `000001`, ...). `docker/release.sh` or `tools/pack-www.sh`
make one (docs/docker.md). Nothing here builds it.

## Where to get a dist

- **Build it.** `docker/release.sh` in the build VM (docs/docker.md). That is the only way today.
- **A release archive: there is none.** `docker/release.sh tarball` makes `rvwasm-release.tar.gz` of a dist, and the
  Docker setup downloads one when `RV_RELEASE_URL` is set (docker/fetch.sh), but no archive is published anywhere
  (checked 2026-12-02: the repository has no releases, and `plasmaontheweb.com` and its disk host have no such
  file). Someone who publishes one can be used with `RV_RELEASE_URL` and by unpacking it into a dist folder.
- **The project's own site is not a source.** Its disk pieces sit in a bucket whose cross-origin policy lets only
  `https://plasmaontheweb.com` use them (below).

A dist made by `docker/release.sh publish` names the maker's object storage in its manifests (`base`). Use such a
dist only with the static tool below, which takes that out. A dist you built yourself without a bucket has no `base`.

## Way 1: one command with Python

Needs Python 3 and nothing else (the standard library). Works on macOS and Linux.

    python3 docker/serve.py --dist DIST --site site --bind 127.0.0.1 --port 8080

`docker/serve.py` is the server the Docker image runs. It serves `DIST/www` and `DIST/disk`, adds the two headers (see
"The two headers"), answers `/rv-site.json`, and serves the landing page from `site/` at `/` and the machine at
`/desktop`. Open `http://localhost:8080/desktop`. `localhost` counts as a secure context, so no certificate is needed.
`--bind 127.0.0.1` keeps it to this computer; the default `0.0.0.0` answers the whole network, and over plain HTTP a
page on another computer's address does not work anyway (see "HTTPS or localhost").

Options: `--net-port` (where the page looks for rvRelay, default 8001), `--disk` (default `release`), `--gpu-exec`
(`vrend`, `webgpu` or `auto`), `--dns`.

**Without a relay** the machine starts and works, with no network. The page asks `http://localhost:8001/address`,
gets no answer and goes on without one; `?net=off` in the address skips the question.

**Pieces.** With a dist whose manifests have no `base`, the page fetches each piece the machine reads from the server
as it reads it. That works and is slower than Way 2, whose manifests let the page fetch ahead (6 pieces at a time,
the boot lists first). Measured on one computer over localhost, first visit, same files: panel at 18.6 s here,
11.8 s from the static tree of Way 2.

### rvRelay on Linux (optional)

rvRelay needs a TAP device and address translation, which only Linux gives it, and root for the setup. Without Docker:

    sudo tools/net-setup.sh
    python3 tools/net-relay.py --origin http://localhost:8080

`tools/net-setup.sh` makes the device `rvtap0` (10.0.5.1/24) and the forwarding; run it once per boot. The relay
listens on port 8001 and takes WebSocket connections only from the page origins you name with `--origin` (more than
one is allowed; a connection from any other origin gets 403). It is open: the machine reaches the whole internet from
this computer. It is the network only and answers no DNS (the Docker setup runs dnsmasq beside it, with an allowlist);
names resolve in the machine only if a resolver answers on 10.0.5.1, which was not tried. The restricted relay of the
public site (allowlist, limits) is the Docker one (docs/deploy.md). Whoever runs a relay is responsible for the
traffic that leaves through it. Checked: with the relay up, `curl localhost:8001/address` answers a number, the page
on `http://localhost:8080` connects ("rvRelay connected" in its log) and Konsole opens. On macOS there is no
native relay: use Way 1 without it, or Docker.

## Way 2: any static host

    tools/static-site.sh DIST OUT

makes `OUT`, a folder to put on the host. It needs Python 3. What it makes:

- the page at `/` (`index.html` is `dev.html`, which boots by itself) and everything from `DIST/www`;
- `rv-site.json`: `{"disk": "release", "gpu_exec": "vrend", "net": "off"}`. With `"net": "off"` the page makes no
  request to look for a relay. `--net-url wss://relay.example.com/relay` names a relay at another address instead
  (the page accepts `wss://HOST[:PORT][/PATH]`, and `ws://` for a relay on localhost; `--dns 10.0.5.1` goes with
  it when the relay hands out that resolver). `?net=` in the address overrides both;
- `disk/NAME/manifest.json` for every disk and the pieces as `disk/HASH.bin`, named by their sha256. The manifests
  keep `hashes` and the boot lists and get `"base": "disk/"`, so the page fetches pieces from the host itself and
  fetches ahead. Each piece is checked against its hash (`--no-verify` skips that);
- `dl/libs.json` with the library files named relative to `dl/` (a published one names the project's bucket);
- `_headers`: the two headers for every path, and a year's cache for `disk/*.bin` (a piece never changes under its name).

It prints the number of files, the total size and the largest file, so you can compare them with your host's limits.
Output of a run on the speed release's disks, with the pieces this computer had (2574 of the 3914 the release disk
has, plus the others): 2901 files, 2811 MiB, the largest file `rvgpu/rvgpu.wasm` at 15.4 MiB. A complete release is
about 4300 files and 4.1 GB, the largest file the same.

Options: `--disk NAME` (default `release`), `--disks A,B` (default: every disk in `DIST/disk`; the page uses the
disk, `home`, and `nqs` for the native programs), `--gpu-exec`, `--net-url`, `--dns`, `--copy` (copy files; the
default is hard links where DIST and OUT are on one file system), `--no-verify`, `--partial` (skip pieces the dist
lacks: for tests, the machine stops when it reads one), `--packed` and `--base` below.

To try the folder on your own computer first:

    python3 tools/static-serve.py OUT 8080

It serves the files and adds what `_headers` says, and nothing else, as a static host does. Open `http://localhost:8080/`.

### The two headers

    Cross-Origin-Opener-Policy: same-origin
    Cross-Origin-Embedder-Policy: require-corp

on every file, or the page cannot use shared memory and the machine does not start. `_headers` is in the format of
Netlify and Cloudflare Pages, which read it from the top of the folder. Any other host: set the same two headers for
all paths in its own way. **A host that cannot set response headers is not supported** (GitHub Pages is one). There is
no workaround here: a service worker that adds the headers is not tested and not shipped.

### HTTPS or localhost

Shared memory only works in a secure context: `https://` or `http://localhost`. A static host gives you HTTPS. A
computer's LAN address over plain `http://` does not work.

### Limits to check on your host

- **Files:** about 4300 for the release (one per distinct piece, one per library, the page's files). Cloudflare Pages
  documents 20,000 files per site on its free plan, and 25 MiB per file (checked 2026-12-02); the largest file here
  is 15.4 MiB.
- **Size:** 4.1 GB for the release disks and files. Check the host's total size and bandwidth: each new visitor
  downloads the parts of the disk they use (the first visit to the panel and one program is about 190 MiB over the
  wire in the project's own measurements; hundreds of MB to a few GB with more use).
- **Not tested** on any real host. The tool's output was served only by `tools/static-serve.py`, which applies `_headers`
  the way those hosts document it.

### Compressed pieces (`--packed DIR`)

The project's site sends pieces brotli-packed (`HASH.br.bin` with `Content-Encoding: br`), a third of the bytes.
`tools/pack-pieces.js DIST PACK` makes them; `tools/static-site.sh DIST OUT --packed PACK` then copies them beside the
whole ones, keeps `"enc": "br"` and `packed` in the manifests, and adds a rule to `_headers` that sends
`Content-Encoding: br` for `disk/*.br.bin`. Only for a host that sends that header unchanged and does not compress it
again. Checked only in `tests/static-site-check.sh` (the files and the manifest), not in a browser. Without `--packed` the manifests have neither key and the page fetches whole pieces, which every host can do.

### Pieces on object storage (`--base URL --pieces DIR`)

For a host with a file limit the disk's pieces do not fit under, the pieces can live elsewhere:
`tools/static-site.sh DIST OUT --base https://pieces.example.com/disk/ --pieces PIECES` leaves them out of `OUT`,
writes them to `PIECES/disk/`, and names `URL` in the manifests. Upload `PIECES/disk/` to where `URL` points. That
server must answer the page's request across origins: `Access-Control-Allow-Origin` with the page's origin (or `*`).
Without it the page fetches the pieces from your static host as `disk/NNNNNN`, which `OUT` does not have, and the
machine fails. Checked with a second local server on another port that sent the header: first visit to Konsole,
panel at 14.7 s, no errors. docs/deploy.md has the Cloudflare R2 version (`tools/r2-publish.py`).

## The project's bucket and other origins

The project's own disk pieces are on `https://disk.plasmaontheweb.com/disk/`. It sends `Access-Control-Allow-Origin`
only for `https://plasmaontheweb.com` (checked with curl, 2026-12-02: `Origin: https://example.org` and
`http://localhost:8080` get none). A page on another origin cannot use those pieces: the browser refuses them, the page
logs it, and after three failures falls back to the site's own pieces. A dist's manifests that still name that bucket
(`base`) therefore make a self-hosted page log hundreds of cross-origin errors and start slower (panel 17.6 s against
11.8 s, 121 console errors, `dl/libs.json` failing); the static tool removes `base`, `enc` and `packed` for that reason.

## What the page reads from `rv-site.json`

| key | meaning |
|---|---|
| `disk` | the disk a page without `?disk=` boots |
| `gpu_exec` | `vrend`, `webgpu` or `auto` |
| `net` | `"off"`: no network, no relay request |
| `net_url` | a relay at another address, `wss://HOST[:PORT][/PATH]` (or `ws://`) |
| `net_path` | a relay on this host under a path, `/relay` (the public site) |
| `net_port` | a relay on this host's name at this port (default 8001) |
| `dns` | the resolver the relay hands out, `10.0.5.N`, used when there is a relay |

A page without `rv-site.json` uses the defaults: relay on port 8001, no default disk.
