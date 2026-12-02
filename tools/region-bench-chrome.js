#!/usr/bin/env node
// tools/region-bench.js in Chrome: the same dumped region modules and the same snapshots, run by the test
// Chrome's V8 in a Worker of a page (cross-origin isolated, so the shared memories exist), for comparing code
// shapes in the engine people actually have. No machine is booted: the page is a few hundred lines and a
// few MB of memory.
//
//   tools/with-browser.sh WHO node tools/region-bench-chrome.js --dumps DIR --snaps DIR --progs a,b --variants x,y
//        [--rounds 5] [--max 150000000] [--warmup 60000000] [--settle 1500] [--reps 3] [--js-flags "..."] [--out FILE]
//
//   tools/with-browser.sh WHO node tools/region-bench-chrome.js --probe-memories [--probe-limit 400] [--out FILE]
//        how many WebAssembly memories of each kind one page can have at once (each is a reservation of address
//        space in the browser, whatever it holds), what the engine says when there is no room for another, and
//        what a load costs in the first and in the last one made (ns per load of a small loop).
//
// DIR/PROG-VARIANT is a dump directory (RV_JIT_DUMP), SNAPS/PROG.bin the snapshot every variant of PROG starts
// from. Every (program, variant) of a round runs in a Worker of its own, the variants of a program one after
// another (interleaved: a round is one pass over all of them), in a Chrome started once with an empty profile
// and its sound off. Prints one JSON line per run (and appends it to --out), then a table of minimums and
// medians over the rounds.
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");

if (process.env.RV_BROWSER != "1") {
  console.error("run this under tools/with-browser.sh (one test browser at a time)");
  process.exit(2);
}
const argv = process.argv.slice(2);
const opt = (name, dflt) => (argv.includes("--" + name) ? argv[argv.indexOf("--" + name) + 1] : dflt);
const dumps = path.resolve(opt("dumps", "."));
const snaps = path.resolve(opt("snaps", "."));
const progs = opt("progs", "coremark").split(",");
const variants = opt("variants", "today").split(",");
const rounds = Number(opt("rounds", 5));
const runOpts = { maxInsns: Number(opt("max", 150e6)), warmup: Number(opt("warmup", 60e6)), settle: Number(opt("settle", 1500)), reps: Number(opt("reps", 3)) };
const jsFlags = opt("js-flags", "");
const outFile = opt("out", "");
const CHROME = process.env.CHROME || path.join(__dirname,
  "chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");

