#!/usr/bin/env node
// tools/www/disk-worker.js's own SHA-256 (the blocking path checks a piece against the manifest's hash with it) against
// node's crypto, for every length around the block edges and for whole pieces; and its speed (MB/s, this machine's, not the
// slowed one's). No browser.   node tests/disk-worker-sha.js
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");
const sandbox = { name: "", location: new URL("https://site.test/disk-worker.js"), postMessage() {}, console, setTimeout, clearTimeout, TextEncoder, TextDecoder, Atomics, SharedArrayBuffer, WebAssembly, performance, URL, Date, Math };
sandbox.self = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tools/www/disk-worker.js"), "utf8"), sandbox);
const sha = vm.runInContext("sha256_hex", sandbox);
const node = (b) => crypto.createHash("sha256").update(b).digest("hex");
let bad = 0, n = 0;
for (let length = 0; length <= 300; length++) {
  const b = crypto.randomBytes(length);
  n++;
  if (sha(b) != node(b)) { bad++; console.log("FAIL length " + length); }
}
for (const length of [1048576, 1048575, 1048576 - 55, 1048576 - 56, 1048576 - 64, 4096, 123457]) {
  const b = crypto.randomBytes(length);
  n++;
  if (sha(b) != node(b)) { bad++; console.log("FAIL length " + length); }
}
const piece = crypto.randomBytes(1048576);
sha(piece);
const t = process.hrtime.bigint();
for (let i = 0; i < 20; i++) sha(piece);
const ms = Number(process.hrtime.bigint() - t) / 1e6 / 20;
const t2 = process.hrtime.bigint();
for (let i = 0; i < 20; i++) node(piece);
const ms2 = Number(process.hrtime.bigint() - t2) / 1e6 / 20;
console.log((bad ? "FAIL " : "ok   ") + n + " lengths compared; JS " + ms.toFixed(2) + " ms per 1 MiB piece (" + (1048576 / ms / 1000).toFixed(0) + " MB/s), node's native " + ms2.toFixed(2) + " ms");
process.exit(bad ? 1 : 0);
