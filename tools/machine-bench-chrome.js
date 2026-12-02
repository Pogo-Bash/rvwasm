#!/usr/bin/env node
// A guest command in the whole machine in the test Chrome, round after round, each round a Chrome started fresh
// with an empty profile: for timings a visitor would see of things too short or too much the machine's own for
// tools/region-bench-chrome.js (program starts, system calls, the dispatcher). After tools/bench-site.js (branch
// jit-bench), which does the same for the JIT's benchmark set.
//
//   tools/with-browser.sh WHO node tools/machine-bench-chrome.js --stage DIR --cmd 'GUEST COMMAND' [options]
//
//   --dist DIR       a release build (default: the release worktree's dist); DIR/www is served, nothing staged
//   --stage DIR      a tree laid over the boot image as a second initramfs archive (rvbench/..., bin/rv, ...)
//   --rv FILE        another build's wasm rv as /bin/rv, and its SHA-256 as rv.sha256 (the page's store of
//                    translations answers only the program with that hash)
//   --cmd 'COMMAND'  typed into the machine's shell once it is up; lines "T name number" and "S name number" of
//                    its output are the result (keep it short: the console takes about 1 KB; put scripts in --stage)
//   --first 'CMD'    a command before that one and before any other program has run (no settling runs either)
//   --rounds N       (default 3)       --label NAME      --out FILE (one JSON line per round, appended)
//   --override /PATH=FILE   serve FILE for that path instead of the dist's (a changed linux-worker.js; several)
//   --query K=V      more page parameters (several)      --js-flags 'F'   V8 flags
//   --trace FILE     V8's --trace-wasm-compilation-times lines of every round, appended to FILE
//   --max-load L     a round starts only when the 1-minute load average is at or below L (default 6; waits up to
//                    --load-wait seconds, default 300, then runs anyway); the load before and after is in the line
//   --timeout MS     for the command (default 600000)
//
// Prints each round's line, then name: minimum over the rounds whose load stayed at or below the limit (all values).
"use strict";
const { spawn, spawnSync } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");

if (process.env.RV_BROWSER != "1") {
  console.error("run this under tools/with-browser.sh (one test browser at a time)");
  process.exit(2);
}
const args = process.argv.slice(2);
const opt = (name, def) => (args.includes(name) ? args[args.indexOf(name) + 1] : def);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const dist = path.resolve(opt("--dist", "$HOME/dev/rvwasm-wt/release/dist"));
const stage = opt("--stage") ? path.resolve(opt("--stage")) : null;
const rv = opt("--rv") ? path.resolve(opt("--rv")) : null;
const cmd = opt("--cmd");
const first = opt("--first", "");
const rounds = Number(opt("--rounds", 3));
const label = opt("--label", "run");
const out = opt("--out", "");
const jsFlags = opt("--js-flags", "");
const trace = opt("--trace", "");
const maxLoad = Number(opt("--max-load", 6));
const loadWait = Number(opt("--load-wait", 300));
const timeout = Number(opt("--timeout", 600000));
const queries = args.flatMap((a, k) => (a === "--query" ? [args[k + 1]] : []));
const overrides = new Map(args.flatMap((a, k) => (a === "--override" ? [[args[k + 1].split("=")[0], path.resolve(args[k + 1].split("=").slice(1).join("="))]] : [])));
const CHROME = process.env.CHROME || "${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/chrome/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing";
if (!cmd) { console.error("--cmd is needed"); process.exit(2); }

