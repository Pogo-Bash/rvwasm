#!/bin/bash
# nm3.sh 'COMMAND': as nm.sh, with a store of translations in memory for the shipped rv (as the page gives it).
D=$HOME/dev/rvwasm-wt/release/dist/www
cd $HOME/dev/rvwasm-wt/release && ${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/nm-slot.sh node --experimental-wasm-memory64 tools/node-machine.js --runtime $D --kernel $D/vmlinux-wasm64_nommu.wasm --initramfs $D/initramfs-wasm64_nommu.cpio.gz --initramfs ${SCRATCH:-/tmp}/s4/sys/extra.cpio.gz --jitcache mem --jitcache-program $(cat $D/rv.sha256) --timeout ${TIMEOUT:-180000} "$1" 2>&1