const PAGE_HTML = `<!doctype html><meta charset=utf-8><title>region bench</title><script>
window.runOne = (prog, variant, opts) => new Promise((resolve) => {
  const w = new Worker("/worker.js");
  w.onmessage = (e) => { w.terminate(); resolve(JSON.stringify(e.data)); };
  w.onerror = (e) => { w.terminate(); resolve(JSON.stringify({ error: String(e.message || e) })); };
  w.postMessage({ prog, variant, opts });
});
window.isolated = () => self.crossOriginIsolated;
window.installProbe = (prog) => new Promise((resolve) => {
  const w = new Worker("/install.js");
  w.onmessage = (e) => { w.terminate(); resolve(JSON.stringify(e.data)); };
  w.onerror = (e) => { w.terminate(); resolve(JSON.stringify({ prog, error: String(e.message || e) })); };
  w.postMessage({ prog });
});
window.probe = (kind, limit) => new Promise((resolve) => {
  const w = new Worker("/probe.js");
  w.onmessage = (e) => { w.terminate(); resolve(JSON.stringify(e.data)); };
  w.onerror = (e) => { w.terminate(); resolve(JSON.stringify({ kind, error: String(e.message || e) })); };
  w.postMessage({ kind, limit });
});
</script>`;
const INSTALL_JS = `importScripts("/core.js");
onmessage = async (e) => {
  const { prog } = e.data;
  try {
    const dir = "/dump/" + prog + "-today/";
    const get = async (list) => { const out = []; for (const name of list) out.push({ name, wasm: new Uint8Array(await (await fetch(dir + name)).arrayBuffer()) }); return out; };
    const regions = await get(await (await fetch(dir + "files.json")).json());
    const batches = await get(await (await fetch(dir + "batches.json")).json());
    const r = installProbe({ regions, batches });
    r.prog = prog;
    postMessage(r);
  } catch (err) {
    postMessage({ prog, error: String(err && err.stack || err) });
  }
};`;
// The probe's Worker. The module: (func (export "sum") (param i32) (result i32)): n loads of i32 at (i * 64) & 0xffc0, summed;
// its memory is imported (32-bit shared with a maximum, or 64-bit shared), so one instance per memory tested.
const PROBE_JS = `
const leb = (n) => { const o = []; do { let b = n & 0x7f; n >>>= 7; if (n) b |= 0x80; o.push(b); } while (n); return o; };
const str = (s) => [s.length, ...Array.from(s, (c) => c.charCodeAt(0))];
const section = (id, body) => [id, ...leb(body.length), ...body];
function sumModule(is64, maxPages) {
  const type = section(1, [1, 0x60, 1, 0x7f, 1, 0x7f]);
  const imp = section(2, [1, ...str("env"), ...str("m"), 0x02, is64 ? 0x07 : 0x03, 1, ...leb(maxPages)]);
  const func = section(3, [1, 0]);
  const exp = section(7, [1, ...str("sum"), 0x00, 0]);
  // locals: i (i32), acc (i32)
  const addr = is64 ? [0x20, 1, 0x41, 6, 0x74, 0x41, ...leb(0xffc0), 0x71, 0xad] : [0x20, 1, 0x41, 6, 0x74, 0x41, ...leb(0xffc0), 0x71];
  const body = [1, 2, 0x7f,
    0x03, 0x40,                                   // loop
      ...addr, 0x28, 2, 0,                        //   i32.load (i * 64) & 0xffc0
      0x20, 2, 0x6a, 0x21, 2,                     //   acc += it
      0x20, 1, 0x41, 1, 0x6a, 0x22, 1,            //   i = i + 1 (tee)
      0x20, 0, 0x49, 0x0d, 0,                     //   br_if i <u n
    0x0b,
    0x20, 2, 0x0b];
  const code = section(10, [1, ...leb(body.length), ...body]);
  return new WebAssembly.Module(new Uint8Array([0, 0x61, 0x73, 0x6d, 1, 0, 0, 0, ...type, ...imp, ...func, ...exp, ...code]));
}
function make(kind) {
  switch (kind) {
    case "m32-shared-4g": return new WebAssembly.Memory({ initial: 1, maximum: 65535, shared: true });
    case "m32-shared-256m": return new WebAssembly.Memory({ initial: 1, maximum: 4096, shared: true });
    case "m32-plain-4g": return new WebAssembly.Memory({ initial: 1, maximum: 65535 });
    case "m64-shared-16g": return new WebAssembly.Memory({ initial: 1n, maximum: 262144n, shared: true, address: "i64" });
    case "m64-shared-1g": return new WebAssembly.Memory({ initial: 1n, maximum: 16384n, shared: true, address: "i64" });
  }
  throw new Error("kind?");
}
function timeLoads(kind, memory) {
  const is64 = kind.startsWith("m64");
  const max = { "m32-shared-4g": 65535, "m32-shared-256m": 4096, "m32-plain-4g": 65535, "m64-shared-16g": 262144, "m64-shared-1g": 16384 }[kind];
  const inst = new WebAssembly.Instance(sumModule(is64, max), { env: { m: memory } });
  const n = 50e6;
  inst.exports.sum(n); inst.exports.sum(n);       // (tier-up)
  let best = Infinity;
  for (let k = 0; k < 5; k++) { const t = performance.now(); inst.exports.sum(n); best = Math.min(best, performance.now() - t); }
  return +(best * 1e6 / n).toFixed(3);
}
onmessage = (e) => {
  const { kind, limit } = e.data;
  const mems = [];
  let err = null, first = null, last = null, lastErr = null;
  const t0 = performance.now();
  try { for (let i = 0; i < limit; i++) mems.push(make(kind)); } catch (x) { err = String(x); }
  const ms = performance.now() - t0;
  try { first = timeLoads(kind, mems[0]); last = timeLoads(kind, mems[mems.length - 1]); } catch (x) { lastErr = String(x); }
  // Can the last one be grown, and by how much at once (64 MiB)?
  let grew = null;
  try { grew = String(mems[mems.length - 1].grow(kind.startsWith("m64") ? 1024n : 1024)); } catch (x) { grew = "throws: " + String(x); }
  postMessage({ kind, limit, count: mems.length, stopped: err, ms: Math.round(ms), ns_per_load_first: first, ns_per_load_last: last, load_error: lastErr, grow_64m_last: grew });
};`;
const WORKER_JS = `importScripts("/core.js");
onmessage = async (e) => {
  const { prog, variant, opts } = e.data;
  try {
    const dir = "/dump/" + prog + "-" + variant + "/";
    const list = await (await fetch(dir + "files.json")).json();
    const layout = await (await fetch(dir + "layout.json")).json();
    const regions = [];
    for (const name of list) {
      const wasm = new Uint8Array(await (await fetch(dir + name)).arrayBuffer());
      const blocks = await (await fetch(dir + name.replace(/\\.wasm$/, ".blocks"))).text();
      regions.push({ name, wasm, blocks });
    }
    const snap = new Uint8Array(await (await fetch("/snap/" + prog + ".bin")).arrayBuffer());
    const r = regionBench({ layout, regions, snap }, opts);
    r.prog = prog; r.variant = variant;
    postMessage(r);
  } catch (err) {
    postMessage({ prog, variant, error: String(err && err.stack || err) });
  }
};`;

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const head = { "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp", "Cache-Control": "no-store" };
  const send = (type, body) => { res.writeHead(200, { ...head, "Content-Type": type }); res.end(body); };
  try {
    if (url === "/") return send("text/html", PAGE_HTML);
    if (url === "/worker.js") return send("text/javascript", WORKER_JS);
    if (url === "/probe.js") return send("text/javascript", PROBE_JS);
    if (url === "/install.js") return send("text/javascript", INSTALL_JS);
    if (url === "/core.js") return send("text/javascript", fs.readFileSync(path.join(__dirname, "region-bench-core.js")));
    let m;
    if ((m = url.match(/^\/dump\/([\w.-]+)\/files\.json$/))) {
      return send("application/json", JSON.stringify(fs.readdirSync(path.join(dumps, m[1])).filter((f) => /^region-[0-9a-f]+\.wasm$/.test(f))));
    }
    if ((m = url.match(/^\/dump\/([\w.-]+)\/batches\.json$/))) {
      return send("application/json", JSON.stringify(fs.readdirSync(path.join(dumps, m[1])).filter((f) => /^batch-[0-9]+\.wasm$/.test(f))));
    }
    if ((m = url.match(/^\/dump\/([\w.-]+)\/([\w.-]+)$/))) return send("application/octet-stream", fs.readFileSync(path.join(dumps, m[1], m[2])));
    if ((m = url.match(/^\/snap\/([\w.-]+)$/))) return send("application/octet-stream", fs.readFileSync(path.join(snaps, m[1])));
  } catch (err) {
    res.writeHead(404, head); res.end(String(err)); return;
  }
  res.writeHead(404, head); res.end("no");
});

