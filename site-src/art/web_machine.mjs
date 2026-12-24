// site-src/art/web_machine.mjs: the pictures of the layers for the page, as AVIF and WebP with a clear background.   node site-src/art/web_machine.mjs --sharp DIR [name ...]
import { createRequire } from "node:module"; import { fileURLToPath } from "node:url"; import { mkdirSync, readFileSync, writeFileSync } from "node:fs"; import { join } from "node:path";
const a = process.argv.slice(2), sharp = createRequire(join(a[a.indexOf("--sharp") + 1], "package.json"))("sharp"), here = fileURLToPath(new URL(".", import.meta.url));
const only = a.filter((x, i) => !x.startsWith("--") && a[i - 1] !== "--sharp"), out = join(here, "../../site/assets"); mkdirSync(out, { recursive: true });
for (const [name, widths] of Object.entries({ hero: [2300, 1500, 900], kernel: [2000, 1300, 800], programs: [2000, 1300, 800], disk: [2000, 1300, 800], desktop: [2000, 1300, 800] })) {
  if (only.length && !only.includes(name)) continue;
  // (the empty border goes: the page puts the picture close to its text; its size is kept for the page's width and height)
  const cut = await sharp(join(here, `out/machine-${name}.png`)).trim({ threshold: 6 }).toBuffer({ resolveWithObject: true }), use = name === "hero" ? await sharp(join(here, "out/machine-hero.png")).toBuffer({ resolveWithObject: true }) : cut;
  const sizes = (() => { try { return JSON.parse(readFileSync(join(here, "sizes.json"), "utf8")); } catch { return {}; } })(); sizes[name] = [use.info.width, use.info.height]; writeFileSync(join(here, "sizes.json"), JSON.stringify(sizes) + "\n");
  await Promise.all(widths.flatMap((w) => [["avif", { quality: 58, effort: 5 }], ["webp", { quality: 80, alphaQuality: 90 }]].map(async ([f, o]) => {
    const r = await sharp(use.data).resize({ width: Math.min(w, use.info.width) })[f](o).toFile(join(out, `machine-${name}-${w}.${f}`)); console.log(name, w, f, Math.round(r.size / 1024) + " KB");
  })));
}
