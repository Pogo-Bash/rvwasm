# Backlog

Ideas the owner wants kept for later. Not started; each needs the owner's go.

## RISC-V vector extension (RVV) in rv, on wasm SIMD128

Added 2026-10-11.

rv emulates RV64GC, without the V extension. Debian riscv64 is built for RV64GC, so everything runs,
but libraries that pick vector code at run time when the CPU reports RVV take their scalar paths
under rv: FFmpeg/dav1d, OpenSSL, image libraries, some glibc string and memory routines.

The idea: implement RVV 1.0 in rv with VLEN=128, translated to WebAssembly SIMD128 (which V8 compiles
to the host's SIMD instructions). With VLEN=128 most vector operations map one to one onto v128
operations; LMUL > 1 becomes several v128 values, and masks, tail/mask agnosticism, vsetvl and
segment loads/stores are the hard parts.

Work involved:
- decoding and an interpreter path for the V instructions; vector register state and vsetvl;
- JIT translation to v128 operations, plus the cases that need scalar loops;
- reporting V to the guest (hwcap, /proc/cpuinfo isa string, riscv_hwprobe) only once it is complete
  enough, since libraries trust it;
- tests against qemu-riscv64 with V enabled.

Background: Linux has supported RVV for user space since 6.5; compiling the RISC-V kernel itself with
auto-vectorization was a Linux Plumbers Conference 2026 talk (https://lpc.events/event/20/contributions/2455/).
That kernel part does not apply here: rvwasm's kernel is linux-wasm, not RISC-V.

Priority: low for now. Video decoding moves to the browser's WebCodecs (branch vdec), which takes the
biggest vector workload off the CPU path.

## Second boot: what is left after the boot-image fixes (2026-11-05, branch bootsnap)

Measured with tests/wasmdyn/boot-waits.js (nothing paused, kept profile, loopback; analyzers boot-timeline.py, boot-phases.py,
dbus-waits.py). After the /dev nodes in the image, sound server in the background, konsolerc read by the shell and
kactivitymanagerd started early, the return visit is: page + kernel 0.4 s, /init to autostart 1.8 s (still ~100 process
births at 20-50 ms each: mounts, `debian`'s binds, sed, ifconfig), desktop script 1.4 s (pulseaudio, kbuildsycoca check, two
dbus-daemons, the servers), plasmashell to panel ~4.8 s. That last part is plasmashell COMPUTING, not waiting: the kernel
charges it 7 CPU-s (the earlier "2.9 CPU-s busy" profile counted wasm time as idle). Inside it:

- The QML disk cache never loaded: every `.qmlc` failed with "No such device" (154 lines in one boot with `qt.qml.diskcache` on, 149
  files written and none read). Cause CONFIRMED (2026-11-10): Qt's CompilationUnitMapper::open() mmaps MAP_SHARED; mm/nommu.c
  validate_mmap_request returns -ENODEV for MAP_SHARED without NOMMU_MAP_DIRECT, and an ext4 file has only NOMMU_MAP_COPY. Fix:
  MAP_PRIVATE (patches/nativeqt-qtdeclarative-qmlc.diff; the relinked plasmashell differs by that one byte). With it the cache loads
  from the second boot on (0 "No such device"; the first return boot recompiles ~13 files on "Checksum mismatch", later boots 0).
  MEASURED RESULT: no gain. Interleaved, kept profiles, loopback: panel median 11.67 s (a7fa718) vs 11.51 (live plasmashell + 1 byte)
  vs 11.44 (rebuilt + fix); plasmashell CPU 8.3-8.4 vs 8.4-8.8 CPU-s. QML compilation is not a measurable part of plasmashell's
  startup, so a pre-made cache would not speed a first visit either. Not worth shipping on speed grounds alone (it does stop 149
  file rewrites per boot). The 5 s from plasmashell exec to the panel is something else.
- libkscreen's KWayland backend waits 300 ms for kde_output_device_v2 / kde_output_management_v2, which wlserver does not
  offer, then plasmashell ends on QScreen ("Connection to Wayland server timed out"). KSCREEN_BACKEND=QScreen in the
  environment does not change that in the static build (measured: no effect). Either offer the two protocols in
  wlserver/plasmashell.js or pick the backend in the build.
- kded6 (Debian's riscv64 one, under the emulator, 2.6 CPU-s) is started by plasmashell's async loadModule(desktopnotifier)
  at about the panel's time; it does not hold the panel but shares the cores with it.
- Worker births: ~320 before the panel at 20-50 ms each are the whole of the pre-desktop time; fewer processes in /init and
  `debian` (one mount of /proc,/sys instead of several; the sed over autostart) would save ~0.2 s each.
