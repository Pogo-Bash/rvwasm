// table.js FILE.jsonl [--median]: program x variant, min (and median) ns per guest instruction over all timed runs; ratio to today.
const fs = require("fs");
const rows = fs.readFileSync(process.argv[2], "utf8").trim().split("\n").map((l) => JSON.parse(l));
const progs = [...new Set(rows.map((r) => r.prog))], variants = [...new Set(rows.map((r) => r.variant))];
const med = (a) => { const s = a.slice().sort((x, y) => x - y); return (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2; };
const cell = {};
for (const p of progs) for (const v of variants) {
  const all = rows.filter((r) => r.prog === p && r.variant === v && !r.error).flatMap((r) => r.ns_all).filter((x) => x !== null);
  cell[p + "/" + v] = all.length ? { min: Math.min(...all), med: med(all), n: all.length } : null;
}
const pad = (s, n) => String(s).padEnd(n);
console.log(pad("program", 10) + variants.map((v) => pad(v, 12)).join(""));
for (const p of progs) {
  console.log(pad(p, 10) + variants.map((v) => { const c = cell[p + "/" + v]; return pad(c ? c.min.toFixed(3) + "/" + c.med.toFixed(2) : "-", 12); }).join(""));
}
console.log("\nspeed-up over today (min / min; median / median)");
console.log(pad("program", 10) + variants.map((v) => pad(v, 12)).join(""));
const geo = {};
for (const p of progs) {
  const t = cell[p + "/today"];
  console.log(pad(p, 10) + variants.map((v) => { const c = cell[p + "/" + v]; if (!c || !t) return pad("-", 12); (geo[v] = geo[v] || []).push([t.min / c.min, t.med / c.med]); return pad((t.min / c.min).toFixed(2) + "/" + (t.med / c.med).toFixed(2), 12); }).join(""));
}
const gm = (a) => Math.exp(a.reduce((s, x) => s + Math.log(x), 0) / a.length);
console.log(pad("geomean", 10) + variants.map((v) => pad(geo[v] ? gm(geo[v].map((x) => x[0])).toFixed(2) + "/" + gm(geo[v].map((x) => x[1])).toFixed(2) : "-", 12)).join(""));
const st = {}; for (const r of rows) if (!r.error) (st[r.prog] = st[r.prog] || new Set()).add(r.state + ":" + r.instructions);
console.log("\nend states per program (1 = every shape ended alike):", Object.entries(st).map(([p, s]) => p + "=" + s.size).join(" "), "| errors:", rows.filter((r) => r.error).length, "| runs:", rows.length, "| load:", [...new Set(rows.map((r) => Math.round(r.load)))].sort((a, b) => a - b).join(","));
