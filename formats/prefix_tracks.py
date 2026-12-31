"""usage: python prefix_tracks.py <in.omf> <new.omf> <prefix>
Copies an OMF and puts <prefix> in front of every audio track name on the timeline. The time code track keeps its name."""
import sys,os,struct
from omf_container import load,names,write
src,out,pre=sys.argv[1:4]
if os.path.exists(out): sys.exit('refused: output already exists: '+out)
A=load(open(src,'rb').read()); r={v[1].replace('OMFI:',''):k for k,v in names(A).items()}
def key(i,n): return next((k for k in A[i] if k[0]==r.get(n)),None)
def val(i,n): return A[i][key(i,n)].d
u=lambda b:struct.unpack('<I',b)[0]; ar=lambda b:struct.unpack_from('<%dI'%((len(b)-2)//4),b,2)
F={i:{k:(v.d,v.ref) for k,v in o.items()} for i,o in A.items()}; n=0
for m in ar(val(1,'HEAD:Mobs')):
    if val(m,'OOBJ:ObjClass')!=b'CMOB': continue
    for s in ar(val(m,'MOBJ:Slots')):
        if val(u(val(s,'MSLT:Segment')),'OOBJ:ObjClass')==b'TCCP': continue
        t=u(val(s,'MSLT:TrackDesc')); k=key(t,'TRKD:TrackName'); F[t][k]=(pre.encode()+F[t][k][0],F[t][k][1]); n+=1
write(out,F); print('renamed',n,'tracks')