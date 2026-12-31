"""Run Pro Tools' own AAF import code (PtAAF.dll) on ONE AAF, in this process.

python aaf_pt_check.py "<copy of a file.aaf>"
Use a COPY, never an original. It only loads Avid's DLLs; nothing of Pro Tools is changed.
Good: every step says ok, no THROW, FAILED, EXC or HANG. A plain pyaaf2 file fails at Open.
It does not read the sound samples and is no proof that Pro Tools itself opens the file.
"""
import ctypes as C,sys,os,struct,threading,time
from ctypes import wintypes as W
def load(p):
    d=open(p,'rb').read(); pe=struct.unpack_from('<I',d,60)[0]; n=struct.unpack_from('<H',d,pe+6)[0]; oh=struct.unpack_from('<H',d,pe+20)[0]
    secs=[struct.unpack_from('<8sIIII',d,pe+24+oh+40*i) for i in range(n)]
    def off(r):
        for s in secs:
            if s[2]<=r<s[2]+max(s[1],s[3]): return r-s[2]+s[4]
    def z(r): o=off(r); return d[o:d.index(b'\0',o)].decode('latin1')
    return d,pe,off,z
def imports(p):
    d,pe,off,z=load(p); r=struct.unpack_from('<I',d,pe+24+112+8)[0]; out={}
    if not r: return out
    o=off(r)
    while True:
        a,_,_,nm,ft=struct.unpack_from('<5I',d,o)
        if not nm: return out
        t=off(a or ft); L=[]
        while True:
            v=struct.unpack_from('<Q',d,t)[0]
            if not v: break
            L.append('#%d'%(v&0xffff) if v>>63 else z(v+2)); t+=8
        out[z(nm)]=L; o+=20
def exports(p):
    d,pe,off,z=load(p); r=struct.unpack_from('<I',d,pe+24+112)[0]
    if not r: return []
    ex=off(r); n=struct.unpack_from('<I',d,ex+24)[0]; na=off(struct.unpack_from('<I',d,ex+32)[0])
    return [z(struct.unpack_from('<I',d,na+4*i)[0]) for i in range(n)]
