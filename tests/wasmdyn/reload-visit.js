#!/usr/bin/env node
// The return visits that come right after the last one, in one browser: the page reloaded, and the tab closed and opened again. The new
// page must find the disks' files (the old page's workers let go of them a little after they are gone), not fall back to memory-only disks.
//   tools/with-browser.sh WHO node tests/wasmdyn/reload-visit.js --url http://127.0.0.1:PORT/desktop --profile DIR [--runs reload,reopen]
// Prints each visit's time to the panel and the disks' lines; exit 0 when no visit says "in use by another tab".
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run this under tools/with-browser.sh WHO node ..."); process.exit(2); }
const args = process.argv.slice(2);
const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const url = opt("url"), runs = opt("runs", "reload,reopen").split(","), timeout = Number(opt("timeout", 300));
const profile = opt("profile") || fs.mkdtempSync(path.join(os.tmpdir(), "rvnat-"));
const CHROME = process.env.CHROME || path.join(os.homedir(), "dev/rvwasm/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
fs.rmSync(path.join(profile, "Default", "Sessions"), { recursive: true, force: true });  // (see coldboot.js)
const chrome = spawn(CHROME, ["--headless=new", "--mute-audio", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--window-size=1100,1500",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
(async () => {
  const wsUrl = await new Promise((resolve) => { let b = ""; chrome.stderr.on("data", (d) => { b += d; const m = /ws:\/\/\S+/.exec(b); if (m) resolve(m[0]); }); });
  const ws = new WebSocket(wsUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const waiting = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } };
  const send = (method, params, sessionId) => new Promise((r) => { const i = ++id; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params, sessionId })); });
  const open = async () => {
    const { result: { targetId } } = await send("Target.createTarget", { url });
    const { result: { sessionId } } = await send("Target.attachToTarget", { targetId, flatten: true });
    return { targetId, sessionId };
  };
  const value = async (tab, expression) => { const r = await send("Runtime.evaluate", { expression, returnByValue: true }, tab.sessionId); return r.result && r.result.result ? r.result.result.value : undefined; };
  const panel = async (tab, began, name) => {
    let locked = false;
    for (;;) {
      const n = await value(tab, "(() => { try { return window.rvDisplay.windows().length; } catch (e) { return 0; } })()").catch(() => 0);
      const text = (await value(tab, "[...document.querySelectorAll('.xterm-rows > div')].map((d) => d.textContent).filter((l) => /\\[Disk /.test(l)).join('\\n')")) || "";
      locked = locked || /in use by another tab/.test(text);
      if (n >= 2) { console.log(name + ": panel " + ((Date.now() - began) / 1000).toFixed(1) + " s" + (locked ? ", MEMORY-ONLY DISKS (in use by another tab)" : ", disks kept")); return locked; }
      if (Date.now() - began > timeout * 1000) { console.log(name + ": no panel in " + timeout + " s"); return true; }
      await sleep(250);
    }
  };
  let tab = await open(), bad = await panel(tab, Date.now(), "first");
  await sleep(5000);
  for (const run of runs) {
    const began = Date.now();
    if (run == "reload") {
      await send("Page.reload", {}, tab.sessionId);
    } else {
      await send("Target.closeTarget", { targetId: tab.targetId });
      tab = await open();
    }
    await sleep(1000);
    bad = (await panel(tab, began, run)) || bad;
    await sleep(5000);
  }
  await send("Browser.close").catch(() => {});
  await new Promise((r) => { chrome.on("exit", r); setTimeout(() => { chrome.kill("SIGKILL"); r(); }, 15000); });
  process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); chrome.kill("SIGKILL"); process.exit(2); });
