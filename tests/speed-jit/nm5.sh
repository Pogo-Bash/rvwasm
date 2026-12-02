#!/bin/bash
# nm4.sh 'COMMAND': the command in a node-machine of the release dist with the stage st0 (builds A and B, scripts).
cd $HOME/dev/rvwasm-wt/release && ${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/nm-slot.sh node --experimental-wasm-memory64 tools/node-machine.js --runtime ${RT:-$HOME/dev/rvwasm-wt/release/dist/www} --kernel $HOME/dev/rvwasm-wt/release/dist/www/vmlinux-wasm64_nommu.wasm --initramfs $HOME/dev/rvwasm-wt/release/dist/www/initramfs-wasm64_nommu.cpio.gz --initramfs ${SCRATCH:-/tmp}/s4/st0.cpio.gz --timeout ${TIMEOUT:-300000} "$1" 2>&1