function startChrome(profile) {
  const chrome = spawn(CHROME, [
    "--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0",
    "--no-first-run", "--no-default-browser-check", "--mute-audio",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
    ...(jsFlags ? ["--js-flags=" + jsFlags] : []),
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  return new Promise((resolve, reject) => {
    let err = "";
    chrome.stderr.on("data", (data) => {
      err += data;
      const m = err.match(/DevTools listening on (ws:\/\/\S+)/);
      if (m) resolve({ chrome, address: m[1] });
    });
    chrome.on("exit", () => reject(new Error("Chrome exited: " + err.slice(-500))));
  });
}

function connect(address) {
  const ws = new WebSocket(address);
  const waiting = new Map();
  let next = 1;
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && waiting.has(msg.id)) {
      const { resolve, reject } = waiting.get(msg.id);
      waiting.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message)); else resolve(msg.result);
    }
  };
  ws.onclose = () => { for (const { reject } of waiting.values()) reject(new Error("the connection to the browser is gone")); waiting.clear(); };
  return new Promise((resolve, reject) => {
    ws.onerror = () => reject(new Error("cannot connect to Chrome"));
    ws.onopen = () => resolve({
      send(method, params = {}, sessionId) {
        const id = next++;
        ws.send(JSON.stringify({ id, method, params, sessionId }));
        return new Promise((resolve, reject) => waiting.set(id, { resolve, reject }));
      },
      close: () => ws.close(),
    });
  });
}

