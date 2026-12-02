onmessage = async (e) => {
  const inst = await WebAssembly.instantiate(e.data.module);
  const end = performance.now() + e.data.run; let n = 0;
  while (performance.now() < end) { inst.exports.hot(2000000n); n++; }
  postMessage(n);
};
