(async () => {
        const text = await (await fetch("kernel-symbols.txt", { cache: "no-store" })).text();
        const at = {};
        for (const line of text.split("\n")) {
          const p = line.split(" ");
          if (p.length == 3) { at[p[2]] = parseInt(p[0], 16); }
        }
        const os = window.linuxOs;
        if (!os || !os.memory) { return "the page does not show its machine's memory"; }
        const look = () => {
          const m = new DataView(os.memory.buffer);
          const out = { jiffies: Number(m.getBigUint64(at.jiffies_64, true)), tick_cpu: m.getInt32(at.tick_do_timer_cpu, true), cpus: [] };
          const online = m.getBigUint64(at.__cpu_online_mask, true);
          for (let cpu = 0; cpu < 64; cpu++) {
            if (!((online >> BigInt(cpu)) & 1n)) { continue; }
            const base = Number(m.getBigUint64(at.__per_cpu_offset + 8 * cpu, true));
            const c = { cpu: cpu, running: m.getUint32(base + at.runqueues + 4, true) };
            if (at.raised_irqs !== undefined) { c.irqs = Number(m.getBigUint64(base + at.raised_irqs, true)); }
            if (at.local_timer_expiries !== undefined) { c.timer = Number(m.getBigInt64(base + at.local_timer_expiries, true)); }
            out.cpus.push(c);
          }
          out.disks = (os.disks || []).map((d) => d ? Array.from(d.slice(0, 9)) : null);
          return out;
        };
        const a = look();
        await new Promise((r) => setTimeout(r, 1000));
        const b = look();
        return JSON.stringify({ a: a, b: b });
      })()