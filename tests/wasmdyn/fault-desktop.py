#!/usr/bin/env python3
"""fault-desktop.py [--shell-dies N:SECONDS] [--server-dies SECONDS] [--always-shell] > desktop-faulted

A copy of tools/x/desktop with failures made to order, for the browser gates of the shell's restart (tests/wasmdyn/coldboot.js on a dist
whose boot image carries this copy: cpio-append.py IMAGE usr/lib/wlserver/desktop:desktop-faulted):
  --shell-dies N:S   the first N starts of the native plasmashell are killed (kill -9) S seconds after they begin: the real program, mid-start
  --server-dies S    the window server is killed (kill -9) S seconds after its first start
The faults are counted in /tmp/rv-fault-* files of the guest, so a restarted program is not killed again.
"""
import re
import sys

args = sys.argv[1:]
import os
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "..", "..", "tools", "x", "desktop")).read()


def opt(name):
    return args[args.index(name) + 1] if name in args else None


shell = opt("--shell-dies")
server = opt("--server-dies")
if shell:
    n, secs = shell.split(":")
    anchor = "\t\t\tset -- sh -c '[ -w /root ] && exec"
    assert src.count(anchor) == 1
    fault = (
        "\t\t\tcat > /tmp/rv-fault.sh <<'FAULT'\n"
        "#!/bin/sh\n"
        "n=$(cat /tmp/rv-fault-count 2> /dev/null || echo 0); n=$((n + 1)); echo $n > /tmp/rv-fault-count\n"
        "if [ $n -le %s ]; then\n"
        "\t\"$@\" &\n"
        "\tp=$!\n"
        "\tsleep %s\n"
        "\techo \"fault: start $n of the shell killed (kill -9 $p)\" >&2\n"
        "\tkill -9 $p\n"
        "\twait $p\n"
        "\texit $?\n"
        "fi\n"
        "exec \"$@\"\n"
        "FAULT\n"
        "\t\t\tchmod 755 /tmp/rv-fault.sh\n" % (n, secs)
    )
    src = src.replace(anchor, fault + anchor)
    old = '"$NQ_PLASMASHELL" --no-respawn "$@"'
    assert src.count(old) == 1
    src = src.replace(old, '/tmp/rv-fault.sh "$NQ_PLASMASHELL" --no-respawn "$@"')
    # (the supervisor starts the native shell without the sh and env in front of it: from this word on)
    old = 'while [ "$1" != "$NQ_PLASMASHELL" ]; do shift; done'
    assert src.count(old) == 1
    src = src.replace(old, 'while [ "$1" != /tmp/rv-fault.sh ]; do shift; done')
if server:
    anchor = "\tstart_server || exit 1\n"
    assert src.count(anchor) == 1
    src = src.replace(
        anchor,
        anchor + "\t[ -e /tmp/rv-fault-server ] || { touch /tmp/rv-fault-server; ( sleep %s; echo \"fault: the window server killed\" >&2;"
        " kill -9 $server ) & }\n" % server,
    )
sys.stdout.write(src)
