import subprocess, re, time, sys

def sh(c,t=90): return subprocess.run(['adb','shell',c],capture_output=True,text=True,timeout=t).stdout
def pid():
    o=sh('pidof dji_glasses').split(); return o[0] if o else None
def sym(p,n):
    o=sh(f'/data/local/tmp/g3inject --sym {p} {n}')
    m=re.search(r'dlsym=([0-9a-f]+)',o); return int(m.group(1),16) if m else None
def call(p,fn,*a):
    o=sh(f'/data/local/tmp/g3inject --call {p} {hex(fn)} '+' '.join(hex(x) for x in a))
    m=re.search(r'call ret=([0-9a-f]+)',o); return int(m.group(1),16) if m else None
def lines():
    o=sh('wc -l < /data/local/tmp/odji/analog-switch.log 2>/dev/null').strip()
    return int(o) if o.isdigit() else 0
def taillog(n=5): return sh(f'tail -{n} /data/local/tmp/odji/analog-switch.log').strip()

def fresh_inject():
    p=pid()
    if p: sh(f'kill -9 {p}')
    for _ in range(30):
        time.sleep(1); p=pid()
        if p: break
    if not p: return None
    time.sleep(9)
    p=pid()
    if not p: return None
    sh('rm -f /data/local/tmp/odji/DISABLED /data/local/tmp/odji/state /data/local/tmp/odji/analog-switch.log')
    sh(f'/data/local/tmp/g3inject {p} /data/local/tmp/odji/libodji_loader.so')
    time.sleep(4)
    q=pid()
    return q if q==p else q

def get_root(p):
    maps=sh(f'grep -m1 "libew_gls.so" /proc/{p}/maps')
    if not maps.strip(): return None
    base=int(maps.split('-')[0],16)
    getroot=sym(p,'EwGuiGetRootObject')
    if not getroot: return None
    for cand_ew in (base+0x6ac6008, base+0x6ce4008):
        r=call(p,getroot,cand_ew)
        if r and r not in (0,0xffffffffffffffff):
            return r
    return None

KEYS={'back':158,'enter':28,'up':103,'down':108,'left':105,'right':106,'esc':1,'menu':139,'home':102,'power':116}
def press(p,root,drive,name):
    code = int(name,16) if name.startswith('0x') else KEYS.get(name)
    if code is None: return None
    b=lines()
    call(p,drive,root,code,0,1); time.sleep(0.06); call(p,drive,root,code,0,0)
    time.sleep(0.7)
    a=lines()
    return b,a,pid()

seqs = [x.split(',') for x in sys.argv[1:]] or [['back'],['back','down'],['back','enter'],['back','down','enter'],['back','down','down','enter']]
p=None
for seq in seqs:
    for attempt in range(2):
        if p!=pid() or p is None:
            p=fresh_inject()
            print('injected pid',p)
        if not p: break
        print('--- seq',seq,'attempt',attempt+1,'on',p)
        root=get_root(p)
        print('root',hex(root) if root else None)
        if not root: time.sleep(2); continue
        drive=sym(p,'CoreRoot_DriveKeyboardHitting')
        ok=True
        for k in seq:
            r=press(p,root,drive,k)
            if r is None: continue
            b,a,cur=r
            print(f'  key {k}: lines {b}->{a} ui={cur}')
            if a>b: print('  LOG:',taillog(4).replace('\n',' | '))
            if cur!=p:
                print('  UI CHANGED'); ok=False; break
        if ok: break
    if p and pid()==p:
        pass
print('done')
