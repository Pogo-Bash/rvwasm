#!/bin/bash
# nm.sh 'COMMAND': the command in a node-machine of the release dist with /rvbench added.
D=$HOME/dev/rvwasm-wt/release/dist/www
cd $HOME/dev/rvwasm-wt/release && ${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/nm-slot.sh node --experimental-wasm-memory64 tools/node-machine.js --runtime $D --kernel $D/vmlinux-wasm64_nommu.wasm --initramfs $D/initramfs-wasm64_nommu.cpio.gz --initramfs ${SCRATCH:-/tmp}/s4/sys/${EXTRA:-extra.cpio.gz} --timeout ${TIMEOUT:-180000} "$1" 2>&1
