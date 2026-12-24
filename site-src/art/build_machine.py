#!/usr/bin/env python3
"""The landing page's pictures: the machine taken apart into its four layers.

    blender -b --factory-startup -P site-src/art/build_machine.py -- --shot hero|kernel|programs|disk|desktop|boot [--samples N] [--res-pct P] [--out DIR]

What is on the layers is the machine's own data (src/machine.json, read out of a running one), not decoration:
  kernel    the board: Linux as a chip, the shared memory, and the five devices the page plays (display, gpu, video, sound, network)
  programs  one block per program after opening Konsole and Dolphin, as high as the processor time it had used (square root), blue for native
            WebAssembly and orange for Debian's riscv64 through the JIT; the small tiles behind are the kernel's own 129 threads
  disk      one tile per 1 MiB piece that holds something (3,914), in the disk's order; the orange ones are the 550 a start reads before the panel (the disk manifest's `panel` list)
  desktop   the window server's surfaces, each on its own pane: wallpaper, panel, windows (src/*.png, captures of the running machine)
Everything is built here; no outside models or textures."""
import json, math, os, random, sys
import bpy, bmesh
from mathutils import Matrix, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
arg = lambda n, d=None: ARGS[ARGS.index(n) + 1] if n in ARGS else d
HERE = os.path.dirname(os.path.abspath(__file__))
OUT, SHOT = arg("--out", os.path.join(HERE, "out")), arg("--shot", "hero")
os.makedirs(OUT, exist_ok=True)
DATA = json.load(open(os.path.join(HERE, "src/machine.json")))
rnd = random.Random(11)
C = dict(crust="#11111b", mantle="#181825", base="#1e1e2e", s0="#313244", s1="#45475a", s2="#585b70", o1="#7f849c", text="#cdd6f4", mauve="#cba6f7", mask="#2a2147",
         blue="#89b4fa", teal="#94e2d5", green="#a6e3a1", peach="#fab387", pink="#f5c2e7", yellow="#f9e2af", lav="#b4befe", gold="#e8c48a", tile="#4b4a6b")
lin = lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
rgb = lambda k: tuple(lin(int(C[k][i:i + 2], 16) / 255) for i in (1, 3, 5)) + (1,)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
scene = bpy.context.scene
FONT = bpy.data.fonts.load(os.path.join(HERE, "../../site/assets/fonts/jetbrains-mono.woff2"))


def mat(color, rough=.4, metal=0, glass=0, emit=0, coat=0, image=None, ior=1.45):
    name = f"{color}/{rough}/{metal}/{glass}/{emit}/{coat}/{image}"
    m = bpy.data.materials.get(name[:60])
    if m:
        return m
    m = bpy.data.materials.new(name[:60])
    m.use_nodes = True
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for k, v in {"Base Color": rgb(color), "Roughness": rough, "Metallic": metal, "Transmission Weight": glass, "IOR": ior, "Coat Weight": coat,
                 "Emission Color": rgb(color), "Emission Strength": emit}.items():
        if k in p.inputs:
            p.inputs[k].default_value = v
    if image:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(os.path.join(HERE, "src", image), check_existing=True)
        t.extension = "EXTEND"
        nt.links.new(t.outputs["Color"], p.inputs["Emission Color"])
        dark = nt.nodes.new("ShaderNodeHueSaturation")
        dark.inputs["Value"].default_value = .16
        nt.links.new(t.outputs["Color"], dark.inputs["Color"])
        nt.links.new(dark.outputs["Color"], p.inputs["Base Color"])
    return m


def add(name, me, at, m=None, rot=0):
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    ob.location, ob.rotation_euler = at, (0, 0, rot)
    if m:
        me.materials.append(m)
    return ob


