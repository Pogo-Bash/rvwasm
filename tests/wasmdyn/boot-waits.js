#!/usr/bin/env node
// Where a boot's seconds go, measured without pausing anything: the page's own records and the guest's files,
// read AFTER Plasma's panel is up (nothing is typed into the machine before). Writes OUT/ (one directory per visit):
//   summary.json   panel_s (seconds after the navigate), the page's time origin, the calibration pair (page ms <-> /proc/uptime)
//   switches.json  linuxOs.switches (C = a task made, K = a Worker ended, U/X = a CPU started/stopped; ms of performance.now())
//                  and runner_names (the fork-time name of each task)
//   births.jsonl   every Worker as DevTools saw it start (unpaused: waitForDebuggerOnStart is false), with its title and page time
//   pagelog.txt    linuxLog lines with the page time each was first seen (polled every 100 ms)
//   guest-*.txt    what the guest says afterwards: marks (file mtimes), logs, dmesg (printk.time=1 in ?kargs), /proc starttimes
// Options: --url URL --profile DIR --out DIR [--ready-timeout S] [--no-births] [--dump-timeout S (420: how long the guest may take to answer afterwards)] [--extra 'shell command run in the guest at the end'] [--no-panel (none is expected: after --ready-timeout only --extra is run)] [--brief (after the panel only --extra)]
//   with-browser.sh WHO node tests/wasmdyn/boot-waits.js --url 'http://127.0.0.1:8140/desktop?kargs=printk.time%3D1' --profile P --out OUT
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run this under tools/with-browser.sh WHO node ..."); process.exit(2); }
const args = process.argv.slice(2);
const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const url = opt("url"), profile = opt("profile"), out = opt("out"), readyTimeout = Number(opt("ready-timeout", 300)), extra = opt("extra", "");
const births = !args.includes("--no-births");
fs.mkdirSync(out, { recursive: true });
fs.rmSync(path.join(profile, "Default", "Sessions"), { recursive: true, force: true });
const CHROME = process.env.CHROME || path.join(os.homedir(), "dev/rvwasm/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const flags = ["--headless=new", "--mute-audio", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--window-size=1100,1500",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"];
const chrome = spawn(CHROME, [...flags, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const address = new Promise((resolve, reject) => { let err = ""; chrome.stderr.on("data", (d) => { err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) resolve(m[1]); }); chrome.on("exit", () => reject(new Error("Chrome exited: " + err))); });
const say = (s) => console.error(s);
// (a machine whose console stops answering, or a browser that does not close, must not hold the browser slot for ever)
setTimeout(() => { say("watchdog: giving up"); try { chrome.kill("SIGKILL"); } catch (e) {} process.exit(3); }, (readyTimeout + Number(opt("dump-timeout", 420))) * 1000).unref();
(async () => {
  const ws = new WebSocket(await address);
  const waiting = new Map(); let next = 1;
  const t0 = Date.now(), T = () => (Date.now() - t0) / 1000;
  const birthLog = fs.createWriteStream(path.join(out, "births.jsonl"));
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && waiting.has(msg.id)) { const w = waiting.get(msg.id); waiting.delete(msg.id); msg.error ? w.reject(new Error(msg.error.message)) : w.resolve(msg.result); return; }
    if (msg.method === "Target.attachedToTarget") { const i = msg.params.targetInfo; birthLog.write(JSON.stringify({ t: +T().toFixed(3), title: i.title, url: i.url.replace(/^.*\//, "").replace(/\?.*$/, ""), sid: msg.params.sessionId }) + "\n"); }
    else if (msg.method === "Target.detachedFromTarget") birthLog.write(JSON.stringify({ t: +T().toFixed(3), gone: msg.params.sessionId }) + "\n");
  };
  await new Promise((r) => (ws.onopen = r));
  const send = (method, params = {}, sessionId) => { const id = next++; ws.send(JSON.stringify({ id, method, params, sessionId })); return new Promise((resolve, reject) => waiting.set(id, { resolve, reject })); };
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  await send("Runtime.enable", {}, sessionId); await send("Page.enable", {}, sessionId);
  await send("Emulation.setFocusEmulationEnabled", { enabled: true }, sessionId).catch(() => {});
  // (unpaused: a Worker that starts is only reported, never held for a debugger)
  if (births) await send("Target.setAutoAttach", { autoAttach: true, waitForDebuggerOnStart: false, flatten: true, filter: [{ type: "worker" }] }, sessionId);
  const evaluate = async (expression, ms = 8000) => { const r = await Promise.race([send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }, sessionId), sleep(ms).then(() => null)]).catch(() => null); return r && r.result ? r.result.value : undefined; };
  const tNav = T();
  await send("Page.navigate", { url }, sessionId);
  const pageLog = fs.createWriteStream(path.join(out, "pagelog.txt"));
  let seen = 0, panel = null, panelNow = null;
  const poll = async () => {
    const r = await evaluate("(() => { const l = window.linuxLog || []; let n = 0; try { n = window.rvDisplay && rvDisplay.windows ? rvDisplay.windows().length : 0; } catch (e) {} return JSON.stringify({ now: performance.now(), n, len: l.length, lines: l.slice(" + seen + ") }); })()");
    if (!r) return;
    const o = JSON.parse(r);
    for (const l of o.lines) pageLog.write("T+" + T().toFixed(2) + " P" + (o.now / 1000).toFixed(2) + " " + String(l).replace(/\n/g, " | ") + "\n");
    seen = o.len;
    if (o.n >= 2 && panel === null) { panel = +(T() - tNav).toFixed(2); panelNow = o.now; say("PANEL at " + panel + " s after navigate (performance.now " + Math.round(o.now) + " ms)"); }
  };
  while (panel === null && T() - tNav < readyTimeout) { await poll(); await sleep(100); }
  await sleep(1500); await poll();
  const summary = { url, panel_s: panel, panel_now_ms: panelNow, nav_T: +tNav.toFixed(3), origin: await evaluate("performance.timeOrigin") };
  // the page's records
  const sw = await evaluate("JSON.stringify({ switches: window.linuxOs.switches, names: window.linuxOs.runner_names })", 20000);
  if (sw) fs.writeFileSync(path.join(out, "switches.json"), sw);
  // the guest, afterwards: a calibration pair first (page ms around a read of /proc/uptime), then the files
  const run = async (label, cmd, ms = 15000) => {
    const r = await evaluate("window.linuxRun(" + JSON.stringify(cmd) + ", " + (ms - 2000) + ").then((r) => JSON.stringify({ rc: r.rc, ms: r.ms, out: r.out, now: performance.now() }))", ms);
    if (!r) { say("guest " + label + ": no answer"); return null; }
    const o = JSON.parse(r); fs.writeFileSync(path.join(out, "guest-" + label + ".txt"), o.out); return o;
  };
  if (args.includes("--brief") && panel !== null) {   // (for a series: only when things happened, which --extra asks for)
    if (extra) await run("extra", extra, 20000);
  } else if (args.includes("--no-panel")) {   // (a machine that is to stay at its prompt: ?autostart=0; what it says to --extra is the result)
    if (extra) await run("extra", extra, 60000);
  } else if (panel !== null) {
    const c0 = await evaluate("performance.now()");
    const cal = await run("calib", "cat /proc/uptime", 8000);
    const c1 = await evaluate("performance.now()");
    summary.calib = { now_before: c0, now_after: c1, uptime: cal ? cal.out.trim() : null, guest_ms: cal ? cal.ms : null };
    await run("marks-init", "busybox stat -c '%n %y' /run/t.* /t.* 2>&1; cat /run/t.dateset 2>&1");
    await run("marks-desktop", "debian 'for f in /tmp/t.* /tmp/runtime-root/t.* /tmp/runtime-root/* /root/*.log /root/.cache/ksycoca6* /root/.cache/rv-ksycoca-*; do stat -c \"%n %.9Y %s\" \"$f\"; done 2>&1'");
    await run("dmesg", "dmesg");
    await run("ps", "debian 'getconf CLK_TCK; for s in /proc/[0-9]*/stat; do read -r a < $s; echo \"$a\" | cut -d\" \" -f1-4,14,15,22; done 2>/dev/null'");
    await run("autostart", "debian 'cat /root/desktop-status.log 2>&1; echo =====; head -c 20000 /root/autostart.log'");
    await run("wlserver", "debian 'cat /root/wlserver.log; echo =====; cat /root/rvgpu.log; echo =====; cat /root/xwayland.log 2>&1; echo =====; cat /root/sound.log 2>&1 | head -5'");
    await run("dbusmon", "debian 'gzip -c /root/dbus-monitor.log 2> /dev/null | base64 -w0 | head -c 300000'", 25000);   // (gzip+base64: the console is slow for long texts)
    if (extra) await run("extra", extra, 40000);
  } else say("no panel in " + readyTimeout + " s");
  fs.writeFileSync(path.join(out, "summary.json"), JSON.stringify(summary));
  console.log(JSON.stringify(summary));
  birthLog.end(); pageLog.end();
  await Promise.race([send("Browser.close").catch(() => {}), sleep(5000)]);
  setTimeout(() => { chrome.kill("SIGKILL"); process.exit(0); }, 5000);
  chrome.on("exit", () => process.exit(0));
})().catch((e) => { console.error(e); chrome.kill("SIGKILL"); process.exit(2); });
