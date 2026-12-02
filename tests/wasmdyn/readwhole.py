#!/usr/bin/env python3
"""readwhole.py OUT N [MAPDIR]: files over 1 MiB of which the guest read at least 80% (what a whole-file mapping or a font scan does), with the time of the first read
relative to the panel. Input as readfiles.py. S6."""
import sys,os,re,json,pickle,collections
out=sys.argv[1]
L=json.load(open(out+"/linuxlog.json")); err=open(out+"/err.txt").read()
EP={}
for m in re.finditer(r"EPOCH ([\d.]+) (PANEL|LAUNCH|WINDOW)",err): EP[m.group(2)]=float(m.group(1))
start={}
for line in L["log"]:
    m=re.match(r"\[Disk ([\w-]+)\]: rdsum (\d+) \S+ calls=\d+ bytes=\d+ epoch=(\d+)",line)
    if m: start[m.group(1)]=(int(m.group(3))-int(m.group(2)))/1000
mapdir=sys.argv[3] if len(sys.argv)>3 else "."
maps={n:pickle.load(open(os.path.join(mapdir,n+".pkl"),"rb")) for n in("release","nqs")}
seen=collections.defaultdict(int); pages=collections.defaultdict(int); first={}
for line in L["log"]:
    m=re.match(r"\[Disk ([\w-]+)\]: rd (\d+) \S+ (.*)",line)
    if not m or m.group(1) not in maps: continue
    d=m.group(1); t=start[d]+int(m.group(2))/1000
    o=maps[d]["owner"]; fl=maps[d]["files"]
    for part in m.group(3).split():
        q,hx=part.split(":"); q=int(q); bits=int(hx,16)
        new=bits&~seen[(d,q)]; seen[(d,q)]|=bits
        for b in range(256):
            if new>>b&1:
                blk=q*256+b; oo=o[blk] if blk<len(o) else -1
                if oo>=0:
                    k=(d,fl[oo]); pages[k]+=1; first.setdefault(k,t)
rows=[]
for (d,f),n in pages.items():
    sz=maps[d]["size"].get(f,0)
    if sz>1<<20 and n*4096>=0.8*sz: rows.append((n*4096/1048576,d,f,first[(d,f)]-EP["PANEL"]))
rows.sort(reverse=True)
tot=sum(r[0] for r in rows)
print("files >1 MiB with >=80%% of their bytes read: %d files, %.0f MiB"%(len(rows),tot))
for r in rows[:int(sys.argv[2])]: print("%7.1f MiB  t=%+6.1f s %s:%s"%(r[0],r[3],r[1],r[2]))
