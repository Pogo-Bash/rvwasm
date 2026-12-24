(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };

  // the layer in view, in the rail
  var links = [].slice.call(document.querySelectorAll(".rail a")), secs = [];
  links.forEach(function (a) { var h = a.getAttribute("href"), s = h.charAt(0) === "#" ? document.querySelector(h) : null; if (s) secs.push([s, a]); });
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        var p = secs.find(function (x) { return x[0] === e.target; });
        if (e.isIntersecting) { links.forEach(function (l) { l.removeAttribute("aria-current"); }); p[1].setAttribute("aria-current", "true"); }
        else p[1].removeAttribute("aria-current");
      });
    }, { rootMargin: "-50% 0px -50% 0px" });
    secs.forEach(function (p) { io.observe(p[0]); });
  }

  // Switches in this address (?mem=, ?autostart=0 ...) carry over to the machine.
  var starts = [].slice.call(document.querySelectorAll('a[href="/desktop"]'));
  if (location.search) starts.forEach(function (a) { a.href += location.search; });

  // ---- will it run here: asked of the browser itself, not of its name
  var ua = navigator.userAgent, phone = /Android|Mobile|CriOS|FxiOS|iPhone|iPad/.test(ua), firefox = /Firefox\//.test(ua);
  var chromium = /Chrome\//.test(ua) && !phone;
  var shared = typeof SharedArrayBuffer !== "undefined" && self.crossOriginIsolated !== false;
  var wasm64 = false, gl = false;
  // (a module that imports a shared 64-bit memory: the engine either accepts it or not)
  try { wasm64 = WebAssembly.validate(new Uint8Array([0,97,115,109,1,0,0,0,2,18,1,3,101,110,118,6,109,101,109,111,114,121,2,7,0,128,128,16])); } catch (e) {}
  try { var c = document.createElement("canvas").getContext("webgl2"); gl = !!c; var x = c && c.getExtension("WEBGL_lose_context"); if (x) x.loseContext(); } catch (e) {}
  var files = !!(navigator.storage && navigator.storage.getDirectory);
  var cpus = navigator.hardwareConcurrency || 0, gb = navigator.deviceMemory || 0;
  var MARK = {
    ok: '<path d="M4 10.5l4 4 8-9"/>', meh: '<path d="M4 10h12"/>', bad: '<path d="M5 5l10 10M15 5L5 15"/>'
  };
  var row = function (id, state, text) {
    var li = $(id); if (!li) return;
    li.className = state; li.firstElementChild.innerHTML = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + MARK[state] + "</svg>";
    li.lastElementChild.textContent = text;
  };
  row("c-shared", shared ? "ok" : "bad", shared ? "Yes" : "No");
  row("c-wasm", wasm64 ? "ok" : "bad", wasm64 ? "Yes" : "No");
  row("c-files", files ? "ok" : "bad", files ? "Yes" : "No");
  row("c-gl", gl ? "ok" : "bad", gl ? "WebGL2" + (navigator.gpu ? ", WebGPU" : "") : "No WebGL2");
  row("c-cpu", !cpus ? "meh" : cpus >= 8 ? "ok" : cpus >= 4 ? "meh" : "bad", cpus ? cpus + " threads" : "Not told");
  row("c-mem", !gb ? "meh" : gb >= 8 ? "ok" : gb >= 4 ? "meh" : "bad", gb ? gb + " GB" + (gb >= 8 ? " or more" : "") : "Not told");
  if (navigator.storage && navigator.storage.estimate) navigator.storage.estimate().then(function (e) {
    var free = Math.max(0, (e.quota || 0) - (e.usage || 0)) / 1e9;
    row("c-disk", free >= 5 ? "ok" : free >= 1.5 ? "meh" : "bad", free >= 100 ? "Plenty" : free.toFixed(1) + " GB for this site");
  }, function () {});
  var can = shared && wasm64 && files && gl && !phone, small = (gb && gb < 4) || (cpus && cpus < 4);
  $("verdict").textContent = phone ? "Not on a phone or tablet, sorry" : !can ? "This browser is missing something" : small ? "It should boot, slowly" : firefox ? "It runs here, slower than in Chrome" : "This computer can run it";

  // the same, in a line under the button, only when there is something to say
  var say = [];
  if (phone) say.push("Phones and tablets are not supported: rvwasm needs a desktop browser. You can still try it.");
  else if (!shared) say.push("This page is not cross-origin isolated here, which the machine needs for shared memory. Open it over HTTPS in a current desktop browser.");
  else if (!wasm64 || !files) say.push("This browser lacks 64-bit WebAssembly memory or the private file system. /probe says exactly what.");
  else if (firefox) say.push("Firefox works here but is slower than Chrome, Edge or Brave. If it does not start, /probe says why.");
  else if (!chromium) say.push("This browser is not tested: Chrome, Edge or Brave is. If it does not start, /probe says why.");
  if (small) say.push("This computer looks small (under 4 cores or 4 GB). It may boot, but slowly.");
  if (say.length) { $("compat").textContent = say.join(" "); $("compat").className = "compat on"; }

  // ---- a head start: the machine's own small files while the page is read, and the boot image (15 MB) once the pointer or the keyboard is on Start.
  // Nothing of the disk (that is the big part) before the click. The machine page asks for the same addresses and gets them from the cache.
  var net = navigator.connection || {}, thrifty = net.saveData || /(^|-)(2g|3g)$/.test(net.effectiveType || "");
  var got = {}, get = function (u) { if (got[u]) return; got[u] = 1; fetch(u, { cache: "no-cache", priority: "low" }).then(function (r) { return r.arrayBuffer(); }).catch(function () {}); };
  if (can && !thrifty) {
    var later = window.requestIdleCallback || function (f) { setTimeout(f, 1200); };
    addEventListener("load", function () { later(function () {
      ["/desktop", "/linux.js", "/display.js", "/plasma.js", "/splash.js", "/xterm.js", "/xterm.css", "/jitcache.js", "/gpu-exec.js", "/vdec.js", "/hostopen.js", "/audio.js", "/background.js", "/chrome.css", "/panel.css", "/breeze.css", "/linux-worker.js", "/disk-worker.js", "/vmlinux-wasm64_nommu.wasm"].forEach(get);
    }); });
    starts.forEach(function (a) { ["pointerenter", "focus", "touchstart"].forEach(function (t) { a.addEventListener(t, function () { get("/initramfs-wasm64_nommu.cpio.gz"); }, { passive: true }); }); });
  }
})();