// The boot image: the dist's, then the stage (and the other rv) as a second archive whose files win.
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "rvbench-machine-"));
function initramfs() {
  const base = fs.readFileSync(path.join(dist, "www/initramfs-wasm64_nommu.cpio.gz"));
  const tree = path.join(tmp, "tree");
  fs.mkdirSync(tree);
  if (stage) spawnSync("cp", ["-R", stage + "/.", tree]);
  if (rv) { fs.mkdirSync(path.join(tree, "bin"), { recursive: true }); fs.copyFileSync(rv, path.join(tree, "bin/rv")); fs.chmodSync(path.join(tree, "bin/rv"), 0o755); }
  const packed = spawnSync("sh", ["-c", `cd '${tree}' && find . -mindepth 1 | sort | cpio -o --format newc -R 0:0 2> /dev/null | gzip -1`], { maxBuffer: 1 << 30 });
  if (packed.status || !packed.stdout.length) throw new Error("cpio failed");
  return Buffer.concat([base, packed.stdout]);
}
const types = { ".js": "text/javascript", ".html": "text/html", ".css": "text/css", ".wasm": "application/wasm", ".json": "application/json", ".svg": "image/svg+xml", ".txt": "text/plain" };
function serve(image) {
  const www = path.join(dist, "www");
  const server = http.createServer((req, res) => {
    const p = decodeURIComponent(req.url.split("?")[0]);
    const headers = { "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp", "Cross-Origin-Resource-Policy": "same-origin", "Cache-Control": "no-store" };
    let body;
    if (p === "/initramfs-wasm64_nommu.cpio.gz") body = image;
    else if (overrides.has(p)) body = fs.readFileSync(overrides.get(p));
    else if (p === "/rv.sha256" && rv) body = Buffer.from(crypto.createHash("sha256").update(fs.readFileSync(rv)).digest("hex") + "\n");
    else {
      const f = path.join(p.startsWith("/disk/") ? path.join(dist, "disk") : www, p.startsWith("/disk/") ? p.slice(6) : p === "/" ? "dev.html" : p);
      if (!f.startsWith(dist) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404, headers); res.end(); return; }
      body = fs.readFileSync(f);
    }
    const m = (req.headers.range || "").match(/bytes=(\d+)-(\d*)/);
    const type = p.endsWith(".gz") ? "application/gzip" : types[path.extname(p)] || "application/octet-stream";
    if (m) {
      const a = +m[1], b = m[2] ? +m[2] : body.length - 1;
      res.writeHead(206, { ...headers, "Content-Type": type, "Content-Range": `bytes ${a}-${b}/${body.length}`, "Content-Length": b - a + 1 });
      res.end(body.subarray(a, b + 1));
    } else {
      res.writeHead(200, { ...headers, "Content-Type": type, "Content-Length": body.length });
      res.end(body);
    }
  });
  return new Promise((r) => server.listen(0, "127.0.0.1", () => r(server)));
}

function startChrome(profile) {
  const flags = [trace ? "--trace-wasm-compilation-times" : "", jsFlags].filter(Boolean).join(" ");
  const chrome = spawn(CHROME, ["--headless=new", "--user-data-dir=" + profile, "--remote-debugging-port=0", "--no-first-run",
    "--no-default-browser-check", "--mute-audio", ...(trace ? ["--enable-logging=stderr", "--v=0"] : []), "--window-size=1100,1500",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
    ...(flags ? ["--js-flags=" + flags] : []), "about:blank"], { stdio: ["ignore", "pipe", "pipe"] });
  const sink = trace ? fs.createWriteStream(trace, { flags: "a" }) : null;
  if (sink) chrome.stdout.on("data", (d) => sink.write(d)); else chrome.stdout.resume();
  return new Promise((resolve, reject) => {
    let err = "";
    chrome.stderr.on("data", (d) => { if (sink) sink.write(d); err += d; const m = err.match(/DevTools listening on (ws:\/\/\S+)/); if (m) resolve({ chrome, address: m[1] }); err = err.slice(-4000); });
    chrome.on("exit", () => reject(new Error("Chrome exited: " + err)));
  });
}
function connect(address) {
  const ws = new WebSocket(address);
  const waiting = new Map();
  const c = { onEvent: null };
  let next = 1;
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.method == "Page.javascriptDialogOpening") ws.send(JSON.stringify({ id: next++, method: "Page.handleJavaScriptDialog", params: { accept: true }, sessionId: msg.sessionId }));
    if (!msg.id && c.onEvent) c.onEvent(msg);
    if (msg.id && waiting.has(msg.id)) {
      const { resolve, reject } = waiting.get(msg.id);
      waiting.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    }
  };
  ws.onclose = () => { for (const { reject } of waiting.values()) reject(new Error("the connection to the browser is gone (did the computer sleep?)")); waiting.clear(); };
  return new Promise((resolve, reject) => {
    ws.onerror = () => reject(new Error("cannot connect to Chrome"));
    ws.onopen = () => resolve(Object.assign(c, {
      send(method, params = {}, sessionId) { const id = next++; ws.send(JSON.stringify({ id, method, params, sessionId })); return new Promise((res, rej) => waiting.set(id, { resolve: res, reject: rej })); },
      close: () => ws.close(),
    }));
  });
}
const parse = (text) => {
  const r = {};
  for (const line of text.split("\n")) {
    const m = line.trim().match(/^[TS] (\S+) (-?[0-9.]+)\s*$/);
    if (m) (r[m[1]] = r[m[1]] || []).push(Number(m[2]));
  }
  return r;
};

