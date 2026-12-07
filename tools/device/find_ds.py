import subprocess,re,time,sys,struct
def sh(c,t=120): return subprocess.run(['adb','shell',c],capture_output=True,text=True,timeout=t).stdout
def shb(c,t=300): return subprocess.run(['adb','exec-out',c],capture_output=True,timeout=t).stdout
def pid():
    o=sh('pidof dji_glasses').split(); return o[0] if o else None
p=pid()
print('pid',p, flush=True)
if not p: sys.exit(1)
def sym(n):
    o=sh(f'/data/local/tmp/g3inject --sym {p} {n}'); m=re.search(r'dlsym=([0-9a-f]+)',o); return int(m.group(1),16) if m else None
def call(fn,*a):
    o=sh(f'/data/local/tmp/g3inject --call {p} {hex(fn)} '+' '.join(hex(x) for x in a)); m=re.search(r'call ret=([0-9a-f]+)',o); return int(m.group(1),16) if m else None
D=sym('__vmt_DuStatusMenuUavSwitchItemMenuDataSource')
S=sym('DuStatusMenuUavSwitchItemMenuDataSource_Size')
A=sym('DuStatusMenuUavSwitchItemMenuDataSource_At')
print('desc',hex(D) if D else None,'Size',hex(S) if S else None,'At',hex(A) if A else None, flush=True)
if not D: sys.exit(2)
want=struct.pack('<Q',D)
maps=sh(f'cat /proc/{p}/maps')
regions=[]
for line in maps.splitlines():
    m=re.match(r'([0-9a-f]+)-([0-9a-f]+)\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s*(.*)',line)
    if not m: continue
    start=int(m.group(1),16); end=int(m.group(2),16); perms=m.group(3); path=m.group(5).strip()
    if 'w' not in perms: continue
    size=end-start
    if size<=0 or size>(768<<20): continue
    regions.append((start,end,path,perms))
print('rw regions',len(regions),'total MB',sum(e-s for s,e,_,_ in regions)//(1<<20), flush=True)
hits=[]
CH=8<<20
for start,end,path,perms in regions:
    off=0
    while off<end-start:
        n=min(CH,end-start-off)
        raw=shb(f'/data/local/tmp/g3inject --read {p} {hex(start+off)} {hex(n)}')
        if not raw: break
        pos=0
        while True:
            i=raw.find(want,pos)
            if i<0: break
            if i%8==0 or True:
                hits.append(start+off+i)
            pos=i+1
        off+=len(raw)
print('hits',len(hits),[hex(h) for h in hits[:12]], flush=True)
if not hits: sys.exit(3)
# validate via At(ds,0) then trigger our ANALOG row at index==count
for h in hits[:12]:
    r0=call(A,h,0)
    print('At(ds,0) ds',hex(h),'->',hex(r0) if r0 else None, flush=True)
    if r0:
        r1=call(A,h,10)
        print('At(ds,10) ->',hex(r1) if r1 else None, flush=True)
        print('switch log:', sh('tail -6 /data/local/tmp/odji/analog-switch.log').strip(), flush=True)
        break
