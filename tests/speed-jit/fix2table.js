// fix2table.js FILE [maxLoad]: the four configurations side by side; minimum over the rounds whose load stayed at or below the limit.
const fs = require("fs");
const max = Number(process.argv[3] || 6);
const rows = fs.readFileSync(process.argv[2], "utf8").trim().split("\n").map((l) => JSON.parse(l));
const labels = ["built-default", "patched-default", "built-min2", "patched-min2"];
const used = (l) => rows.filter((r) => r.label === l && Math.max(...r.load) <= max);
console.log("rounds (load start-end):", labels.map((l) => l + ": " + rows.filter((r) => r.label === l).map((r) => r.load.join("-")).join(", ")).join(" | "));
console.log("rounds used at load <= " + max + ":", labels.map((l) => used(l).length).join(", "));
const names = [...new Set(rows.flatMap((r) => Object.keys(r.values)))];
for (const n of names) console.log(n.padEnd(15), labels.map((l) => { const v = used(l).flatMap((r) => r.values[n] || []); return (v.length ? String(Math.min(...v)) : "-").padEnd(8) + ("(" + v.join(" ") + ")").padEnd(22); }).join(""));
