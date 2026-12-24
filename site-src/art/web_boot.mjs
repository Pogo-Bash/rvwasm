// site-src/art/web_boot.mjs: the parts of the start screen (out/boot-*.png, build_machine.py --shot boot) as AVIF, each cut to what is in it, and
// where each belongs (tools/www/dev.html, between BEGIN and END boot-art).   node site-src/art/web_boot.mjs --sharp DIR
import { createRequire } from "node:module"; import { fileURLToPath } from "node:url"; import { mkdirSync, readFileSync, writeFileSync } from "node:fs"; import { join } from "node:path";
const a = process.argv, sharp = createRequire(join(a[a.indexOf("--sharp") + 1], "package.json"))("sharp"), here = fileURLToPath(new URL(".", import.meta.url));
const out = join(here, "../../site/assets/boot"), page = join(here, "../../tools/www/dev.html"); mkdirSync(out, { recursive: true });
const t = JSON.parse(readFileSync(join(here, "out/boot-tiles.json"), "utf8")), [W, H] = t.size, parts = {}; let kb = { 750: 0, 1500: 0 };
const NAMES = ["kernel", "programs", "p-plasmashell", "p-wlserver", "p-init", "p-bash", "p-sh", "p-pulseaudio", "p-kactivitymanagerd", "p-dbus-daemon", "p-kded6", "disk", "disk-lit", "desktop"];
const box = async (n) => { const i = (await sharp(join(here, `out/boot-${n}.png`)).trim({ threshold: 4 }).toBuffer({ resolveWithObject: true })).info; return [-i.trimOffsetLeft, -i.trimOffsetTop, i.width, i.height]; };
// (the frame is cut to the whole stack, so that the page can place it by its edges; the lit disk has the dark one's box: one is drawn over the other)
const boxes = {}; for (const n of NAMES) boxes[n] = await box(n);
{ const [d, l] = [boxes.disk, boxes["disk-lit"]], x = Math.min(d[0], l[0]), y = Math.min(d[1], l[1]); boxes.disk = boxes["disk-lit"] = [x, y, Math.max(d[0] + d[2], l[0] + l[2]) - x, Math.max(d[1] + d[3], l[1] + l[3]) - y]; }
const all = Object.values(boxes), X = Math.min(...all.map((b) => b[0])), Y = Math.min(...all.map((b) => b[1])), w = Math.max(...all.map((b) => b[0] + b[2])) - X, h = Math.max(...all.map((b) => b[1] + b[3])) - Y;
const pc = (v) => Math.round(v * 1e5) / 1e3;
await Promise.all(NAMES.flatMap((n) => [1500, 750].map(async (size) => {
  const [x, y, bw, bh] = boxes[n]; parts[n] = [pc((x - X) / w), pc((y - Y) / h), pc(bw / w), pc(bh / h)];
  const r = await sharp(join(here, `out/boot-${n}.png`)).extract({ left: x, top: y, width: bw, height: bh }).resize({ width: Math.max(1, Math.round(bw * size / 1500)) }).avif({ quality: 56, effort: 6 }).toFile(join(out, `${n}-${size}.avif`)); kb[size] += r.size / 1024;
})));
// the camera, for a picture cut so
const [r0, r1, r2] = t.camera, cam = [r0.map((v, i) => (v * W - X * r2[i]) / w), r1.map((v, i) => (v * H - Y * r2[i]) / h), r2].map((r) => r.map((v) => +v.toFixed(5)));
const art = `const ART = ${JSON.stringify({ ratio: +(w / h).toFixed(4), parts: Object.fromEntries(NAMES.map((n) => [n, parts[n]])), cam, top: +t.top.toFixed(4), cols: t.cols, pitch: t.pitch, order: t.order })};`;
const s = readFileSync(page, "utf8"), m = /(\/\/ BEGIN boot-art[^\n]*\n)[\s\S]*?(\n *\/\/ END boot-art)/;
if (m.test(s)) writeFileSync(page, s.replace(m, (_, b, e) => b + art + e)); else console.log("(no boot-art marks in dev.html)\n" + art.slice(0, 1500));
console.log(`${w} x ${h}`, Object.entries(kb).map(([k, v]) => `${k}: ${Math.round(v)} KB`).join(", "));