def slab_mesh(w, d, h, r=.05, bevel=.01, segs=6, uv=(0, 0, 1, 1)):
    """A rounded rectangle w x d, h thick, standing on z = 0, its upper and lower edges rounded by `bevel`; uv from above, into the given part of a picture."""
    bm = bmesh.new()
    r = min(r, w / 2 - 1e-4, d / 2 - 1e-4)
    b = min(bevel, h * .49, r * .9) if bevel else 0

    def ring(inset, z):
        rr, vs = r - inset, []
        for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
            for i in range(segs + 1):
                a = math.radians(a0 + 90 * i / segs)
                vs.append(bm.verts.new((cx * (w / 2 - r) + rr * math.cos(a), cy * (d / 2 - r) + rr * math.sin(a), z)))
        return vs
    steps = [(0, 0), (0, h)] if not b else [(b * (1 - math.sin(t)), b * (1 - math.cos(t))) for t in (0, math.pi / 6, math.pi / 3, math.pi / 2)] + \
            [(b * (1 - math.cos(t)), h - b * (1 - math.sin(t))) for t in (0, math.pi / 6, math.pi / 3, math.pi / 2)]
    rings = [ring(*s) for s in steps]
    n = len(rings[0])
    for lo, hi in zip(rings, rings[1:]):
        for i in range(n):
            f = bm.faces.new((lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]))
            f.smooth = True
    bm.faces.new(rings[-1])
    bm.faces.new(list(reversed(rings[0])))
    lay = bm.loops.layers.uv.new("UV")
    for f in bm.faces:
        for l in f.loops:
            l[lay].uv = (uv[0] + (l.vert.co.x / w + .5) * (uv[2] - uv[0]), uv[1] + (l.vert.co.y / d + .5) * (uv[3] - uv[1]))
    me = bpy.data.meshes.new("slab")
    bm.to_mesh(me)
    bm.free()
    return me


slab = lambda w, d, h, at, m, r=.05, bevel=.01, segs=6, uv=(0, 0, 1, 1), rot=0: add("slab", slab_mesh(w, d, h, r, bevel, segs, uv), at, m, rot)


