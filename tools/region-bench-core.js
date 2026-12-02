// The engine-independent part of tools/region-bench.js: rv's translated regions run on a real WebAssembly
// engine from a snapshot of the guest's state, and timed. Used from node (tools/region-bench.js) and from a
// Worker of a browser page (tools/region-bench-chrome.js), so that node's V8 and Chrome's can be compared on
// the same modules and the same guest state.
//
//   regionBench({ layout, regions: [{ name, wasm, blocks }], snap }, { maxInsns, warmup, settle, flags })
//
// layout is the dump's layout.json (parsed), regions its region-PC.wasm files with their .blocks text, snap
// one snap-N-PC.bin. The guest's pages are laid out as the shape the modules were made for wants them
// (layout.flat, layout.flatmem; rv/jit.c: RV_JIT_FLAT, RV_JIT_FLATMEM):
//
//   (today)      in our memory64, each page at GUEST_BASE + its address, found through the page table;
//   flatmem      the same place, the modules add the constant themselves and look at no table;
//   l64, l64g    the same place, the distance read from cpu->map at each region call (l64g: and compared
//                with cpu->npages, which is the end of the guest's memory less 8 here);
//   pb, pbh      the same place at the constant distance, behind a look at a byte per page (cpu->map is that
//                table here): the checked linear path MMU-P4 measured;
//   m64[x]       in a memory64 of the guest's own, a page at its address;
//   m32*[x]      in a 32-bit memory of the guest's own, a page at its address.
//
// The dispatcher's map is built as rv builds it, so regions chain to one another through the table exactly
// as in the browser. Returns what region-bench.js prints.
"use strict";

