#!/usr/bin/env node
// Does the test Chrome keep and revalidate a file the way the server's headers say? One kept profile, Chrome started twice, a page that fetches
// FILES (default: rv.sha256 vmlinux-wasm64_nommu.wasm) with the page's own fetch modes; the server's REQ_LOG (REQ_LOG_HEADERS=1) says what came.
//   with-browser.sh WHO node cache-probe.js --url http://127.0.0.1:PORT/probe.html --profile DIR [--files a,b]
"use strict";
const { spawn } = require("child_process");
const fs = require("fs"), os = require("os"), path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run under tools/with-browser.sh"); process.exit(2); }
const args = process.argv.slice(2); const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const url = opt("url"), profile = opt("profile"), files = opt("files", "rv.sha256,vmlinux-wasm64_nommu.wasm").split(","), rounds = Number(opt("rounds", 3));
const CHROME = process.env.CHROME;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  for (let round = 1; round <= rounds; round++) {
    const chrome = spawn(CHROME, ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
    const ws = new WebSocket(await new Promise((resolve) => { let b = ""; chrome.stderr.on("data", (d) => { b += d; const m = /ws:\/\/\S+/.exec(b); if (m) resolve(m[0]); }); }));
    await new Promise((r) => (ws.onopen = r));
    let id = 0; const waiting = new Map();
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } };
    const send = (method, params, sessionId) => new Promise((r) => { const i = ++id; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params, sessionId })); });
    const { result: { targetId } } = await send("Target.createTarget", { url });
    const { result: { sessionId } } = await send("Target.attachToTarget", { targetId, flatten: true });
    await sleep(1500);
    for (const mode of ["default", "no-cache"]) {
      for (const f of files) {
        const r = await send("Runtime.evaluate", { expression: `fetch(${JSON.stringify("/" + f)}, {cache: ${JSON.stringify(mode)}}).then(async (r) => { const b = await r.arrayBuffer(); return r.status + " " + b.byteLength; })`, awaitPromise: true, returnByValue: true }, sessionId);
        console.log("round " + round + " " + mode + " " + f + ": " + (r.result.result && r.result.result.value));
      }
    }
    await send("Browser.close").catch(() => {});
    await new Promise((r) => { chrome.on("exit", r); setTimeout(() => { chrome.kill("SIGKILL"); r(); }, 15000); });
  }
})();
