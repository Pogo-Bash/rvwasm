#!/usr/bin/env node
// Does the throttle work? Measured inside the browser, in a Worker (where the disk worker and the machine run) and on the page:
//   - CPU: N Workers at once each run the same fixed integer loop; the time of the slowest (ms) and of the page's own copy
//   - network: a Worker fetches PIECES disk pieces (1 MiB each, SIZE x PAR at once) from the site: MB/s over the whole fetch; and the
//     time to the first byte of a small file (the round trip: min of 8)
// Options: --base http://127.0.0.1:PORT (a serve-local-site.py with the manifests of the dist it serves) --slow X (cpuslow.py, X times slower)
//   --cdp-cpu X (Chrome's own Emulation.setCPUThrottlingRate on the page, to show that it does not reach Workers) --workers N --pieces P --disk release
//   with-browser.sh WHO node tests/wasmdyn/throttle-proof.js --base ... [--slow 4]
"use strict";
const { spawn } = require("child_process");
const fs = require("fs"), os = require("os"), path = require("path");
if (process.env.RV_BROWSER != "1") { console.error("run this under tools/with-browser.sh WHO node ..."); process.exit(2); }
const args = process.argv.slice(2);
const opt = (n, d) => (args.includes("--" + n) ? args[args.indexOf("--" + n) + 1] : d);
const base = opt("base"), slow = Number(opt("slow", 1)), cdpCpu = Number(opt("cdp-cpu", 1)), nw = Number(opt("workers", 4)), pieces = Number(opt("pieces", 12)), disk = opt("disk", "release");
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "rvbench-tp-"));
const CHROME = process.env.CHROME || path.join(os.homedir(), "dev/rvwasm/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const chrome = spawn(CHROME, ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run", "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
let slower = null;
const done = (code) => { try { if (slower) slower.kill("SIGTERM"); } catch (e) {} setTimeout(() => { try { chrome.kill("SIGKILL"); } catch (e) {} fs.rmSync(profile, { recursive: true, force: true }); process.exit(code); }, 1500); };
setTimeout(() => done(3), 300000).unref();
const address = new Promise((resolve) => { let err = ""; chrome.stderr.on("data", (d) => { err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) resolve(m[1]); }); });
(async () => {
  const ws = new WebSocket(await address); const waiting = new Map(); let next = 1;
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { const w = waiting.get(m.id); waiting.delete(m.id); m.error ? w.reject(new Error(m.error.message)) : w.resolve(m.result); } };
  await new Promise((r) => (ws.onopen = r));
  const send = (method, params = {}, sessionId) => { const id = next++; ws.send(JSON.stringify({ id, method, params, sessionId })); return new Promise((resolve, reject) => waiting.set(id, { resolve, reject })); };
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  await send("Page.enable", {}, sessionId);
  await send("Page.navigate", { url: base + "/xterm.css" }, sessionId); await sleep(1500);
  if (cdpCpu > 1) await send("Emulation.setCPUThrottlingRate", { rate: cdpCpu }, sessionId);
  if (slow > 1) slower = spawn("python3", [path.join(__dirname, "cpuslow.py"), profile, String(slow)], { stdio: "inherit" });
  await sleep(2500);
  const man = JSON.parse(await (await fetch(base + "/disk/" + disk + "/manifest.json", { headers: { "accept-encoding": "identity" } })).text());
  const hashes = man.boot.slice(0, pieces).map((i) => man.hashes[i]);
  const code = `(async () => {
    const loop = () => { let x = 1; const t = performance.now(); for (let i = 0; i < 300e6; i++) x = (x * 1664525 + 1013904223) | 0; return [performance.now() - t, x]; };
    const workerSrc = '(' + (() => { onmessage = (e) => { let x = 1; const t = performance.now(); for (let i = 0; i < 300e6; i++) x = (x * 1664525 + 1013904223) | 0; postMessage(performance.now() - t); }; }).toString() + ')()';
    const url = URL.createObjectURL(new Blob([workerSrc]));
    const times = await Promise.all(Array.from({ length: ${nw} }, () => new Promise((res) => { const w = new Worker(url); w.onmessage = (e) => { res(e.data); w.terminate(); }; w.postMessage(0); })));
    const pageMs = loop()[0];
    // network, from a Worker: the pieces ${pieces} at once (the site's pool of connections is the browser's: 6 per host on HTTP/1.1)
    const netSrc = '(' + (() => { onmessage = async (e) => { const { base, hashes } = e.data; const rtt = []; for (let i = 0; i < 8; i++) { const t = performance.now(); const r = await fetch(base + '/xterm.css?x=' + Math.random()); await r.arrayBuffer(); rtt.push(performance.now() - t); }
      const t0 = performance.now(); const sizes = await Promise.all(hashes.map(async (h) => { const r = await fetch(base + '/disk/' + h + '.bin'); return (await r.arrayBuffer()).byteLength; })); const bytes = sizes.reduce((a, b) => a + b, 0); postMessage({ rtt, bytes, ms: performance.now() - t0 }); }; }).toString() + ')()';
    const nu = URL.createObjectURL(new Blob([netSrc]));
    const net = await new Promise((res) => { const w = new Worker(nu); w.onmessage = (e) => { res(e.data); w.terminate(); }; w.postMessage({ base: ${JSON.stringify(base)}, hashes: ${JSON.stringify(hashes)} }); });
    return JSON.stringify({ worker_cpu_ms: times.map(Math.round), page_cpu_ms: Math.round(pageMs), rtt_ms_min: Math.round(Math.min(...net.rtt)), rtt_ms_median: Math.round(net.rtt.sort((a, b) => a - b)[4]), net_bytes: net.bytes, net_ms: Math.round(net.ms), net_mbit_s: +(net.bytes * 8 / net.ms / 1000).toFixed(2) });
  })()`;
  const r = await send("Runtime.evaluate", { expression: code, awaitPromise: true, returnByValue: true }, sessionId);
  console.log(JSON.stringify({ slow, cdp_cpu: cdpCpu, ...(r.result.value ? JSON.parse(r.result.value) : { error: JSON.stringify(r) }) }));
  done(0);
})().catch((e) => { console.error(e); done(1); });
