#!/usr/bin/env python3
"""The part of libnm's public headers that KF6 NetworkManagerQt and plasma-nm use, without glib (make-libnm-shim.py NMSRC DEST SYSROOT).

NetworkManagerQt includes <libnm/NetworkManager.h> and calls no libnm function: it wants NM's D-Bus constants and enums (nm-dbus-interface.h,
nm-vpn-dbus-interface.h: plain C), the names of the settings and their properties (#define NM_SETTING_..., in nm-setting-*.h, mixed with GObject
declarations) and NM_CHECK_VERSION. The full headers need glib, gobject and gio, which this build has not got. So: the two plain headers are copied
as they are, nm-version.h is the real one with its macros header made from the .in file, and the macros and enums of the others (the ones whose
text needs no glib) are copied into nm-shim-settings.h. NMSRC is NetworkManager 1.50.0 (download.gnome.org, sha256 fc03e738..., src/dl).
Also writes libnm.pc and a gio-2.0.pc that has nothing in it (NetworkManagerQt's CMake looks for the module and links nothing of it)."""
import glob
import os
import re
import shutil
import sys

src, dest, sysroot = sys.argv[1], sys.argv[2], sys.argv[3]
core = src + "/src/libnm-core-public"
client = src + "/src/libnm-client-public"
out = dest + "/libnm"
os.makedirs(out, exist_ok=True)
VERSION = "1.50.0"
major, minor, micro = VERSION.split(".")

for f in ("nm-dbus-interface.h", "nm-vpn-dbus-interface.h", "nm-version.h"):
    shutil.copy(core + "/" + f, out + "/" + f)
t = open(core + "/nm-version-macros.h.in").read()
for k, v in (("NM_MAJOR_VERSION", major), ("NM_MINOR_VERSION", minor), ("NM_MICRO_VERSION", micro)):
    t = re.sub(r"@%s@" % k, v, t)
t = re.sub(r"@(\w+)@", "0", t)
open(out + "/nm-version-macros.h", "w").write(t)

def strip_comments(s):
    return re.sub(r"/\*.*?\*/", "", s, flags=re.S)

macros, enums, seen = [], [], set()
for h in sorted(glob.glob(core + "/nm-setting-*.h") + [core + "/nm-connection.h", core + "/nm-core-types.h", core + "/nm-errors.h"]):
    text = open(h).read()
    text = re.sub(r"\\\n", " ", text)
    for m in re.finditer(r"^#\s*define\s+(NM_[A-Z0-9_]+)[ \t]+([^\n]*)$", text, re.M):
        name, body = m.group(1), strip_comments(m.group(2)).strip()
        if name in seen or not body or body.startswith("(") and "G_" in body or "G_" in body or "_get_type" in body or "NM_AVAILABLE" in name or "NM_DEPRECATED" in name:
            continue
        if re.match(r"NM_(TYPE|IS)_", name) or name.endswith("_H"):
            continue
        seen.add(name)
        macros.append("#ifndef %s\n#define %s %s\n#endif" % (name, name, body))
    for m in re.finditer(r"typedef\s+enum\s*(?:_NM_\w+\s*)?\{([^{}]*)\}\s*(NM\w+)\s*;", strip_comments(text), re.S):
        body, name = m.group(1), m.group(2)
        if name in seen:
            continue
        seen.add(name)
        body = re.sub(r"\bNM_AVAILABLE_IN_[0-9_]+\b|\bNM_DEPRECATED_IN_[0-9_]+\w*\b", "", body)
        enums.append("typedef enum {%s} %s;" % (body, name))
with open(out + "/nm-shim-settings.h", "w") as f:
    f.write("/* made by native/libnm-shim/make-libnm-shim.py from NetworkManager %s's public headers: macros and enums of nm-setting-*.h, nm-connection.h, nm-core-types.h, nm-errors.h that need no glib */\n#pragma once\n" % VERSION)
    f.write("\n".join(enums) + "\n\n" + "\n".join(macros) + "\n")
with open(out + "/NetworkManager.h", "w") as f:
    f.write("/* NetworkManager.h without glib (native/libnm-shim): D-Bus constants and enums, setting names, the version macros */\n#pragma once\n"
            "#include \"nm-version.h\"\n#include \"nm-dbus-interface.h\"\n#include \"nm-vpn-dbus-interface.h\"\n#include \"nm-shim-settings.h\"\n")
# (nm-version.h includes <glib.h> for the version/deprecation macros: these are all it uses of it)
open(dest + "/glib.h", "w").write("#pragma once\n/* native/libnm-shim: the macros NetworkManager's version header takes from glib; nothing else of glib is here */\n"
                                  "#define G_DEPRECATED\n#define G_DEPRECATED_FOR(f)\n#define G_UNAVAILABLE(maj, min)\n#define G_BEGIN_DECLS\n#define G_END_DECLS\n")
# (the two includes NetworkManagerQt makes without the directory)
open(out + "/nm-setting-connection.h", "w").write("#pragma once\n#include \"nm-shim-settings.h\"\n")
shutil.copy(out + "/NetworkManager.h", dest + "/NetworkManager.h") if False else None
pc = sysroot + "/usr/lib/pkgconfig"
os.makedirs(pc, exist_ok=True)
open(pc + "/libnm.pc", "w").write("prefix=/usr\nincludedir=${prefix}/include/libnm-shim\nName: libnm\nDescription: libnm's constants without glib (native/libnm-shim)\n"
                                  "Version: %s\nCflags: -I${includedir} -I${includedir}/libnm\n" % VERSION)
open(pc + "/gio-2.0.pc", "w").write("prefix=/usr\nName: gio-2.0\nDescription: nothing: NetworkManagerQt only asks that it is there (native/libnm-shim)\nVersion: 2.84.0\n")
print("macros", len(macros), "enums", len(enums))
