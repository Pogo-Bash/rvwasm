#!/usr/bin/env python3
"""cpuslow.py PROFILE_DIR SLOWDOWN [PERIOD_MS]: make the test browser's renderer processes (the page and every Worker it runs: dedicated Workers
are threads of the renderer) SLOWDOWN times slower, by letting them run for PERIOD_MS/SLOWDOWN of every PERIOD_MS (default 20) and holding
them (SIGSTOP) for the rest. Every thread of the process stops together, so CPU work takes SLOWDOWN times the wall time, whatever the number of
threads; waits for the network (the server's own pacing) are not stretched. Not changed: the browser process, the network and GPU processes,
the number of cores (a 4-core visitor has fewer than this Mac's 14: the modest profile is a floor on the difference, not a 4-core machine).
Processes are found by `--user-data-dir=PROFILE_DIR` and `--type=renderer`, again every second; it ends when no such process is left for 30 s
or on SIGTERM (it waits for the first one: a visit may queue for the browser slot first) (a stopped process is always continued first). Why not Chrome's own throttle: Emulation.setCPUThrottlingRate is per page target and
does not reach Workers (tests/wasmdyn/throttle-proof.js shows what each way does)."""
import os
import signal
import subprocess
import sys
import time

profile, slow = sys.argv[1], float(sys.argv[2])
period = float(sys.argv[3]) / 1000 if len(sys.argv) > 3 else 0.02
run = period / slow
stop = period - run
pids = []
done = False


def find():
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    return [int(l.split(None, 1)[0]) for l in out.splitlines() if "--user-data-dir=" + profile in l and "--type=renderer" in l]


def cont(*_):
    global done
    done = True
    for p in pids:
        try:
            os.kill(p, signal.SIGCONT)
        except OSError:
            pass


signal.signal(signal.SIGTERM, cont)
signal.signal(signal.SIGINT, cont)
last_seen = None
last_find = 0.0
while not done:
    if time.time() - last_find > 1:
        pids = find()
        last_find = time.time()
        if pids:
            last_seen = last_find
        elif last_seen is not None and last_find - last_seen > 30:
            break
    if not pids or slow <= 1:
        time.sleep(0.2)
        continue
    for p in pids:
        try:
            os.kill(p, signal.SIGSTOP)
        except OSError:
            pass
    time.sleep(stop)
    for p in pids:
        try:
            os.kill(p, signal.SIGCONT)
        except OSError:
            pass
    time.sleep(run)
cont()
