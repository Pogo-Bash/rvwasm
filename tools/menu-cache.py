#!/usr/bin/env python3
"""menu-cache.py VISIT_DIR: docker/boot/menu-cache and menu-cache.from, the KDE menu and service cache that the boot image brings.

A first visit makes this cache with kbuildsycoca6 before the panel, some 2 s, and the result is the same for everyone with the same disks.
tools/x/desktop (kde_menu_ready) takes the image's copy when it was made from exactly what is there, and makes its own when not. So a cache left
behind by a new disk or new files in tools/x/xdg costs a visitor nothing but the time it was to save: make it again then, like the boot lists beside it.

VISIT_DIR is the --out of one first visit (a new --profile) of the site it is for, in which the guest said the cache:

  node tests/wasmdyn/boot-waits.js --url http://127.0.0.1:PORT/desktop --profile NEW --out VISIT_DIR --no-births --extra "$(tools/menu-cache.py --guest)"

The image under test must not have a menu-cache that fits already (then this only gives the same one back).
"""
import base64, gzip, os, re, sys

GUEST = "debian 'cd /root/.cache; echo; echo RV-MENU-FROM; cat /run/rv-menu-from; ls -N ksycoca6_*; gzip -9 -c ksycoca6_* | base64 -w 200; echo RV-MENU-END'"
if sys.argv[1:] == ["--guest"]:
    print(GUEST)
    sys.exit(0)
if len(sys.argv) != 2:
    sys.exit(__doc__)
text = open(os.path.join(sys.argv[1], "guest-extra.txt"), errors="replace").read()
m = re.search(r"^RV-MENU-FROM\n(.*?)^RV-MENU-END$", text, re.M | re.S)
if not m:
    sys.exit("menu-cache: the visit's guest-extra.txt has no cache")
files, env, *rest = m.group(1).split("\n")
names = [l for l in rest if l.startswith("ksycoca6_")]
if len(names) != 1 or not re.fullmatch(r"[0-9a-f]+ \d+", files):
    sys.exit("menu-cache: not one cache and what it was made from: %r %r" % (files, names))
data = gzip.decompress(base64.b64decode("".join(rest[rest.index(names[0]) + 1:])))
to = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docker", "boot", "menu-cache")
open(to, "wb").write(data)
open(to + ".from", "w").write("%s\n%s\n%s\n" % (files, env, names[0]))
print("menu-cache: %s, %d bytes, from %s" % (names[0], len(data), files))
