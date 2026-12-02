#!/bin/bash
# In the VM: (1) the unchanged rv (a7fa718) makes the same modules for today's shape as the branch's rv does;
# (2) the dumps again with the branch's rv (the pc8 shape added), checked against the first set; (3) the wasm rv.
set -e
cd $HOME
B=$(readlink -f $HOME/jit-tuning)/build/bench
# (1)
mkdir -p speed-jit-pristine/third_party
[ -e speed-jit-pristine/third_party/berkeley-softfloat-3 ] || ln -s $(readlink -f $HOME/jit-tuning)/third_party/berkeley-softfloat-3 speed-jit-pristine/third_party/berkeley-softfloat-3
(cd speed-jit-pristine && nice -n 15 make -C rv -j4 2>&1 | grep -i "error\|warning" | head -5 || true)
rm -rf speed-jit/dumpsP; mkdir -p speed-jit/dumpsP/coremark
( cd $B && RV_JIT_FAKE=1 RV_JIT_DUMP=$HOME/speed-jit/dumpsP/coremark RV_JIT_FLAT_ALL=1 RV_JIT_SNAP=$HOME/speed-jit/dumpsP/coremark RV_JIT_SNAP_EVERY=20000000 RV_JIT_SNAP_MAX=12 nice -n 15 $HOME/speed-jit-pristine/rv/build/rv bin/coremark-rv 0 0 0x66 400 > /dev/null 2>&1 )
same=0; diff=0
for f in speed-jit/dumps2/coremark/region-*.wasm; do if cmp -s $f speed-jit/dumpsP/coremark/$(basename $f); then same=$((same+1)); else diff=$((diff+1)); fi; done
echo "PRISTINE coremark today-shape modules: $same identical, $diff different (of $(ls speed-jit/dumpsP/coremark/region-*.wasm | wc -l) the unchanged rv made)"
rm -rf speed-jit/dumpsP
# (2)
(cd speed-jit && nice -n 15 make -C rv -j4 2>&1 | grep -i "error\|warning" | head -5 || true)
rm -rf speed-jit/dumps2.old; mv speed-jit/dumps2 speed-jit/dumps2.old
(cd speed-jit && OUT=$HOME/speed-jit/dumps2 ./gen.sh 2>&1 | cut -c1-110; EVERY=60000000 OUT=$HOME/speed-jit/dumps2 ./gen.sh jbox 2>&1 | cut -c1-110)
same=0; diff=0; miss=0
for f in $(cd speed-jit/dumps2.old && find . -name 'region-*.wasm' -o -name 'snap-*.bin' | grep -v pc8); do
  if [ ! -f speed-jit/dumps2/$f ]; then miss=$((miss+1)); elif cmp -s speed-jit/dumps2.old/$f speed-jit/dumps2/$f; then same=$((same+1)); else diff=$((diff+1)); fi
done
echo "REGEN modules and snapshots against the first set: $same identical, $diff different, $miss missing; pc8 modules: $(find speed-jit/dumps2 -path '*v-pc8*' -name '*.wasm' | wc -l)"
rm -rf speed-jit/dumps2.old
# (3)
LW=$HOME/rvwasm/linux-wasm/workspace/install/llvm/bin
(cd speed-jit && rm -rf build-wasm && nice -n 15 make -C rv O=$HOME/speed-jit/build-wasm CC=${RVWASM_MAIN:-$HOME/dev/rvwasm}/tools/wasm-cc AR=$LW/llvm-ar -j4 2>&1 | grep -i "error" | head -5 || true)
$LW/llvm-strip --strip-debug -o speed-jit/build-wasm/rv.stripped speed-jit/build-wasm/rv && ls -la speed-jit/build-wasm/rv.stripped | awk '{print "WASM rv stripped:", $5}'
df -h / | tail -1
