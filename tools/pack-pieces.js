#!/usr/bin/env node
// Brotli-pack the disk pieces (speed card S1). Each distinct piece of a dist's disks becomes OUT/<sha256>.br.bin: the
// piece compressed with brotli quality 11, window 4 MiB (lgwin 22; the decoder in every browser handles it). tools/r2-publish.py
// --pack uploads them with "Content-Encoding: br", so the browser unpacks them in its network stack and the page's code
// (tools/www/disk-worker.js) sees the piece itself. Pieces that do not shrink to 90% are not packed (the page fetches
// those whole; the manifest's `packed` says which).
//
//   node tools/pack-pieces.js DIST OUT [--jobs N] [--cache DIR] [--disk NAME ...] [--level Q] [--only HASHFILE]
//
// Pieces are read from DIST/disk/NAME/<number> (tools/split-disk.py's files), or, where a dist keeps only the manifest,
// from DIR/<sha256>.bin (--cache: a directory of whole pieces named by hash, e.g. the site cache). Every packed file
// is unpacked again and its sha256 compared with its name before it is kept, so a packed object cannot be the wrong
// piece. Existing OUT files are kept (run it again to resume). OUT/packed.json: {hash: packed size, 0 if not packed}.
// Quality 11 takes about 2 s a piece; --jobs defaults to 4 (nice it on a laptop).
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const crypto = require("node:crypto");
const { Worker, isMainThread, parentPort, workerData } = require("node:worker_threads");

const RATIO = 0.9;
const sha = (b) => crypto.createHash("sha256").update(b).digest("hex");
const pack = (raw, level) => zlib.brotliCompressSync(raw, { params: {
  [zlib.constants.BROTLI_PARAM_QUALITY]: level, [zlib.constants.BROTLI_PARAM_LGWIN]: 22,
  [zlib.constants.BROTLI_PARAM_SIZE_HINT]: raw.length } });

if (!isMainThread) {
  // one job: { hash, source, out, level } -> { hash, packed }
  parentPort.on("message", (job) => {
    let packed = 0;
    try {
      const raw = fs.readFileSync(job.source);
      if (sha(raw) != job.hash) {
        throw new Error(job.source + " is not the piece " + job.hash);
      }
      const small = pack(raw, job.level);
      if (small.length <= raw.length * RATIO) {
        if (sha(zlib.brotliDecompressSync(small)) != job.hash) {
          throw new Error("unpacking " + job.hash + " did not give the piece back");
        }
        fs.writeFileSync(job.out + ".part", small);
        fs.renameSync(job.out + ".part", job.out);
        packed = small.length;
      }
      parentPort.postMessage({ hash: job.hash, packed, raw: raw.length });
    } catch (error) {
      parentPort.postMessage({ hash: job.hash, error: error.message });
    }
  });
  return;
}

const main = () => {
  const args = process.argv.slice(2);
  const rest = [];
  const disks = [];
  let jobs = 4, cache = "", level = 11, partial = false, only = null;
  for (let i = 0; i < args.length; i++) {
    if (args[i] == "--jobs") jobs = Number(args[++i]);
    else if (args[i] == "--cache") cache = args[++i];
    else if (args[i] == "--disk") disks.push(args[++i]);
    else if (args[i] == "--partial") partial = true;
    else if (args[i] == "--only") only = new Set(fs.readFileSync(args[++i], "utf8").split(/\s+/).filter(Boolean));   // (a file of hashes: only those)
    else if (args[i] == "--level") level = Number(args[++i]);
    else rest.push(args[i]);
  }
  if (rest.length != 2) {
    console.error("usage: node tools/pack-pieces.js DIST OUT [--jobs N] [--cache DIR] [--disk NAME ...] [--level Q] [--only HASHFILE]");
    process.exit(2);
  }
  const [dist, out] = rest;
  fs.mkdirSync(out, { recursive: true });
  const root = path.join(dist, "disk");
  const names = disks.length ? disks : fs.readdirSync(root).filter((n) => fs.existsSync(path.join(root, n, "manifest.json")));
  const todo = new Map();      // hash -> source file
  for (const name of names) {
    const manifest = JSON.parse(fs.readFileSync(path.join(root, name, "manifest.json")));
    if (!Array.isArray(manifest.hashes)) {
      console.error("pack-pieces: " + name + ": the manifest has no hashes (run tools/r2-publish.py first)");
      process.exit(1);
    }
    manifest.hashes.forEach((hash, i) => {
      if (!hash || todo.has(hash) || (only && !only.has(hash))) return;
      const own = path.join(root, name, String(i).padStart(6, "0"));
      const cached = cache ? path.join(cache, hash + ".bin") : "";
      if (fs.existsSync(own)) todo.set(hash, own);
      else if (cached && fs.existsSync(cached)) todo.set(hash, cached);
      else todo.set(hash, "");
    });
  }
  const missing = [...todo].filter(([, s]) => !s).length;
  if (missing && partial) {
    console.log("pack-pieces: " + missing + " pieces are not here: left out (--partial)");
    for (const [hash, source] of [...todo]) if (!source) todo.delete(hash);
  } else if (missing) {
    console.error("pack-pieces: " + missing + " pieces are in neither the dist nor --cache");
    process.exit(1);
  }
  const table = path.join(out, "packed.json");
  const result = fs.existsSync(table) ? JSON.parse(fs.readFileSync(table)) : {};
  const queue = [];
  for (const [hash, source] of todo) {
    const file = path.join(out, hash + ".br.bin");
    if (fs.existsSync(file)) result[hash] = fs.statSync(file).size;
    else if (result[hash] === 0) continue;           // (found not to shrink, earlier)
    else queue.push({ hash, source, out: file, level });
  }
  console.log("pack-pieces: " + todo.size + " distinct pieces, " + queue.length + " to pack (level " + level + ", " + jobs + " at a time)");
  const started = Date.now();
  let done = 0, failed = 0;
  const finish = () => {
    fs.writeFileSync(table + ".part", JSON.stringify(result));
    fs.renameSync(table + ".part", table);
    let raw = 0, small = 0, n = 0;
    for (const hash of todo.keys()) {
      if (result[hash]) { n++; small += result[hash]; }
    }
    console.log("pack-pieces: " + n + " packed of " + todo.size + ", " + (small / 1048576).toFixed(1) + " MiB packed; " +
                failed + " failed; " + ((Date.now() - started) / 1000).toFixed(0) + " s");
    process.exit(failed ? 1 : 0);
  };
  if (!queue.length) return finish();
  let next = 0, running = 0;
  for (let k = 0; k < Math.min(jobs, queue.length); k++) {
    const worker = new Worker(__filename);
    const feed = () => {
      if (next < queue.length) worker.postMessage(queue[next++]);
      else { worker.terminate(); if (--running == 0) finish(); }
    };
    running++;
    worker.on("message", (m) => {
      if (m.error) { failed++; console.error("pack-pieces: " + m.error); }
      else result[m.hash] = m.packed;
      if (++done % 100 == 0) {
        console.log("pack-pieces: " + done + " / " + queue.length + " (" + ((Date.now() - started) / 1000).toFixed(0) + " s)");
        fs.writeFileSync(table, JSON.stringify(result));
      }
      feed();
    });
    worker.on("error", (e) => { failed++; console.error("pack-pieces: worker: " + e.message); feed(); });
    feed();
  }
};
main();
