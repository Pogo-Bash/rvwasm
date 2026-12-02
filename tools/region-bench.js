// Run rv's translated regions on a real WebAssembly engine (V8, in node), from a snapshot of the guest's
// state, and time them. This is the performance instrument for the JIT's code generator: the same guest
// state and the same region modules, run by TurboFan (--no-liftoff), by Liftoff (--liftoff-only), or as
// Chrome runs them (the default: Liftoff first, TurboFan when hot).
//
//   node --experimental-wasm-memory64 tools/region-bench.js DUMPDIR SNAPSHOT [max-instructions] [--quiet]
//
// DUMPDIR is where rv wrote its modules (RV_JIT_DUMP=DIR: region-PC.wasm, region-PC.blocks, layout.json),
// SNAPSHOT one of the files RV_JIT_SNAP=DIR wrote (snap-N-PC.bin): the registers and every page of guest
// memory as translated code was about to be entered. The guest's pages are laid out in a memory64 of our
// own, the page table and the dispatcher's map are built as rv builds them (so regions chain to one another
// through the table exactly as in the browser), and the regions run until execution leaves translated code
// (an instruction left to the interpreter, a system call) or the instruction limit is reached. Prints the
// guest instructions run, the time and the time per instruction; with RV_BENCH_JSON=1, one JSON line.
"use strict";
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const quiet = process.argv.includes("--quiet");
// --warmup=N: run N instructions first, then put the snapshot's state back and time a second run: the
// steady state, with every region compiled (and, with dynamic tiering, tiered up) already.
const warmupArg = process.argv.find((a) => a.startsWith("--warmup="));
const warmup = warmupArg ? Number(warmupArg.slice(9)) : 0;
// --settle=MS: after the warm-up, wait that long for V8's background tier-up to finish before timing.
const settleArg = process.argv.find((a) => a.startsWith("--settle="));
const settle = settleArg ? Number(settleArg.slice(9)) : 0;
const [dir, snapPath] = args;
const maxInsns = Number(args[2] || 200e6);
if (!dir || !snapPath) {
  console.error("usage: node --experimental-wasm-memory64 tools/region-bench.js DUMPDIR SNAPSHOT [max-instructions]");
  process.exit(2);
}
const { regionBench } = require("./region-bench-core.js");
const repsArg = process.argv.find((a) => a.startsWith("--reps="));
const layout = JSON.parse(fs.readFileSync(path.join(dir, "layout.json"), "utf8"));
const regions = fs.readdirSync(dir).filter((f) => /^region-[0-9a-f]+\.wasm$/.test(f)).map((f) => ({
  name: f, wasm: fs.readFileSync(path.join(dir, f)), blocks: fs.readFileSync(path.join(dir, f.replace(/\.wasm$/, ".blocks")), "utf8"),
}));
const result = regionBench({ layout, regions, snap: fs.readFileSync(snapPath) }, {
  maxInsns, warmup, settle, reps: repsArg ? Number(repsArg.slice(7)) : 1,
  flags: process.execArgv.filter((a) => a.startsWith("--")).join(" "),
});
result.snapshot = path.basename(snapPath);
if (process.env.RV_BENCH_JSON) console.log(JSON.stringify(result));
else if (!quiet) console.log(`${result.snapshot}: ${result.regions} regions (${result.blocks} blocks, ${result.wire_kib} KiB), compiled in ${result.compile_ms} ms; ` +
  `ran ${result.instructions} guest instructions in ${result.calls} calls (${result.chained} chained jumps, ${result.misses} cache misses), ${result.ms} ms = ${result.ns_per_insn} ns/insn; stopped: ${result.stopped} at ${result.at_pc}`);
else console.log(`${result.ns_per_insn} ns/insn, ${result.instructions} insns, stopped: ${result.stopped}`);
