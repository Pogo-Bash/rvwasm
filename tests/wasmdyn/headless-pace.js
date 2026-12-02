#!/usr/bin/env node
// How a headless page is paced, and what a DevTools poll does to it. Launches Chrome for Testing headless with the same
// flags as tests/wasmdyn/coldboot.js, opens pace.html (a file: URL), and runs phases of 8 s each:
//   idle      no DevTools traffic at all
//   poll1     Runtime.evaluate("1") once a second
//   poll5     Runtime.evaluate("1") five times a second
//   poll50    Runtime.evaluate("1") fifty times a second
// and prints the rAF / setTimeout(0) / setTimeout(4) counts per second of each phase. Variants by argv:
//   --no-focus      skip Emulation.setFocusEmulationEnabled
//   --no-bg-flags   skip the --disable-background-* flags
//   --begin-frame   use --enable-begin-frame-control (BeginFrames only on demand)
// Run: with-browser.sh WHO node pace.js [variant]
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const args = process.argv.slice(2);
const CHROME = process.env.CHROME || path.join(os.homedir(), "dev/rvwasm/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "rvbench-pace-"));
const flags = ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--window-size=1100,1500"];
if (!args.includes("--no-bg-flags")) flags.push("--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows");
if (args.includes("--begin-frame")) flags.push("--enable-begin-frame-control");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const chrome = spawn(CHROME, [...flags, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const address = new Promise((resolve, reject) => { let err = ""; chrome.stderr.on("data", (d) => { err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) resolve(m[1]); }); chrome.on("exit", () => reject(new Error("Chrome exited: " + err))); });
(async () => {
  const ws = new WebSocket(await address);
  const waiting = new Map(); let next = 1;
  ws.onmessage = (event) => { const msg = JSON.parse(event.data); if (msg.id && waiting.has(msg.id)) { const w = waiting.get(msg.id); waiting.delete(msg.id); msg.error ? w.reject(new Error(msg.error.message)) : w.resolve(msg.result); } };
  await new Promise((r) => (ws.onopen = r));
  const send = (method, params = {}, sessionId) => { const id = next++; ws.send(JSON.stringify({ id, method, params, sessionId })); return new Promise((resolve, reject) => waiting.set(id, { resolve, reject })); };
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  await send("Runtime.enable", {}, sessionId); await send("Page.enable", {}, sessionId);
  if (!args.includes("--no-focus")) await send("Emulation.setFocusEmulationEnabled", { enabled: true }, sessionId).catch(() => {});
  const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true }, sessionId)).result.value;
  await send("Page.navigate", { url: "file://" + path.join(__dirname, "headless-pace.html") + (process.env.PACE_Q || "") }, sessionId);
  await sleep(1500);
  const read = async () => JSON.parse(await evaluate("JSON.stringify(window.__pace)"));
  const PHASE_MS = 8000;
  const phases = [["idle", 0], ["poll1", 1000], ["poll5", 200], ["poll50", 20], ["idle2", 0]];
  const out = { variant: args.join(" ") || "coldboot-flags", vis: null, phases: {} };
  for (const [name, every] of phases) {
    const a = await read(); const ta = Date.now();
    if (every) { const end = ta + PHASE_MS; while (Date.now() < end) { await evaluate("1"); await sleep(every); } }
    else await sleep(PHASE_MS);
    const b = await read(); const dt = (Date.now() - ta) / 1000;
    out.vis = b.vis + (b.hidden ? " hidden" : " shown") + " focus=" + b.hasFocus;
    out.phases[name] = { raf_hz: +((b.raf - a.raf) / dt).toFixed(1), t0_hz: Math.round((b.t0 - a.t0) / dt), t4_hz: Math.round((b.t4 - a.t4) / dt) };
  }
  console.log(JSON.stringify(out));
  await send("Browser.close").catch(() => {});
  setTimeout(() => { chrome.kill("SIGKILL"); process.exit(0); }, 3000);
  chrome.on("exit", () => process.exit(0));
})().catch((e) => { console.error(e); chrome.kill("SIGKILL"); process.exit(2); });
