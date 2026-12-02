#!/usr/bin/env node
// Under tools/with-browser.sh: node run.js --url http://127.0.0.1:PORT --mode A|B|D --profile DIR --run MS --visits N --out DIR
// Each visit: Chrome started on the profile, the page opened with ?mode=&run=, the result waited for, then 6 s of quiet (V8 writes the cache 2 s after
// the last top-tier code), the wasm trace and the V8.WasmCodeCaching histogram taken, Chrome closed; the Code Cache dir copied to OUT/visitN.
"use strict";
const { spawn, execSync } = require("child_process");
const fs = require("fs"), path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run under tools/with-browser.sh"); process.exit(2); }
const args = process.argv.slice(2); const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const base = opt("url"), mode = opt("mode", "A"), profile = opt("profile"), runMs = opt("run", "8000"), visits = Number(opt("visits", 2)), out = opt("out");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  fs.mkdirSync(out, { recursive: true });
  for (let v = 1; v <= visits; v++) {
    const chrome = spawn(process.env.CHROME, ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
    const ws = new WebSocket(await new Promise((resolve) => { let b = ""; chrome.stderr.on("data", (d) => { b += d; const m = /ws:\/\/\S+/.exec(b); if (m) resolve(m[0]); }); }));
    await new Promise((r) => (ws.onopen = r));
    let id = 0; const waiting = new Map(); const traced = [];
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } else if (m.method === "Tracing.dataCollected") traced.push(...m.params.value); };
    const send = (method, params, sessionId) => new Promise((r) => { const i = ++id; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params, sessionId })); });
    await send("Tracing.start", { traceConfig: { includedCategories: ["v8.wasm", "v8", "blink", "devtools.timeline", "disabled-by-default-v8.wasm.detailed"] }, transferMode: "ReportEvents" });
    const { result: { targetId } } = await send("Target.createTarget", { url: base + "/p.html?mode=" + mode + "&run=" + runMs + (opt("extra") ? "&" + opt("extra") : "") });
    const { result: { sessionId } } = await send("Target.attachToTarget", { targetId, flatten: true });
    let result = null;
    for (let i = 0; i < 400 && !result; i++) { await sleep(250); const r = await send("Runtime.evaluate", { expression: "JSON.stringify(window.result || null)", returnByValue: true }, sessionId); result = JSON.parse(r.result.result.value || "null"); }
    await sleep(6000);
    const done = new Promise((r) => { const f = ws.onmessage; ws.onmessage = (e) => { f(e); if (JSON.parse(e.data).method === "Tracing.tracingComplete") r(); }; });
    await send("Tracing.end"); await Promise.race([done, sleep(20000)]);
    const hist = {}; for (const name of ["V8.WasmCodeCaching", "V8.WasmStreamingInputType"]) { const r = await send("Browser.getHistogram", { name }); hist[name] = r.result && r.result.histogram ? r.result.histogram.buckets.map((b) => [b.low, b.high, b.count]) : null; }
    const names = {}; for (const e of traced) { if (/wasm|Wasm|ache|Digest|Chunk|Serial|Deserial/.test(e.name)) { names[e.name] = (names[e.name] || 0) + 1; } } names.__events = traced.length;
    const hits = traced.filter((e) => /moduleCache|cachedModule|Digest/.test(e.name)).map((e) => ({ name: e.name, args: e.args }));
    console.log(JSON.stringify({ mode, visit: v, result, hist, names, hits }));
    await send("Browser.close").catch(() => {});
    await new Promise((r) => { chrome.on("exit", r); setTimeout(() => { chrome.kill("SIGKILL"); r(); }, 15000); });
    execSync("rm -rf " + JSON.stringify(path.join(out, "visit" + v)) + "; cp -R " + JSON.stringify(path.join(profile, "Default", "Code Cache")) + " " + JSON.stringify(path.join(out, "visit" + v)) + " 2>/dev/null || true");
    let found = ""; try { found = execSync("cd " + JSON.stringify(path.join(out, "visit" + v)) + " && for f in $(find . -type f); do strings -n 6 $f | grep -o 'http[^ ]*wasm' | sort -u | tr '\\n' ' ' | sed \"s|^|$f m.wasm-mentions=|\"; done", { encoding: "utf8" }); } catch (e) {}
    console.log("code cache after visit " + v + ": " + found.replace(/\n/g, " | "));
  }
})();
