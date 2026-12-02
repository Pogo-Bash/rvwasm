// install-node.js DUMPDIR: tools/region-bench-core.js's installProbe in node.
const fs = require("fs"), path = require("path");
const { installProbe } = require("$HOME/dev/rvwasm-wt/speed-jit/tools/region-bench-core.js");
const dir = process.argv[2];
const read = (re) => fs.readdirSync(dir).filter((f) => re.test(f)).sort().map((f) => ({ name: f, wasm: fs.readFileSync(path.join(dir, f)) }));
const r = installProbe({ regions: read(/^region-[0-9a-f]+\.wasm$/), batches: read(/^batch-[0-9]+\.wasm$/) });
for (const [k, v] of Object.entries(r)) console.log(k.padEnd(15), JSON.stringify(v));