def start(where,sec=5):
    k=C.WinDLL('kernel32'); tid=k.GetCurrentThreadId(); k.OpenThread.restype=C.c_void_p
    k.SuspendThread.argtypes=k.ResumeThread.argtypes=[C.c_void_p]; k.GetThreadContext.argtypes=[C.c_void_p,C.c_void_p]
    def run():
        time.sleep(sec); h=k.OpenThread(0x1FFFFF,0,tid); raw=C.create_string_buffer(1232+16); a=(C.addressof(raw)+15)&~15
        C.cast(a+0x30,C.POINTER(C.c_uint32))[0]=0x10001F
        k.SuspendThread(h); ok=k.GetThreadContext(h,a); rsp=C.cast(a+0x98,C.POINTER(C.c_uint64))[0]; rip=C.cast(a+0xf8,C.POINTER(C.c_uint64))[0]; b=C.create_string_buffer(12000); n=C.c_size_t(); k.ReadProcessMemory.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        for L in (12000,8000,4000,2400,1600,800):
            if k.ReadProcessMemory(-1,rsp,b,L,C.byref(n)): break
        s=b.raw[:L]; k.ResumeThread(h)
        fr=[w for w in map(where,struct.unpack('<%dQ'%(len(s)//8),s)) if '.dll' in w and 'python' not in w and 'libffi' not in w]
        print('HANG at',where(rip),fr[:40],flush=True); import os; os._exit(3)
    threading.Thread(target=run,daemon=True).start()
B='C:\\Program Files\\Avid\\Pro Tools\\'; os.add_dll_directory(B)
k=C.WinDLL('kernel32'); k.GetModuleHandleExW.argtypes=[W.DWORD,C.c_void_p,C.POINTER(C.c_void_p)]; k.GetModuleFileNameW.argtypes=[C.c_void_p,C.c_wchar_p,W.DWORD]
def where(a):
    m=C.c_void_p()
    if not k.GetModuleHandleExW(6,a,C.byref(m)): return hex(a or 0)
    b=C.create_unicode_buffer(500); k.GetModuleFileNameW(m,b,500); return '%s+%x'%(os.path.basename(b.value),a-m.value)
class ER(C.Structure): _fields_=[('code',W.DWORD),('fl',W.DWORD),('rec',C.c_void_p),('addr',C.c_void_p),('n',W.DWORD),('i',C.c_uint64*15)]
class EP(C.Structure): _fields_=[('r',C.POINTER(ER)),('c',C.c_void_p)]
log=[]
def asc(p):
    if not p or p<0x10000: return None
    b=C.create_string_buffer(300); n=C.c_size_t()
    k.ReadProcessMemory(C.c_void_p(-1),C.c_void_p(p),b,299,C.byref(n)); return b.value if n.value else None
@C.WINFUNCTYPE(C.c_long,C.POINTER(EP))
def veh(ep):
    r=ep[0].r[0]
    if r.code==0xE06D7363:
        o,ti,ib=r.i[1],r.i[2],r.i[3]; names=[]
        if ti:
            ct=C.cast(ti+12,C.POINTER(C.c_uint32))[0]+ib; n=C.cast(ct,C.POINTER(C.c_uint32))[0]
            for j in range(n):
                t=C.cast(ct+4+4*j,C.POINTER(C.c_uint32))[0]+ib; td=C.cast(t+4,C.POINTER(C.c_uint32))[0]+ib; names.append(asc(td+16).decode('latin1'))
        raw=C.string_at(o,64) if o else b''
        st=(C.c_void_p*40)(); n=k.RtlCaptureStackBackTrace(0,40,st,None)
        fr=[where(st[j]) for j in range(n)]; fr=[f for f in fr if any(x in f.lower() for x in('ptaaf','aafcoapi','cfnd','ffmt'))]
        strs=[asc(q) for q in struct.unpack('<8Q',raw)] if raw else []
        log.append((names,raw[:40].hex(' ',4),[s for s in strs if s],fr[:14])); print('  THROW',names,raw[:40].hex(' ',4),[s for s in strs if s and len(s)>2],'\n     ',fr[:12],flush=True)
    elif r.code in(0x40010006,): print('  DBG',asc(r.i[1]))
    elif r.code>=0x80000000:
        st=(C.c_void_p*40)(); n=k.RtlCaptureStackBackTrace(0,40,st,None); rsp=C.cast(ep[0].c+0x98,C.POINTER(C.c_uint64))[0]
        q=C.string_at(rsp,256); print('  EXC',hex(r.code),where(r.addr),[w for w in map(where,struct.unpack('<32Q',q)) if '.dll' in w][:6],flush=True)
    return 0
k.ReadProcessMemory.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
k.AddVectoredExceptionHandler.argtypes=[C.c_ulong,C.c_void_p]; k.AddVectoredExceptionHandler(1,C.cast(veh,C.c_void_p))
C.windll.ole32.CoInitialize(None)
co=C.WinDLL(B+'AAFCOAPI.dll'); cf=C.WinDLL(B+'CFnd.dll'); ff=C.WinDLL(B+'FFmt.dll'); pt=C.WinDLL(B+'PtAAF.dll')
def fn(d,n,res=C.c_void_p,*a): f=getattr(d,n); f.restype=res; f.argtypes=list(a); return f
V=C.c_void_p
def sstr(s):
    s=s.encode(); b=C.create_string_buffer(s+b'\0'*32); m=C.create_string_buffer(64)
    if len(s)<16: C.memmove(m,s+b'\0',len(s)+1); struct.pack_into('<QQ',m,16,len(s),15)
    else: struct.pack_into('<Q',m,0,C.addressof(b)); struct.pack_into('<QQ',m,16,len(s),len(s)+8)
    m._k=b; return m
def rstr(m):
    n,c=struct.unpack_from('<QQ',m,16)
    return bytes(m[:n]) if c<16 else C.string_at(struct.unpack_from('<Q',m,0)[0],min(n,500))
def step(name,f,*a):
    try: r=f(*a); print(name,'ok',r if isinstance(r,(int,bool,type(None))) else ''); return r
    except OSError as e: print(name,'FAILED',e); return 'x'
if __name__=='__main__':
    start(where,15)
    p=os.path.abspath(sys.argv[1]); print('=====',os.path.basename(p))
    for d,n in((cf,'?Init@Sys_AtomicSTLAllocatorBase@@SAXXZ'),(cf,'?Init@Sys_DelayedDeletionObject@@SAXXZ'),(cf,'?Init@Sys_Clock@@SAXXZ'),(cf,'?Init@Sys_Utils@@SAXXZ'),(cf,'?SetPlatformDependentMethods@Sys_FileLocWin32@@SAXXZ'),(cf,'?Init@Sys_VolumeImpl@@SAXXZ'),(cf,'?Init@Sys_Volume@@SAXXZ'),(cf,'?Initialize@Sys_FileType@@SAXXZ'),(ff,'?Init@FFmt_Init@@SAXXZ'),(pt,'?Init@PtAAF_Init@@SAXXZ')): step(n,fn(d,n,None))
    loc=C.create_string_buffer(512); step('loc',fn(cf,'??0Sys_FileLoc@@QEAA@AEBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@Z',V,V,V),loc,sstr(p))
    l2=C.create_string_buffer(512); fn(cf,'??0Sys_FileLoc@@QEAA@AEBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@Z',V,V,V)(l2,sstr(B+'AAFCOAPI.dll'))
    if len(sys.argv)<4: step('Initialize',fn(pt,'?Initialize@AAF_File@@SA_NAEBVSys_FileLoc@@@Z',C.c_bool,V),l2)
    step('IsAAFFile',fn(pt,'?IsAAFFile@AAF_File@@SA_NAEBVSys_FileLoc@@@Z',C.c_bool,V),loc)
    ref=C.create_string_buffer(64); step('Open',fn(pt,'?Open@AAF_File@@SA?AV?$Cmn_AliasedRefCountPtr@VIop_File@@PEAV1@VIop_File_ForwardDeclarationHack@@@@AEBVSys_FileLoc@@@Z',V,V,V),ref,loc)
    this=struct.unpack_from('<Q',ref,0)[0]; import re as _r
    names={}
    for n in exports(B+'PtAAF.dll'):
        m=_r.match(r'\?(\w+)@AAF_File@@U',n)
        if m: names[m[1]]=n
    new=C.WinDLL('msvcr120')['??2@YAPEAX_K@Z']; new.restype=V; new.argtypes=[C.c_size_t]
    def lst():
        h=new(64); C.memset(h,0,64); struct.pack_into('<QQ',(C.c_char*16).from_address(h),0,h,h); b=C.create_string_buffer(32); struct.pack_into('<Q',b,0,h); return b
    def st():
        h=new(64); C.memset(h,0,64); struct.pack_into('<QQQ',(C.c_char*24).from_address(h),0,h,h,h); C.memset(h+24,1,2); b=C.create_string_buffer(32); struct.pack_into('<Q',b,0,h); return b
    G=lambda n,res,*a:(lambda *x: step(n,fn(pt,names[n],res,V,*a),this,*x))
    for n in('GetDescription','GetProjectTypeString','GetPrimaryMobName'):
        b=C.create_string_buffer(64); r=G(n,V,V)(b)
        if r!='x': print('      ',rstr(b)[:80])
    for n in('GetFileType','GetPrimaryMobType','GetPrimaryMobAppCode','GetTimeCodeFormat','GetEditRate','GetAudioSampleRate','GetVideoFormat'): G(n,C.c_int)()
    G('GetAudioBitDepth',C.c_short)()
    a=C.create_string_buffer(64); q=C.create_string_buffer(64); G('GetStartFrame',C.c_int64,V,V)(None,None); print('      rate',a.raw[:8].hex())
    for n in('GetAudioMediaTypes','GetAudioSampleRateList','GetAudioBitDepthList'):
        b=st(); G(n,None,V)(b); h,sz=struct.unpack_from('<QQ',b,0); root=C.c_uint64.from_address(h+8).value; print('      count',sz,'first',C.c_int.from_address(root+28).value if sz else '-')
    G('ContainsEmbeddedAudioMedia',C.c_bool)(); G('ContainsEmbeddedVideoMedia',C.c_bool)()
    b=lst(); G('GetEmbeddedFileIDs',None,V)(b); print('      count',struct.unpack_from('<Q',b,8)[0])
    v=C.create_string_buffer(64); G('GetTrackDescriptions',None,V)(v); x,y=struct.unpack_from('<QQ',v,0); print('      bytes',y-x)
    v=C.create_string_buffer(64); w=C.create_string_buffer(64); G('ReadSequences',None,V,V)(v,w); x,y=struct.unpack_from('<QQ',v,0); print('      bytes',y-x)
    sys.stdout.flush(); os._exit(0)