def cyl(r, h, at, m, inner=0, segs=36):
    bm = bmesh.new()
    outer = [[bm.verts.new((rr * math.cos(2 * math.pi * i / segs), rr * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)] for rr, z in
             ((r, 0), (r, h)) + (((inner, h), (inner, 0)) if inner else ())]
    k = len(outer)
    for a in range(k if inner else k - 1):
        for i in range(segs):
            bm.faces.new((outer[a][i], outer[a][(i + 1) % segs], outer[(a + 1) % k][(i + 1) % segs], outer[(a + 1) % k][i]))
    if not inner:
        bm.faces.new(outer[1])
        bm.faces.new(list(reversed(outer[0])))
    me = bpy.data.meshes.new("cyl")
    bm.to_mesh(me)
    bm.free()
    return add("cyl", me, at, m)


def text(body, at, size, m, align="LEFT", rot=0, bold=.012, fit=0):
    c = bpy.data.curves.new("text", "FONT")
    c.body, c.font, c.size, c.align_x, c.align_y, c.extrude, c.offset, c.resolution_u = body, FONT, size, align, "CENTER", .0012, bold * size, 3
    if fit and len(body) * size * .6 > fit:
        c.size = fit / (len(body) * .6)
        c.offset = bold * c.size
    o = bpy.data.objects.new("text", c)
    scene.collection.objects.link(o)
    o.location, o.rotation_euler = at, (0, 0, rot)
    c.materials.append(m)
    return o


def trace(pts, z, m, w=.0055):
    c = bpy.data.curves.new("trace", "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", w, 1
    s = c.splines.new("POLY")
    s.points.add(len(pts) - 1)
    for p, (x, y) in zip(s.points, pts):
        p.co = (x, y, 0, 1)
    c.materials.append(m)
    o = bpy.data.objects.new("trace", c)
    scene.collection.objects.link(o)
    o.location, o.scale = (0, 0, z), (1, 1, .45)
    for x, y in (pts[0], pts[-1]):
        cyl(w * 2.3, .005, (x, y, z - .001), m, segs=14)


W, D = 3.2, 2.0
SMOKE = lambda: mat("mask", rough=.26, glass=.45, ior=1.2, coat=.5)
label, dim, gold = mat("text", rough=.6, emit=.35), mat("o1", rough=.6, emit=.15), mat("gold", rough=.28, metal=.9)


def kernel(z):
    top = z + .12
    slab(W, D, .12, (0, 0, z), mat("mask", rough=.36, coat=.45), r=.13, bevel=.018, segs=10)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cyl(.062, .006, (sx * 1.47, sy * .87, top), gold, inner=.036)
            cyl(.034, .004, (sx * 1.47, sy * .87, top), mat("crust", rough=.8))
    tr = mat("mauve", rough=.32, metal=.55, emit=.28)
    # the processor's package: the carrier, its small parts, the lid with the name on it
    slab(.98, .98, .035, (0, 0, top), mat("s0", rough=.4), r=.04, bevel=.006)
    cap, end = slab_mesh(.034, .018, .016, r=.003, bevel=.002, segs=2), slab_mesh(.008, .019, .017, r=.002, bevel=0, segs=1)
    cap.materials.append(mat("gold", rough=.5))
    end.materials.append(mat("text", rough=.3, metal=.8))
    for side in range(4):
        for i in range(11):
            a = side * math.pi / 2
            x, y = (i - 5) * .075, .438
            p = Matrix.Rotation(a, 3, "Z") @ Vector((x, y, 0))
            add("cap", cap, (p.x, p.y, top + .035), rot=a)
            for e in (-1, 1):
                q = Matrix.Rotation(a, 3, "Z") @ Vector((x + e * .016, y, 0))
                add("end", end, (q.x, q.y, top + .035), rot=a)
    slab(.76, .76, .06, (0, 0, top + .035), mat("mauve", rough=.3, metal=.85), r=.045, bevel=.014, segs=8)
    ink = mat("crust", rough=.5)
    text("Linux 7.0", (0, .085, top + .0955), .108, ink, "CENTER", bold=.022)
    text("wasm64", (0, -.045, top + .0955), .064, ink, "CENTER")
    text("compiled to WebAssembly", (0, -.15, top + .0955), .034, ink, "CENTER")
    cyl(.014, .002, (-.32, -.32, top + .095), ink, segs=20)
    # the memory: four chips on the right, a bus of equal lines
    for i in range(4):
        y = (i - 1.5) * .37
        slab(.36, .27, .05, (1.12, y, top), mat("crust", rough=.42, coat=.2), r=.012, bevel=.006)
        text("shared", (1.12, y + .035, top + .0505), .05, dim, "CENTER")
        text("memory", (1.12, y - .03, top + .0505), .05, dim, "CENTER")
        for k in range(8):
            for sx in (-1, 1):
                slab(.028, .014, .012, (1.12 + sx * .192, y + (k - 3.5) * .031, top), gold, r=.002, bevel=0, segs=1)
        for k in range(5):
            y0, y1, x0, x1 = (i - 1.5) * .25 + (k - 2) * .034, y + (k - 2) * .04, .5, .915
            bend = abs(y1 - y0)
            xm = x0 + .06 + (4 - k if y1 > y0 else k) * .02
            trace([(x0, y0), (xm, y0), (min(xm + bend, x1 - .02), y1), (x1, y1)], top + .001, tr, .0045)
    # the devices the page plays, on the left and behind
    dev = [("display", -1.12, .66), ("gpu", -1.12, .2), ("video", -1.12, -.2), ("sound", -1.12, -.62), ("network", 0, .79)]
    for i, (name, x, y) in enumerate(dev):
        back = name == "network"
        if name == "display":
            slab(.4, .28, .04, (x, y, top), mat("crust", rough=.3), r=.02, bevel=.008)
            slab(.36, .225, .004, (x, y + .008, top + .04), mat("text", rough=.2, emit=.75, image="wall.png"), r=.01, bevel=0)
        elif name == "gpu":
            slab(.36, .27, .03, (x, y, top), mat("s1", rough=.4, metal=.4), r=.015, bevel=.005)
            for k in range(9):
                slab(.018, .25, .06, (x + (k - 4) * .038, y, top + .03), mat("blue", rough=.32, metal=.7), r=.004, bevel=.002, segs=2)
        elif name == "video":
            slab(.34, .25, .05, (x, y, top), mat("crust", rough=.42, coat=.2), r=.012, bevel=.006)
            text("av1 vp9", (x, y + .035, top + .0505), .044, dim, "CENTER")
            text("h264 hevc", (x, y - .03, top + .0505), .044, dim, "CENTER")
        elif name == "sound":
            cyl(.135, .05, (x, y, top), mat("s0", rough=.4), segs=48)
            cyl(.128, .006, (x, y, top + .05), mat("peach", rough=.35, metal=.5), inner=.112, segs=48)
            for k in range(3):
                cyl(.095 - k * .03, .004 + k * .004, (x, y, top + .05), mat(("s1", "s2", "crust")[k], rough=.5), segs=40)
        else:
            slab(.34, .21, .13, (x, y, top), mat("s2", rough=.28, metal=.85), r=.014, bevel=.008)
            for sx in (-1, 1):
                slab(.12, .012, .085, (x + sx * .078, y - .101, top + .022), mat("crust", rough=.7), r=.004, bevel=0, segs=2)
                cyl(.011, .004, (x + sx * .13, y + .07, top + .13), mat("green", emit=3), segs=16)
        text(name, (x + .21, y + .01, top + .002) if back else (x - .19, y - .172, top + .002), .056, label)
        for k in range(4):
            if back:
                xx = (k - 1.5) * .05
                trace([(xx, .5), (xx, .67)], top + .001, tr, .0045)
            else:
                y0, y1, x0, x1 = (1.5 - i) * .25 + (k - 1.5) * .036, y + (k - 1.5) * .045, -.5, -.9
                bend = abs(y1 - y0)
                xm = x0 - .05 - (3 - k if y1 > y0 else k) * .022
                trace([(x0, y0), (xm, y0), (max(xm - bend, x1 + .02), y1), (x1, y1)], top + .001, tr, .0045)
    # the edge contacts, and the board's own print
    for k in range(34):
        slab(.03, .1, .004, ((k - 16.5) * .046, -.935, top - .001), gold, r=.004, bevel=0, segs=2)
    text("rvwasm", (-.42, -.72, top + .001), .1, label, "CENTER", bold=.02)
    text("the browser is the hardware", (.02, -.72, top + .001), .046, dim)


BLOCKS = {}   # program -> its objects (the start screen's pictures have each block alone)


def programs(z, boot=False):
    slab(W, D, .04, (0, 0, z), SMOKE(), r=.13, bevel=.01, segs=10)
    top = z + .04
    tiny = slab_mesh(.088, .078, .03, r=.014, bevel=.006, segs=3)
    tiny.materials.append(mat("s2", rough=.36, coat=.3))
    for i in range(DATA["kernel_threads"]):
        add("thread", tiny, (-1.44 + (i % 27) * .1108, .86 - (i // 27) * .1, top))
    native, jit = [p for p in DATA["programs"] if p[3] == "native"], [p for p in DATA["programs"] if p[3] == "jit"]
    rows = [(.05, .44, [native[0], native[1], native[2]], (1.25, .9, .9)), (-.4, .34, native[3:] + [jit[4]], (.72, .56, .4, .46, .5)), (-.79, .32, jit[:4], (.62, 1.05, .74, .7))]
    if boot:   # what a start runs before the panel is up, and nothing else
        by = {p[0]: p for p in DATA["programs"]}
        rows = [(.05, .44, [by["plasmashell"], by["wlserver"]], (2.05, .95)), (-.4, .34, [by["init"], by["bash"], by["sh"], by["pulseaudio"]], (.6, .62, .5, 1.1)),
                (-.79, .32, [by["kactivitymanagerd"], by["dbus-daemon"], by["kded6"]], (1.35, .95, .66))]
    for y, d, ps, ws in rows:
        k, x = (3.0 - .05 * (len(ps) - 1)) / sum(ws), -1.5
        for (name, cpu, threads, kind), w0 in zip(ps, ws):
            w, c = w0 * k, "blue" if kind == "native" else "peach"
            h = .07 + .34 * math.sqrt(cpu / 1411)
            cx, before = x + w / 2, set(bpy.data.objects)
            slab(w, d, .028, (cx, y, top), mat("base", rough=.4, coat=.2), r=.035, bevel=.006)
            slab(w - .03, d - .03, h, (cx, y, top + .028), mat(c, rough=.34, coat=.35), r=.04, bevel=.016, segs=6)
            t = top + .028 + h
            text(name, (x + .055, y + d / 2 - .1, t + .0005), .082, mat("crust", rough=.5), bold=.02, fit=w - .11)
            for j in range(threads):   # its threads: a pin each
                slab(.034, .034, .012, (x + .07 + j * .052, y - d / 2 + .075, t - .002), mat("crust", rough=.4), r=.008, bevel=.003, segs=3)
            BLOCKS[name] = [o for o in bpy.data.objects if o not in before]
            x += w + .05


COLS, P = 88, .0342


def disk(z, flying=True, dark=False):
    slab(W, D, .035, (0, 0, z), SMOKE(), r=.13, bevel=.01, segs=10)
    top = z + .035
    kinds = {}
    for k, h, m in (("1", .014, mat("tile", rough=.4, coat=.25)), ("2", .034, mat("peach", rough=.36, coat=.25, emit=.12)), ("0", .003, mat("yellow", rough=.4, emit=.9))):
        kinds[k] = slab_mesh(.029, .029, h, r=.005, bevel=.003, segs=2)
        kinds[k].materials.append(m)
    n = len(DATA["disk"])
    boot = [i for i, c in enumerate(DATA["disk"]) if c == "2"]
    late = set(rnd.sample(boot[len(boot) // 3:], 46)) if flying else set()   # (the pieces still on their way: their places are lit)
    place = lambda i: ((i % COLS - (COLS - 1) / 2) * P, -.86 + (i // COLS) * P * 1.02)
    for i, c in enumerate(DATA["disk"]):
        x, y = place(i)
        add("piece", kinds["1" if dark else "0" if i in late else c], (x, y, top))
    big = slab_mesh(.1, .1, .03, r=.018, bevel=.008, segs=4)
    big.materials.append(mat("peach", rough=.34, coat=.35, emit=.1))
    for j, i in enumerate(sorted(late)):
        t = (j + .5) / len(late)
        x, y = place(i)
        far = t ** .8
        px = 1.45 + far * 1.35 + rnd.uniform(-.06, .06)
        py = -.55 + rnd.uniform(-.34, .34) * (.5 + far) + far * .75
        pz = top + .12 + far * .5 + rnd.uniform(-.1, .1)
        ob = add("flying", big, (px, py, pz))
        s = .55 + far * .75
        ob.scale = (s, s, s)
        ob.rotation_euler = [rnd.uniform(-.7, .7) * (.4 + far) for _ in range(3)]


def window(png, box, at, z, w=None, r=.012):
    """A window out of a 1600 x 1000 capture: box = its left, top, right, bottom there; at = where its middle goes (the desktop is W x D)."""
    x0, y0, x1, y1 = box
    ww, dd = (x1 - x0) / 1600 * W, (y1 - y0) / 1000 * D
    slab(ww, dd, .02, (at[0], at[1], z), mat("text", rough=.45, emit=.82, image=png), r=r, bevel=.002, uv=(x0 / 1600, 1 - y1 / 1000, x1 / 1600, 1 - y0 / 1000))


def desktop(z, windows=True):
    slab(W + .1, D + .1, .06, (0, 0, z), mat("mantle", rough=.22, coat=.7), r=.09, bevel=.018, segs=10)
    t = z + .061
    slab(W, D, .006, (0, 0, t), mat("text", rough=.4, emit=.72, image="wall.png"), r=.045, bevel=0, uv=(0, .062, 1, 1))
    window("konsole.png", (8, 948, 1592, 992), (0, -.94, 0), t + .07, r=.012)
    if not windows:
        return
    window("settings.png", (24, 15, 954, 694), (-.6, .28), t + .12)
    window("dolphin.png", (24, 15, 784, 594), (.78, .37), t + .22)
    window("konsole.png", (24, 15, 935, 512), (.42, -.33), t + .34)


def light(at, size, power, color, aim):
    l = bpy.data.lights.new("l", "AREA")
    l.shape, l.size, l.energy, l.color = "DISK", size, power, rgb(color)[:3]
    o = bpy.data.objects.new("l", l)
    scene.collection.objects.link(o)
    o.location, o.rotation_euler, o.visible_camera = at, (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler(), False


HEIGHTS = dict(kernel=0, programs=1.02, disk=2.2, desktop=3.04)
LAYERS = dict(kernel=kernel, programs=programs, disk=disk, desktop=desktop)
SPRITES = {}   # picture -> the objects in it (--shot boot)


def sprite(name, build, *a, **k):
    before = set(bpy.data.objects)
    build(*a, **k)
    SPRITES[name] = [o for o in bpy.data.objects if o not in before]


if SHOT == "boot":   # the hero's stack again, each part alone, from the same camera: the start screen (tools/www/boot.js) puts it together
    sprite("kernel", kernel, HEIGHTS["kernel"])
    sprite("programs", programs, HEIGHTS["programs"], boot=True)
    for name, obs in BLOCKS.items():
        SPRITES["p-" + name] = obs
        SPRITES["programs"] = [o for o in SPRITES["programs"] if o not in set(obs)]
    sprite("disk", disk, HEIGHTS["disk"], flying=False, dark=True)
    sprite("disk-lit", disk, HEIGHTS["disk"], flying=False)
    sprite("desktop", desktop, HEIGHTS["desktop"], windows=False)
    mid, res, lens, az, el, aim = 1.5, (1500, 1600), 106, -27, 33, (0, 0, 1.5)
elif SHOT == "hero":
    for name, build in LAYERS.items():
        build(HEIGHTS[name])
    mid, res, lens, az, el, aim = 1.5, (2300, 1900), 79, -27, 33, (.62, 0, 1.53)
    for z in (.88, 2.02, 2.9):   # a soft light under each layer, for the one below
        light((-.2, -.5, z), 2.2, 26, "text", (0, 0, z - 1))
else:
    LAYERS[SHOT](0)
    mid = .1
    res, lens, az, el, aim = dict(kernel=((2000, 1300), 93, -24, 46, (0, -.02, .02)), programs=((2000, 1300), 95, -24, 42, (0, -.02, .1)),
                                  disk=((2000, 1300), 80, -24, 42, (.52, .1, .16)), desktop=((2000, 1300), 93, -24, 42, (0, .02, .16)))[SHOT]
light((-4.5, -4.2, mid + 3.8), 2.6, 540, "text", (0, 0, mid))
light((4.6, 3.6, mid + 1.9), 2.4, 560, "mauve", (0, 0, mid))
light((4.2, -4.0, mid - .4 if SHOT in ("hero", "boot") else mid + 1.2), 2.2, 240, "peach", (0, 0, mid))
wd = bpy.data.worlds.new("w")
scene.world = wd
wd.use_nodes = True
bg = next(n for n in wd.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = rgb("s1"), .9
cd = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
scene.camera = cam
az, el = math.radians(az), math.radians(el)
v = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
cam.location, cam.rotation_euler, cd.lens = Vector(aim) + v * (14 if SHOT in ("hero", "boot") else 10.5), (-v).to_track_quat("-Z", "Y").to_euler(), lens
r = scene.render
r.engine = "CYCLES"
try:
    pr = bpy.context.preferences.addons["cycles"].preferences
    pr.compute_device_type = "METAL"
    pr.get_devices()
    for d in pr.devices:
        d.use = d.type == "METAL"
    scene.cycles.device = "GPU"
except Exception as e:
    print("GPU:", e)
scene.cycles.samples, scene.cycles.use_denoising, scene.cycles.max_bounces, scene.cycles.transmission_bounces = int(arg("--samples", 160)), True, 10, 10
r.film_transparent = True
r.resolution_x, r.resolution_y, r.resolution_percentage = *res, int(arg("--res-pct", 100))
r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGBA"
try:
    scene.view_settings.view_transform = "Khronos PBR Neutral"
except TypeError:
    scene.view_settings.view_transform = "Standard"
from bpy_extras.object_utils import world_to_camera_view as wcv
if SHOT == "boot":
    # Where a point of the scene is in the picture: the start screen draws the outline of every tile a start reads itself, from the tiles' places
    # and this camera (x, y = the first two of M * (x, y, z, 1) by the third, 0..1 from the picture's top left).
    bpy.context.view_layer.update()
    M = cam.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=res[0], y=res[1]) @ cam.matrix_world.inverted()
    rows = [[(M[0][c] + M[3][c]) / 2 for c in range(4)], [(M[3][c] - M[1][c]) / 2 for c in range(4)], list(M[3])]
    p = Vector((1.2, -.7, 2.3, 1))
    q, (x, y, w) = wcv(scene, cam, p.to_3d()), [sum(a * b for a, b in zip(r_, p)) for r_ in rows]
    assert abs(q.x - x / w) < 1e-4 and abs(1 - q.y - y / w) < 1e-4, (q, x / w, y / w)
    json.dump(dict(size=res, camera=[[round(v, 6) for v in r_] for r_ in rows], top=HEIGHTS["disk"] + .035, cols=COLS, pitch=P, order=DATA["order"]),
              open(os.path.join(OUT, "boot-tiles.json"), "w"))
    only = arg("--only", "").split(",") if arg("--only") else list(SPRITES)
    every = {o for obs in SPRITES.values() for o in obs}
    for name in only:
        if name not in SPRITES:   # (--only none: the tiles' places alone)
            continue
        keep = set(SPRITES[name])
        for o in every:
            o.hide_render = o not in keep
        r.filepath = os.path.join(OUT, f"boot-{name}.png")
        bpy.ops.render.render(write_still=True)
        print("MACHINE rendered", r.filepath)
    sys.exit(0)
r.filepath = os.path.join(OUT, f"machine-{SHOT}.png")
bpy.ops.render.render(write_still=True)
if SHOT == "hero":
    for name, z in HEIGHTS.items():
        for c, p in dict(front_right=(1.6, -1, z), back_right=(1.6, 1, z)).items():
            q = wcv(scene, cam, Vector(p))
            print("MACHINE at", name, c, round(q.x * 100, 1), round(100 - q.y * 100, 1))
print("MACHINE rendered", r.filepath)
