# speed-jit: measurements for card S4 (flat guest memory for rv), 2026-11-10

The write-up is in the vault: Board/speed/jit-flatmem.md. This directory is what produced its numbers. The scripts
are records, not tools: they hold the paths of the session that ran them (a scratch directory on the Mac, the Lima
VM's home); change those to run them again.

- `gen.sh` (in the VM, native rv with RV_JIT_FAKE): one run of each program, every region in every shape
  (RV_JIT_FLAT_ALL), with snapshots. `vm-step.sh`: the unchanged rv makes the same modules for today's shape; the wasm rv.
- `chrome-all.sh`, `chrome-2.sh` (under tools/with-browser.sh): the matrices in Chrome for Testing 154
  (tools/region-bench-chrome.js). `node-matrix.sh`: the same in node 22. `table.js FILE.jsonl`: minimum / median and
  the speed-up over today's shape.
- `sysloop.c`, `guest/*.sh`, `nm.sh`, `nm2.sh`, `nm3.sh`: what a system call, a short program's start and a filled
  store of translations cost, in a node-machine of the release dist (nm2: the branch's rv laid over /bin/rv; nm3:
  with a store in memory). `density.sh`, `apps.sh` (in the VM): instructions per system call, a process's own memory
  against the files' shared pages, regions made, for static programs and Debian's.
- `results/`: one JSON line per run (chrome154-default: mains power, 3 rounds; chrome154-battery-*: on battery,
  ratios only), and the node-machine outputs.

## Stage 0 (the same day, evening): Board/speed/stage0.md
- `tools/machine-bench-chrome.js` (in tools/): a guest command in the whole machine in the test Chrome, a fresh Chrome
  per round, rounds held back while the load is above 6. `chrome-3.sh`, `chrome-4.sh`: what was run with it;
  `mtable.js`, `fix2table.js`: the tables. `guest/short.sh`, `tier.sh`, `fix.sh`, `ab.sh`, `keep.sh`, `cold.sh`,
  `group.sh`: the guest side. `nm4.sh`, `nm5.sh`: the same stage in a node-machine (nm5: another runtime directory).
- `suite.sh` (in the VM): the native rv against its interpreter, and the stack guard's test.
- `runtime-shared-singles.diff`: the runtime change that was measured and not kept.
- `install-node.js`, `wasm-names.js`: the install probe in node; function indices and sizes of a wasm rv by name.
- `results/stage0/`: Chrome's result lines (m-*.jsonl: stock table, builds side by side, tier, runtime comparison),
  the install probe, the trace lines of the dispatcher's functions, node-machine outputs.
