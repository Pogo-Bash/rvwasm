// wasm-names.js FILE [name...]: function indices by name from the name section; code body sizes for the named ones.
const fs = require("fs");
const b = fs.readFileSync(process.argv[2]);
let p = 8;
const leb = () => { let r = 0, s = 0, x; do { x = b[p++]; r += (x & 0x7f) * 2 ** s; s += 7; } while (x & 0x80); return r; };
let nimports = 0, names = new Map(), sizes = [];
while (p < b.length) {
  const id = b[p++], len = leb(), end = p + len;
  if (id === 2) { const n = leb(); for (let i = 0; i < n; i++) { let l = leb(); p += l; l = leb(); p += l; const kind = b[p++]; if (kind === 0) { leb(); nimports++; } else if (kind === 1) { p++; const f = leb(); leb(); if (f & 1) leb(); } else if (kind === 2) { const f = leb(); leb(); if (f & 1) leb(); } else if (kind === 3) { p += 2; } else if (kind === 4) { p++; leb(); } } }
  else if (id === 10) { const n = leb(); for (let i = 0; i < n; i++) { const l = leb(); sizes.push(l); p += l; } }
  else if (id === 0) { const l = leb(); const nm = b.toString("latin1", p, p + l); p += l; if (nm === "name") { while (p < end) { const sid = b[p++], sl = leb(), send = p + sl; if (sid === 1) { const n = leb(); for (let i = 0; i < n; i++) { const idx = leb(), l2 = leb(); names.set(b.toString("latin1", p, p + l2), idx); p += l2; } } p = send; } } }
  p = end;
}
console.log(`${process.argv[2].split("/").pop()}: ${nimports} imported functions, ${sizes.length} defined, ${names.size} names`);
for (const n of process.argv.slice(3)) { const i = names.get(n); console.log(`  ${n}: ${i === undefined ? "no such function (inlined away?)" : "#" + i + ", body " + sizes[i - nimports] + " bytes"}`); }