function regionBench(input, opts) {
  const layout = input.layout;
  const F = layout;
  const PAGE = 4096n;
  const now = () => performance.now();
  const maxInsns = opts.maxInsns || 200e6;
  const warmup = opts.warmup || 0;
  const settle = opts.settle || 0;
  const flat = layout.flat || "";
  const flatConst = layout.flatmem ? BigInt(layout.flatmem) : 0n;
  const own = /^m(32|64)/.test(flat);          // the guest has a memory of its own
  const own32 = /^m32/.test(flat);

  // The snapshot.
  const snap = input.snap;
  const head = String.fromCharCode.apply(null, snap.subarray(0, 8));
  if (head !== "RVSNAP01") throw new Error("not a snapshot");
  const sv = new DataView(snap.buffer, snap.byteOffset, snap.byteLength);
  let off = 8;
  const u64 = () => { const v = sv.getBigUint64(off, true); off += 8; return v; };
  const u32 = () => { const v = sv.getUint32(off, true); off += 4; return v; };
  const S = {};
  S.pc = u64(); S.insn_count = u64(); S.region_pc = u64();
  S.entry = u32(); S.slot = u32(); S.fcsr = u32(); S.lr_valid = u32();
  S.lr_addr = u64(); S.lr_value = u64();
  S.x = []; for (let i = 0; i < 32; i++) S.x.push(u64());
  S.f = []; for (let i = 0; i < 32; i++) S.f.push(u64());
  S.npages = u64(); S.nmapped = u64();
  const pages = [];
  for (let i = 0n; i < S.nmapped; i++) {
    const page = u64(), flags = u64();
    pages.push({ page, flags, data: snap.subarray(off, off + 4096) });
    off += 4096;
  }

  // Our memory: [cpu struct][page table][jit struct][map][jit_used], then (unless the guest has a memory of
  // its own) the guest's pages, each at GUEST_BASE + its guest address.
  const CPU = 0x10000n;
  const TABLE = 0x20000n;                                    // (npages + 1) * 8 bytes
  const tableBytes = (S.npages + 1n) * 8n;
  const JIT = (TABLE + tableBytes + 0xffffn) & ~0xffffn;     // struct rv_jit stand-in
  let nblocks = 0;
  for (const r of input.regions) nblocks += r.blocks.trim().split("\n").length;
  let mapBits = 12;
  while ((1 << mapBits) < 4 * nblocks && mapBits < 24) mapBits += 2;
  const MAP = JIT + 0x10000n;
  const mapBytes = BigInt((1 << mapBits) + layout.map_probes - 1) * BigInt(layout.entry_size);
  const USED = (MAP + mapBytes + 0xffffn) & ~0xffffn;
  const usedBytes = 1n << BigInt(layout.used_bits);
  // pb, pbh: a byte for every page (may it be read: 1, written: 2, as it stands), and one more that allows nothing.
  const pbMode = /^pb/.test(flat);
  const PB = (USED + usedBytes + 0xffffn) & ~0xffffn;
  let GUEST_BASE = (PB + S.npages + 1n + 0xfffffn) & ~0xfffffn;
  if (flatConst) {
    if (flatConst < GUEST_BASE) throw new Error("RV_JIT_FLATMEM is below what the harness needs: " + GUEST_BASE.toString(16));
    GUEST_BASE = flatConst;
  }
  const guestBytes = S.npages * PAGE + 0x10000n;
  const total = own ? GUEST_BASE : GUEST_BASE + guestBytes;
  const wasmPages = Number((total + 0xffffn) >> 16n);
  // A shared memory64 of `n` pages. ("index" was the option's name in V8 12, which took numbers; "address" is
  // the standard's, and with it the sizes are BigInts.)
  const memory64 = (n) => {
    try {
      return new WebAssembly.Memory({ initial: BigInt(n), maximum: BigInt(n), shared: true, address: "i64" });
    } catch (e) {
      return new WebAssembly.Memory({ initial: n, maximum: n, shared: true, index: "i64" });
    }
  };
  const memory = memory64(wasmPages);
  const dv = new DataView(memory.buffer);
  const mem = new Uint8Array(memory.buffer);
  let gmem = null, gbytes = mem, gbase = Number(GUEST_BASE);
  if (own) {
    const gp = Number((guestBytes + 0xffffn) >> 16n);
    gmem = own32 ? new WebAssembly.Memory({ initial: gp, maximum: 0xffff, shared: true }) : memory64(gp);
    gbytes = new Uint8Array(gmem.buffer);
    gbase = 0;
  }
  const w64 = (a, v) => dv.setBigUint64(Number(a), BigInt.asUintN(64, v), true);
  const r64 = (a) => dv.getBigUint64(Number(a), true);
  const w32 = (a, v) => dv.setUint32(Number(a), Number(v) >>> 0, true);

  function tlbClear() {
    if (F.tlb === undefined) return;
    for (let r = 0; r < 32; r++) {
      w64(CPU + BigInt(F.tlb) + BigInt(24 * r), 0x8000000000000000n);
      w64(CPU + BigInt(F.tlb) + BigInt(24 * r + 8), 0x8000000000000000n);
    }
  }
  function restore() {
    for (const p of pages) {
      gbytes.set(p.data, gbase + Number(p.page * PAGE));
      if (!flat && !flatConst) w64(TABLE + p.page * 8n, GUEST_BASE | p.flags);
      if (pbMode) mem[Number(PB + p.page)] = Number(p.flags & 3n);
    }
    for (let i = 0; i < 32; i++) w64(CPU + BigInt(F.x) + BigInt(8 * i), S.x[i]);
    for (let i = 0; i < 32; i++) w64(CPU + BigInt(F.f) + BigInt(8 * i), S.f[i]);
    w64(CPU + BigInt(F.pc), S.pc);
    w32(CPU + BigInt(F.fcsr), S.fcsr);
    w64(CPU + BigInt(F.lr_addr), S.lr_addr);
    w64(CPU + BigInt(F.lr_value), S.lr_value);
    w32(CPU + BigInt(F.lr_valid), S.lr_valid);
    w64(CPU + BigInt(F.insn_count), 0n);
    w64(CPU + BigInt(F.sig_pending), 0n);
    tlbClear();
  }
  restore();

  // The cpu's constants. With l64/l64g the two the regions read at each call are the distance and the limit.
  if (flat === "l64" || flat === "l64g") {
    w64(CPU + BigInt(F.map), GUEST_BASE);
    w64(CPU + BigInt(F.npages), S.npages * PAGE - 8n);
  } else {
    w64(CPU + BigInt(F.map), pbMode ? PB : TABLE);
    w64(CPU + BigInt(F.npages), S.npages);
  }
  w64(CPU + BigInt(F.jit), JIT);
  w64(CPU + BigInt(F.jit_used), USED);
  w64(CPU + BigInt(F.proc), CPU);      // (reserve_gen is read through it: any memory will do)
  w64(JIT + BigInt(F.jit_map), MAP);
  w32(JIT + BigInt(F.jit_map_bits), mapBits);
  // The map's first entries are kept occupied (jit.c: map_reserve()).
  for (let i = 0; i < layout.map_probes; i++) {
    w64(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_pc), 1n);
    w32(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_slot), 0xffffffff);
  }

  const MULT = BigInt("0x" + layout.hash_multiplier);
  const hashPc = (pc) => Number((BigInt.asUintN(64, (pc >> 1n) * MULT)) >> BigInt(64 - mapBits));

  // Helpers the regions import (jit.c: helpers[]).
  const s64 = (v) => BigInt.asIntN(64, v), U = (v) => BigInt.asUintN(64, v);
  const s32 = (v) => BigInt.asIntN(32, v), u32v = (v) => BigInt.asUintN(32, v);
  const sext32 = (v) => U(BigInt.asIntN(32, v));
  let fpCalls = 0;
  const helpers = {
    rv_op_mulh: (a, b) => U((s64(a) * s64(b)) >> 64n),
    rv_op_mulhsu: (a, b) => U((s64(a) * U(b)) >> 64n),
    rv_op_mulhu: (a, b) => U((U(a) * U(b)) >> 64n),
    rv_op_div: (a, b) => { a = s64(a); b = s64(b); if (b === 0n) return U(-1n); if (a === -(1n << 63n) && b === -1n) return U(a); return U(a / b); },
    rv_op_divu: (a, b) => { a = U(a); b = U(b); return b === 0n ? U(-1n) : a / b; },
    rv_op_rem: (a, b) => { a = s64(a); b = s64(b); if (b === 0n) return U(a); if (a === -(1n << 63n) && b === -1n) return 0n; return U(a % b); },
    rv_op_remu: (a, b) => { a = U(a); b = U(b); return b === 0n ? a : a % b; },
    rv_op_divw: (a, b) => { a = s32(a); b = s32(b); if (b === 0n) return U(-1n); if (a === -(1n << 31n) && b === -1n) return sext32(a); return sext32(a / b); },
    rv_op_divuw: (a, b) => { a = u32v(a); b = u32v(b); return b === 0n ? U(-1n) : sext32(a / b); },
    rv_op_remw: (a, b) => { a = s32(a); b = s32(b); if (b === 0n) return sext32(a); if (a === -(1n << 31n) && b === -1n) return 0n; return sext32(a % b); },
    rv_op_remuw: (a, b) => { a = u32v(a); b = u32v(b); return sext32(b === 0n ? a : a % b); },
    // The interpreter's floating point: not here. The region is told the instruction failed, and leaves.
    rv_jit_fp: (cpu, insn, a) => { fpCalls++; w32(cpu + BigInt(F.jit_fault), 1); return 0n; },
    rv_jit_csr: (cpu, insn, a) => { fpCalls++; w32(cpu + BigInt(F.jit_fault), 1); return 0n; },
    rv_jit_fused64: (a, b, c) => {      // (not fused: close enough for timing, and the oracle is elsewhere)
      const f = new Float64Array(3); const u = new BigUint64Array(f.buffer);
      u[0] = a; u[1] = b; u[2] = c; f[0] = f[0] * f[1] + f[2]; return u[0];
    },
    rv_jit_reserve: (cpu, addr, how) => 0n,
  };

  // The regions: each module into a table slot, each block into the map.
  const table = new WebAssembly.Table({ initial: 16, element: "anyfunc" });
  const byPc = new Map();
  let wire = 0;
  const t0c = now();
  const regions = input.regions.slice().sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  for (const r of regions) {
    wire += r.wasm.length;
    const module = new WebAssembly.Module(r.wasm);
    const imports = { env: { memory, table }, rv: {} };
    if (gmem) imports.env.gmem = gmem;
    for (const item of WebAssembly.Module.imports(module)) {
      if (item.module === "rv") imports.rv[item.name] = helpers[item.name];
    }
    const instance = new WebAssembly.Instance(module, imports);
    const slot = table.grow(1);
    table.set(slot, instance.exports.r);
    r.blocks.trim().split("\n").forEach((line, index) => {
      const pc = BigInt("0x" + line.split(" ")[0]);
      if (byPc.has(pc)) return;            // (another region has the block too: the first keeps it, as rv's map would)
      byPc.set(pc, { slot, index, fn: instance.exports.r });
      let i = hashPc(pc);
      while (r64(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_pc)) !== 0n) i = (i + 1) & ((1 << mapBits) - 1);
      w64(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_pc), pc);
      w32(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_slot), slot);
      w32(MAP + BigInt(i * F.entry_size) + BigInt(F.entry_index), index);
    });
  }
  const compileMs = now() - t0c;

  // Run.
  const budget = layout.budget;
  let calls = 0, insns = 0n, why = "limit", lastPc = S.pc;
  function run(limit) {
    calls = 0; insns = 0n; why = "limit"; lastPc = S.pc;
    for (;;) {
      const pc = r64(CPU + BigInt(F.pc));
      const e = byPc.get(pc);
      if (!e) { why = "left translated code"; lastPc = pc; break; }
      const before = r64(CPU + BigInt(F.insn_count));
      tlbClear();
      e.fn(CPU, e.index, budget);
      calls++;
      const after = r64(CPU + BigInt(F.insn_count));
      if (after === before) { why = fpCalls ? "an instruction left to the interpreter (floating point by the call)" : "an instruction left to the interpreter"; lastPc = pc; break; }
      insns = after;
      if (insns >= BigInt(limit)) break;
    }
  }
  let warmupMs = 0;
  if (warmup) {
    // (A window shorter than the warm-up is run again from the start until the warm-up is done.)
    const tw = now();
    for (let done = 0; done < warmup;) {
      run(warmup - done);
      if (!insns) break;
      done += Number(insns);
      if (done < warmup) restore();
    }
    warmupMs = now() - tw;
    if (settle) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, settle);
    restore();
  }
  // opts.reps timed runs from the same state (the first is what region-bench.js always printed); all are returned.
  const reps = opts.reps || 1;
  const times = [];
  let ms = 0;
  for (let k = 0; k < reps; k++) {
    if (k) restore();
    const t0 = now();
    run(maxInsns);
    const t = now() - t0;
    times.push(insns ? +(t * 1e6 / Number(insns)).toFixed(3) : null);
    if (!k) ms = t;
  }
  // A sum of the guest's memory and registers after the last run: every shape must end in the same state.
  let sum = 0n;
  for (let i = 0; i < 32; i++) sum = BigInt.asUintN(64, sum * 31n + r64(CPU + BigInt(F.x) + BigInt(8 * i)));
  let msum = 0;
  for (const p of pages) {
    const at = gbase + Number(p.page * PAGE);
    for (let i = 0; i < 4096; i += 8) msum = (Math.imul(msum, 31) + gbytes[at + i] + (gbytes[at + i + 3] << 8)) | 0;
  }
  const chained = F.jit_stat_chained !== undefined ? Number(r64(JIT + BigInt(F.jit_stat_chained))) : -1;
  const misses = F.jit_stat_misses !== undefined ? Number(r64(JIT + BigInt(F.jit_stat_misses))) : -1;
  return {
    flat: flat || (flatConst ? "c64" : "today"), regions: regions.length, blocks: nblocks, wire_kib: Math.round(wire / 1024),
    compile_ms: Math.round(compileMs), instructions: Number(insns), calls, ms: Math.round(ms),
    ns_per_insn: times[0] === null ? null : times[0].toFixed(2), ns_all: times, stopped: why, at_pc: "0x" + lastPc.toString(16),
    warmup_insns: warmup, warmup_ms: Math.round(warmupMs), chained, misses,
    state: sum.toString(16) + ":" + (msum >>> 0).toString(16), npages: Number(S.npages), backed: pages.length,
    flags: opts.flags || "",
  };
}