const median = (a) => { const s = a.slice().sort((x, y) => x - y); return s.length ? (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2 : NaN; };

(async () => {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "rvbench-"));
  let chrome;
  const results = [];
  try {
    const started = await startChrome(profile);
    chrome = started.chrome;
    const cdp = await connect(started.address);
    const version = await cdp.send("Browser.getVersion");
    const { targetId } = await cdp.send("Target.createTarget", { url: `http://127.0.0.1:${port}/` });
    const { sessionId } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
    await cdp.send("Runtime.enable", {}, sessionId);
    const evaluate = async (expression) => {
      const r = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
      if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0, 400));
      return r.result.value;
    };
    for (let i = 0; i < 50 && !(await evaluate("typeof window.runOne === 'function'")); i++) await new Promise((r) => setTimeout(r, 100));
    const isolated = await evaluate("window.isolated()");
    console.error(`${version.product}, V8 ${version.jsVersion}, cross-origin isolated: ${isolated}, js-flags: ${jsFlags || "(none)"}`);
    if (argv.includes("--probe-install")) {
      // What installing a dump's regions costs the engine, step by step (region-bench-core.js: installProbe).
      for (let round = 0; round < rounds; round++) {
        for (const prog of progs) {
          const r = JSON.parse(await evaluate(`window.installProbe(${JSON.stringify(prog)})`));
          r.round = round; r.engine = version.product + " V8 " + version.jsVersion; r.load = os.loadavg()[0].toFixed(1);
          console.log(JSON.stringify(r));
          if (outFile) fs.appendFileSync(outFile, JSON.stringify(r) + "\n");
        }
      }
      cdp.close();
      return;
    }
    if (argv.includes("--probe-memories")) {
      for (const kind of ["m32-shared-4g", "m32-shared-256m", "m32-plain-4g", "m64-shared-16g", "m64-shared-1g"]) {
        const r = JSON.parse(await evaluate(`window.probe(${JSON.stringify(kind)}, ${Number(opt("probe-limit", 400))})`));
        r.engine = version.product + " V8 " + version.jsVersion;
        console.log(JSON.stringify(r));
        if (outFile) fs.appendFileSync(outFile, JSON.stringify(r) + "\n");
      }
      cdp.close();
      return;
    }
    for (let round = 0; round < rounds; round++) {
      for (const prog of progs) {
        for (const variant of variants) {
          const r = JSON.parse(await evaluate(`window.runOne(${JSON.stringify(prog)}, ${JSON.stringify(variant)}, ${JSON.stringify(runOpts)})`));
          r.round = round; r.engine = version.product + " V8 " + version.jsVersion; r.js_flags = jsFlags;
          r.load = os.loadavg()[0].toFixed(1);
          results.push(r);
          const line = JSON.stringify(r);
          console.log(line);
          if (outFile) fs.appendFileSync(outFile, line + "\n");
        }
      }
    }
    cdp.close();
  } finally {
    if (chrome) chrome.kill();
    server.close();
    await new Promise((r) => setTimeout(r, 500));
    fs.rmSync(profile, { recursive: true, force: true });
  }
  // The table: ns per guest instruction, minimum / median over every timed run of every round.
  console.error("\nns per guest instruction, min / median (" + rounds + " rounds x " + runOpts.reps + " timed runs)");
  console.error(["program", ...variants].join("\t"));
  for (const prog of progs) {
    const row = [prog];
    for (const variant of variants) {
      const all = results.filter((r) => r.prog === prog && r.variant === variant && !r.error).flatMap((r) => r.ns_all || []).filter((x) => x !== null);
      const bad = results.find((r) => r.prog === prog && r.variant === variant && r.error);
      row.push(bad ? "ERR" : all.length ? Math.min(...all).toFixed(2) + " / " + median(all).toFixed(2) : "-");
    }
    console.error(row.join("\t"));
  }
})().catch((err) => { console.error(err); process.exit(1); });