async function round(i, base) {
  // Not into a burst of somebody else's work: wait for the load to be low.
  let waited = 0;
  while (os.loadavg()[0] > maxLoad && waited < loadWait) { await sleep(5000); waited += 5; }
  const load0 = os.loadavg()[0];
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "rvbench-"));
  if (trace) fs.appendFileSync(trace, `\n=== ${label} round ${i}\n`);
  const { chrome, address } = await startChrome(profile);
  try {
    const cdp = await connect(address);
    const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
    const evaluate = async (expression) => {
      const r = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
      return r.result.value;
    };
    cdp.onEvent = (msg) => {
      if (msg.method == "Inspector.targetCrashed" || msg.method == "Target.targetCrashed") { console.error("the page crashed"); chrome.kill(); process.exit(3); }
    };
    await cdp.send("Page.enable", {}, sessionId);
    await cdp.send("Inspector.enable", {}, sessionId).catch(() => {});
    const started = Date.now();
    const query = ["warm=0", "dl=0"].concat(queries);
    await cdp.send("Page.navigate", { url: base + "/dev.html?" + query.join("&") }, sessionId);
    for (let k = 0; k < 300 && !await evaluate("typeof linuxReady != 'undefined'").catch(() => false); k++) await sleep(200);
    await evaluate("linuxReady");
    const boot_ms = Date.now() - started;
    const run = async (c) => evaluate(`(async () => (await linuxRun(${JSON.stringify(c)}, ${timeout})).out)()`);
    let firstOut = "";
    if (first) firstOut = await run(first);
    else {
      // Settle as bench-site.js does: until starting a trivial program is quick three times in a row.
      for (let k = 0, quick = 0; k < 60 && quick < 3; k++) {
        const t = await evaluate(`(async () => { const t0 = performance.now(); await linuxRun('/bin/busybox true', 60000); return performance.now() - t0; })()`);
        quick = t < 250 ? quick + 1 : 0;
        if (quick < 3) await sleep(1000);
      }
    }
    const text = await run(cmd);
    if (trace) await sleep(1500);
    const version = (await cdp.send("Browser.getVersion"));
    cdp.close();
    const values = parse(firstOut.split("\n").map((l) => l.replace(/^([TS]) /, "$1 first-")).join("\n") + "\n" + text);
    if (!Object.keys(values).length) console.error(`[${label} round ${i}] no result lines: ${text.slice(-400)}`);
    return { label, round: i, load: [+load0.toFixed(1), +os.loadavg()[0].toFixed(1)], waited, boot_ms, engine: version.product + " V8 " + version.jsVersion, js_flags: jsFlags, query: queries.join("&"), values, tail: text.split("\n").filter((l) => /^(V |rv: |== )/.test(l.trim())).slice(-40) };
  } finally {
    chrome.kill();
    await sleep(1000);
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
  }
}

(async () => {
  const server = await serve(initramfs());
  const base = "http://localhost:" + server.address().port;
  const lines = [];
  try {
    for (let i = 1; i <= rounds; i++) {
      const r = await round(i, base);
      lines.push(r);
      const line = JSON.stringify(r);
      if (out) fs.appendFileSync(out, line + "\n");
      console.log(line);
    }
  } finally {
    server.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  const good = lines.filter((r) => Math.max(...r.load) <= maxLoad);
  console.error(`\n${label}: ${good.length} of ${lines.length} rounds at load <= ${maxLoad} (loads ${lines.map((r) => r.load.join("-")).join(", ")}); minimum (all values of those rounds)`);
  const names = [...new Set(good.flatMap((r) => Object.keys(r.values)))];
  for (const n of names) {
    const all = good.flatMap((r) => r.values[n] || []);
    console.error(`  ${n}: ${Math.min(...all)}  (${all.join(" ")})`);
  }
})().catch((e) => { console.error(e); fs.rmSync(tmp, { recursive: true, force: true }); process.exit(1); });
