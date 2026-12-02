#!/usr/bin/env python3
"""readfiles.py OUT [N [MAPDIR]]: the files the guest first read (4 KiB pages of the rd lines of a firstvisit.sh run on a mk-readlog-dist.py dist) in each phase: before
the panel, from the panel to the click, after the click. N = rows per phase (default 40), MAPDIR = ext4map.py's release.pkl / nqs.pkl (default .). S6."""
import sys,os,re,json,pickle,collections
out=sys.argv[1]; mapdir=sys.argv[3] if len(sys.argv)>3 else "."
L=json.load(open(out+"/linuxlog.json")); err=open(out+"/err.txt").read()
EP={}
for m in re.finditer(r"EPOCH ([\d.]+) (PANEL|LAUNCH|WINDOW)",err): EP[m.group(2)]=float(m.group(1))
start={}
for line in L["log"]:
    m=re.match(r"\[Disk ([\w-]+)\]: rdsum (\d+) \S+ calls=\d+ bytes=\d+ epoch=(\d+)",line)
    if m: start[m.group(1)]=(int(m.group(3))-int(m.group(2)))/1000
maps={n:pickle.load(open(os.path.join(mapdir,n+".pkl"),"rb")) for n in("release","nqs")}
seen=collections.defaultdict(int)   # (disk,q) -> bitmask seen
rows=collections.defaultdict(lambda:[0,0,0])  # file -> pages before panel, between panel and click, after click
for line in L["log"]:
    m=re.match(r"\[Disk ([\w-]+)\]: rd (\d+) \S+ (.*)",line)
    if not m or m.group(1) not in maps: continue
    d=m.group(1); t=start[d]+int(m.group(2))/1000
    ph=0 if t<=EP["PANEL"] else (1 if t<=EP.get("LAUNCH",1e12) else 2)
    o=maps[d]["owner"]; fl=maps[d]["files"]
    for part in m.group(3).split():
        q,hx=part.split(":"); q=int(q); bits=int(hx,16)
        new=bits&~seen[(d,q)]; seen[(d,q)]|=bits
        for b in range(256):
            if new>>b&1:
                blk=q*256+b; oo=o[blk] if blk<len(o) else -1
                rows[(d,fl[oo] if oo>=0 else ("<meta>" if oo==-2 else "<free>"))][ph]+=1
tot=[0,0,0]
for r in rows.values():
    for i in range(3): tot[i]+=r[i]
print("MiB read: before panel %.0f, panel..click %.0f, after click %.0f"%tuple(x*4/1024 for x in tot))
N=int(sys.argv[2]) if len(sys.argv)>2 else 40
for ph,name in ((0,"before panel"),(1,"panel..click"),(2,"after click")):
    print("\n== first read",name)
    for (d,f),r in sorted(rows.items(),key=lambda x:-x[1][ph])[:N]:
        if r[ph]: print("  %7.1f MiB %s:%s"%(r[ph]*4/1024,d,f))