// What installing a region costs the engine, step by step, as the runtime does it (tools/patch-runtime.py,
// __rv_jit_install): a copy of the bytes, a Module of them, its imports looked over and an object made for them,
// an Instance, a slot more in the table, the function put there. The helpers are a wasm instance's exports, as in
// the machine (not JavaScript functions, which would cost a wrapper each). Microseconds per region, averaged over
// all regions of the dump: first as a process meets them (first), then again in the same engine while the first
// Modules are still alive, as a second process would (again). And the dump's batch modules (batch-N.wasm) the same way.
function installProbe(input) {
  const now = () => performance.now();
  const leb = (n) => { const o = []; do { let b = n & 0x7f; n = Math.floor(n / 128); if (n) b |= 0x80; o.push(b); } while (n); return o; };
  const str = (t) => [t.length, ...Array.from(t, (c) => c.charCodeAt(0))];
  const section = (id, body) => [id, ...leb(body.length), ...body];
  const names = ["rv_op_mulh", "rv_op_mulhsu", "rv_op_mulhu", "rv_op_div", "rv_op_divu", "rv_op_rem", "rv_op_remu", "rv_op_divw", "rv_op_divuw",
    "rv_op_remw", "rv_op_remuw", "rv_jit_fp", "rv_jit_csr", "rv_jit_fused64", "rv_jit_reserve"];
  // (func (param i64 i64) (result i64)) x 11, (func (param i64 i64 i64) (result i64)) x 4, each returning its first argument
  const helperBytes = new Uint8Array([0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
    ...section(1, [2, 0x60, 2, 0x7e, 0x7e, 1, 0x7e, 0x60, 3, 0x7e, 0x7e, 0x7e, 1, 0x7e]),
    ...section(3, [15, ...names.map((_, i) => (i < 11 ? 0 : 1))]),
    ...section(7, [15, ...names.flatMap((nm, i) => [...str(nm), 0x00, i])]),
    ...section(10, [15, ...names.flatMap(() => [4, 0, 0x20, 0, 0x0b])])]);
  const helper = new WebAssembly.Instance(new WebAssembly.Module(helperBytes), {});
  let memory;
  try { memory = new WebAssembly.Memory({ initial: 16n, maximum: 16n, shared: true, address: "i64" }); }
  catch (e) { memory = new WebAssembly.Memory({ initial: 16, maximum: 16, shared: true, index: "i64" }); }
  // The bytes come out of a shared memory in the machine: here too, so that the copy is the same kind of copy.
  const total = input.regions.reduce((a, r) => a + r.wasm.length, 0) + (input.batches || []).reduce((a, r) => a + r.wasm.length, 0);
  const shared = new Uint8Array(new SharedArrayBuffer(total + 16));
  let at = 0;
  const place = (list) => list.map((r) => { shared.set(r.wasm, at); const where = { at, len: r.wasm.length, name: r.name }; at += r.wasm.length; return where; });
  const regions = place(input.regions), batches = place(input.batches || []);
  const keep = [];
  function pass(list, isBatch, table) {
    const t = { n: list.length, bytes: 0, copy: 0, module: 0, imports: 0, instance: 0, grow: 0, set: 0, functions: 0 };
    for (const r of list) {
      let a = now();
      const bytes = shared.slice(r.at, r.at + r.len);
      let b = now(); t.copy += b - a; a = b;
      const module = new WebAssembly.Module(bytes);
      b = now(); t.module += b - a; a = b;
      const imports = { env: { memory, table }, rv: {} };
      for (const item of WebAssembly.Module.imports(module)) if (item.module == "rv") imports.rv[item.name] = helper.exports[item.name];
      b = now(); t.imports += b - a; a = b;
      const instance = new WebAssembly.Instance(module, imports);
      b = now(); t.instance += b - a; a = b;
      const fns = isBatch ? Object.keys(instance.exports).filter((k) => /^[0-9]+$/.test(k)).map((k) => instance.exports[k]) : [instance.exports.r];
      const index = table.grow(fns.length);
      b = now(); t.grow += b - a; a = b;
      fns.forEach((f, i) => table.set(index + i, f));
      b = now(); t.set += b - a;
      t.bytes += r.len; t.functions += fns.length;
      keep.push(module, instance);
    }
    const per = (x) => +(x * 1000 / Math.max(1, t.n)).toFixed(1);
    return { modules: t.n, functions: t.functions, kib: Math.round(t.bytes / 1024), total_ms: +(t.copy + t.module + t.imports + t.instance + t.grow + t.set).toFixed(2),
             us_per_module: { copy: per(t.copy), module: per(t.module), imports: per(t.imports), instance: per(t.instance), grow: per(t.grow), set: per(t.set) } };
  }
  // (A table as long as the emulator's own before any region is in it: about 3000 functions.)
  const newTable = () => new WebAssembly.Table({ initial: input.tableSize || 3000, element: "anyfunc" });
  const first = pass(regions, false, newTable());
  const again = pass(regions, false, newTable());
  const out = { regions_first: first, regions_again: again };
  if (batches.length) {
    out.batches_first = pass(batches, true, newTable());
    out.batches_again = pass(batches, true, newTable());
  }
  return out;
}

if (typeof module !== "undefined" && module.exports) module.exports = { regionBench, installProbe };
