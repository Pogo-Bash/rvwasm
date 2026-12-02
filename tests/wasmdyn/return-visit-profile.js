#!/usr/bin/env node
// A return visit, profiled: every Worker of the page is attached to as it starts (events handled the moment they arrive,
// never queued behind a poll), the browser's sampling profiler started in it before it runs, and stopped STOP_AFTER s
// after Plasma's panel is up. Writes OUT.json: per Worker its name, start time, samples, self time by function; prints the
// panel time, the Worker births by name over time, and the Workers and functions that took the most CPU.
//   with-browser.sh WHO node profboot.js --url URL --profile DIR --out OUT.json [--interval-us 1000] [--stop-after 3] [--no-profile]
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run this under tools/with-browser.sh WHO node ..."); process.exit(2); }
const args = process.argv.slice(2);
const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const url = opt("url"), profile = opt("profile"), outFile = opt("out", "profboot.json");
const intervalUs = Number(opt("interval-us", 1000)), stopAfter = Number(opt("stop-after", 3)), readyTimeout = Number(opt("ready-timeout", 400));
const doProfile = !args.includes("--no-profile"); const instrument = opt("instrument", "all"); const loopMs = Number(opt("loop-ms", 200));  // all | raf | timer | none const loopMs = Number(opt("loop-ms", 200));
const CHROME = process.env.CHROME || path.join(os.homedir(), "dev/rvwasm/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
fs.rmSync(path.join(profile, "Default", "Sessions"), { recursive: true, force: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const flags = ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--window-size=1100,1500",
  "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"];
const chrome = spawn(CHROME, [...flags, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const address = new Promise((resolve, reject) => { let err = ""; chrome.stderr.on("data", (d) => { err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) resolve(m[1]); }); chrome.on("exit", () => reject(new Error("Chrome exited: " + err))); });
(async () => {
  const ws = new WebSocket(await address);
  const waiting = new Map(); let next = 1;
  const workers = new Map();   // sessionId -> { title, url, t0, started, gone }
  const t0 = Date.now(), T = () => (Date.now() - t0) / 1000;
  const send = (method, params = {}, sessionId) => { const id = next++; ws.send(JSON.stringify({ id, method, params, sessionId })); return new Promise((resolve, reject) => waiting.set(id, { resolve, reject })); };
  const ask = (method, params, sessionId, ms = 5000) => Promise.race([send(method, params, sessionId), sleep(ms).then(() => null)]).catch(() => null);
  const attach = { autoAttach: true, waitForDebuggerOnStart: true, flatten: true };
  const onAttached = async (p) => {
    const sid = p.sessionId, info = p.targetInfo;
    if (info.type !== "worker") { await ask("Runtime.runIfWaitingForDebugger", {}, sid); return; }
    workers.set(sid, { title: info.title, url: info.url.replace(/^.*\//, "").replace(/\?.*$/, ""), t0: +T().toFixed(2), started: false, gone: null });
    if (doProfile) {
      await ask("Profiler.enable", {}, sid);
      await ask("Profiler.setSamplingInterval", { interval: intervalUs }, sid);
      workers.get(sid).started = !!(await ask("Profiler.start", {}, sid));
    }
    await ask("Target.setAutoAttach", attach, sid);
    await ask("Runtime.runIfWaitingForDebugger", {}, sid);
  };
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && waiting.has(msg.id)) { const w = waiting.get(msg.id); waiting.delete(msg.id); msg.error ? w.reject(new Error(msg.error.message)) : w.resolve(msg.result); return; }
    if (msg.method === "Target.attachedToTarget") onAttached(msg.params);
    else if (msg.method === "Target.detachedFromTarget" && workers.has(msg.params.sessionId)) workers.get(msg.params.sessionId).gone = +T().toFixed(2);
  };
  await new Promise((r) => (ws.onopen = r));
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  await send("Runtime.enable", {}, sessionId); await send("Page.enable", {}, sessionId);
  await send("Emulation.setFocusEmulationEnabled", { enabled: true }, sessionId).catch(() => {});
  if (!args.includes("--no-autoattach")) await send("Target.setAutoAttach", attach, sessionId);
  const evaluate = async (expression) => { const r = await ask("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true }, sessionId, 8000); return r && r.result ? r.result.value : undefined; };
  // counters installed before the document runs: frames, timers and long tasks of the page's main thread
  if (instrument !== "none") await send("Page.addScriptToEvaluateOnNewDocument", { source: `window.__pace = { raf: 0, t0: 0, long_ms: 0, long_n: 0, msg: 0 };
    ` + (instrument !== "timer" ? `const raf0 = window.requestAnimationFrame.bind(window); const tick = () => { window.__pace.raf++; raf0(tick); }; raf0(tick);` : ``) + `
    ` + (instrument !== "raf" ? `const t0 = () => { window.__pace.t0++; setTimeout(t0, 0); }; setTimeout(t0, 0);` : ``) + `
    try { new PerformanceObserver((l) => { for (const e of l.getEntries()) { window.__pace.long_ms += e.duration; window.__pace.long_n++; } }).observe({ type: "longtask", buffered: true }); } catch (e) {}
    const W = window.Worker; window.Worker = function (...a) { const w = new W(...a); w.addEventListener("message", () => { window.__pace.msg++; }); return w; }; window.Worker.prototype = W.prototype;` }, sessionId);
  const tNav = T();
  await send("Page.navigate", { url }, sessionId);
  let panel = null;
  const marks = [];
  while (panel === null && T() < readyTimeout) {
    const n = args.includes("--cb-expr") ? JSON.parse((await evaluate("(() => { const d = window.rvDisplay; return d && d.windows ? JSON.stringify(d.windows().map((w) => ({ id: w.id, kind: w.kind, layer: w.layer, x: w.x, y: w.y, w: w.w, h: w.h, appId: w.appId, title: w.title }))) : '[]'; })()")) || "[]").length
      : (await evaluate("(() => { try { return window.rvDisplay.windows().length; } catch (e) { return 0; } })()")) || 0;
    if (n >= 2) panel = +(T() - tNav).toFixed(2);
    else await sleep(loopMs);
  }
  const pace = await evaluate("JSON.stringify(Object.assign({}, window.__pace, { vis: document.visibilityState, t: performance.now() }))");
  console.error("panel " + panel + " s after navigate; workers born " + workers.size + "; loop " + loopMs + " ms; page counters " + pace);
  // the page's own log lines with times, where it has them
  const pageLog = (await evaluate("(window.linuxLog || []).slice(0, 400).join('\\n')")) || "";
  if (panel !== null) await sleep(stopAfter * 1000);
  const out = { url, panel_s: panel, interval_us: intervalUs, workers: [], pageLog };
  const fold = (prof) => {
    const nodes = new Map(prof.nodes.map((n) => [n.id, n])); const count = new Map();
    for (const id of prof.samples) count.set(id, (count.get(id) || 0) + 1);
    const self = {};
    for (const [id, c] of count) { const f = nodes.get(id).callFrame; let u = f.url || ""; u = u.startsWith("wasm://") ? "wasm:" + u.replace(/^wasm:\/\/wasm\//, "").replace(/-[0-9a-f]{6,}$/, "") : u.replace(/^.*\//, "").replace(/\?.*$/, ""); const k = (f.functionName || "(anonymous)") + " " + u; self[k] = (self[k] || 0) + c; }
    const ms = prof.timeDeltas ? prof.timeDeltas.reduce((a, b) => a + b, 0) / 1000 : 0;
    return { samples: prof.samples.length, span_ms: Math.round(ms), self };
  };
  if (doProfile) {
    await Promise.all([...workers].map(async ([sid, w]) => {
      if (w.gone !== null || !w.started) return;
      const ts = Date.now(); const r = await ask("Profiler.stop", {}, sid, 120000); w.stop_ms = Date.now() - ts;
      if (r && r.profile) Object.assign(w, fold(r.profile)); else w.stop_failed = true;
    }));
  }
  for (const w of workers.values()) out.workers.push(w);
  console.error("stop failed for " + out.workers.filter((w) => w.stop_failed).length + " live Workers; slowest stops " + out.workers.filter((w) => w.stop_ms).sort((a, b) => b.stop_ms - a.stop_ms).slice(0, 5).map((w) => w.title + " " + w.stop_ms + " ms").join(", "));
  fs.writeFileSync(outFile, JSON.stringify(out));
  // births by name over time (one line per second: names of the Workers born in it)
  const byName = {};
  for (const w of out.workers) { const k = w.title.replace(/ \(\d+\)$/, ""); (byName[k] = byName[k] || []).push(w.t0 - tNav); }
  console.error("births (first .. last, count): " + Object.entries(byName).sort((a, b) => a[1][0] - b[1][0]).map(([k, v]) => k + " " + Math.min(...v).toFixed(1) + ".." + Math.max(...v).toFixed(1) + " x" + v.length).join(" | "));
  if (doProfile) {
    const live = out.workers.filter((w) => w.samples);
    const idle = (k) => /Atomics\.wait|^\(idle\)|^\(program\)|^\(garbage collector\)|^\(root\)/.test(k);
    const busy = (w) => Object.entries(w.self).filter(([k]) => !idle(k)).reduce((a, [, c]) => a + c, 0);
    console.error("top Workers by non-idle samples (" + intervalUs + " us each): " + live.map((w) => [w, busy(w)]).sort((a, b) => b[1] - a[1]).slice(0, 14).map(([w, b]) => w.title + "=" + (b * intervalUs / 1e6).toFixed(2) + "s").join(", "));
    const agg = {}; for (const w of live) for (const [k, c] of Object.entries(w.self)) if (!idle(k)) agg[k] = (agg[k] || 0) + c;
    console.error("top functions overall: " + Object.entries(agg).sort((a, b) => b[1] - a[1]).slice(0, 25).map(([k, c]) => (c * intervalUs / 1e6).toFixed(2) + "s " + k.slice(0, 80)).join("\n  "));
  }
  await send("Browser.close").catch(() => {});
  setTimeout(() => { chrome.kill("SIGKILL"); process.exit(0); }, 5000);
  chrome.on("exit", () => process.exit(0));
})().catch((e) => { console.error(e); chrome.kill("SIGKILL"); process.exit(2); });
