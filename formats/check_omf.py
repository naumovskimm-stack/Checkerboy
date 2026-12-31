"""usage: python check_omf.py <file.omf>  prints tracks, clips and links, counts broken references, tests a lossless round trip"""
import sys,os,tempfile
from omf_container import *
p=sys.argv[1]; d=open(p,'rb').read(); A=load(d); N=names(A)
r={v[1].replace('OMFI:',''):k for k,v in N.items()}
def gv(i,n):
    for (a,b),v in A[i].items():
        if a==r.get(n): return v
bad=0
for o in A.values():
    for v in o.values():
        if v.ref is None: continue
        if v.ref not in A: bad+=1; continue
        for x in A[v.ref].values():
            bad+=sum(struct.unpack_from('<II',x.d,j)[1] not in A for j in range(0,len(x.d),8))
print('objects',len(A),'broken references',bad)
ar=lambda b:struct.unpack_from('<%dI'%((len(b)-2)//4),b,2); u=lambda b:struct.unpack('<I',b)[0]; s=lambda v:v.d.rstrip(b'\0').decode('utf-8','replace') if v else ''
mob={gv(i,'MOBJ:MobID').d:i for i in ar(gv(1,'HEAD:Mobs').d)}
for i in mob.values():
    if gv(i,'OOBJ:ObjClass').d!=b'CMOB': continue
    print('timeline',s(gv(i,'MOBJ:Name')))
    for t in ar(gv(i,'MOBJ:Slots').d):
        q=u(gv(t,'MSLT:Segment').d); c=gv(q,'SEQU:Components')
        rate=struct.unpack('<ii',gv(t,'MSLT:EditRate').d); pos=0; L=[]
        for x in (ar(c.d) if c else []):
            k=gv(x,'OOBJ:ObjClass').d.decode(); n=u(gv(x,'CPNT:Length').d)
            if k=='TRAN': pos-=n; continue   # a transition overlaps its neighbours
            if k=='NEST':
                sc=ar(gv(x,'NEST:Slots').d)[0]; m=mob[gv(sc,'SCLP:SourceID').d]; L.append((s(gv(m,'MOBJ:Name')),pos,n))
            pos+=n
        print(repr(s(gv(u(gv(t,'MSLT:TrackDesc').d),'TRKD:TrackName'))),'%d clips'%len(L),'(name, start, length in samples)',L[:3])
f=os.path.join(tempfile.mkdtemp(),'rt.omf'); F={i:{k:(v.d,v.ref) for k,v in o.items()} for i,o in A.items()}; write(f,F); B=load(open(f,'rb').read())
print('round trip identical:',len(B)==len(A) and all({k:(v.d,v.ref) for k,v in B[i].items()}==F[i] for i in F if i!=1))
