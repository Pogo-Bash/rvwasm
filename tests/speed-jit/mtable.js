// mtable.js FILE.jsonl [LABEL...] [--max-load 6]: per label, name: minimum over the rounds at or below the load limit (all values).
const fs = require("fs");
const args = process.argv.slice(2);
const maxLoad = args.includes("--max-load") ? Number(args[args.indexOf("--max-load") + 1]) : 6;
const files = args.filter((a, i) => !a.startsWith("--") && args[i - 1] !== "--max-load" && a.endsWith(".jsonl"));
const want = args.filter((a, i) => !a.startsWith("--") && args[i - 1] !== "--max-load" && !a.endsWith(".jsonl"));
const rows = files.flatMap((f) => fs.readFileSync(f, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)));
for (const label of [...new Set(rows.map((r) => r.label))]) {
  if (want.length && !want.includes(label)) continue;
  const all = rows.filter((r) => r.label === label);
  const good = all.filter((r) => Math.max(...r.load) <= maxLoad);
  console.log(`== ${label}: ${good.length} of ${all.length} rounds at load <= ${maxLoad} (loads ${all.map((r) => r.load.join("-")).join(", ")}; boot ${all.map((r) => (r.boot_ms / 1000).toFixed(1)).join(", ")} s) ${all[0].engine} ${all[0].js_flags || ""} ${all[0].query || ""}`);
  const names = [...new Set(good.flatMap((r) => Object.keys(r.values)))];
  for (const n of names) {
    const v = good.flatMap((r) => r.values[n] || []);
    console.log(`  ${n.padEnd(22)} ${String(Math.min(...v)).padStart(8)}   (${v.join(" ")})`);
  }
  const tail = (good[0] || all[0]).tail || [];
  for (const t of tail.filter((l) => /making regions|regions \(/.test(l))) console.log("   " + t.trim().slice(0, 230));
}
