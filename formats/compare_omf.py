"""usage: python compare_omf.py <a.omf> <b.omf> [audio folder]  lists every stored value that differs"""
import sys,os,struct
from omf_container import load,names
A,B=[load(open(p,'rb').read()) for p in sys.argv[1:3]]; N=names(A); pn=lambda p:N.get(p,(0,'container property %d'%p))[1]
print('objects',len(A),len(B),'same ids',set(A)==set(B)); print('values',sum(map(len,A.values())),sum(map(len,B.values())))
nm=0
for i in sorted(set(A)|set(B)):
    a,b=A.get(i,{}),B.get(i,{})
    for k in {**a,**b}:
        x=(a[k].d,a[k].ref) if k in a else None; y=(b[k].d,b[k].ref) if k in b else None
        if x!=y:
            print('DIFF',i,pn(k[0]),x,'->',y); nm+=pn(k[0]).endswith('TrackName')
print('track name differences',nm)
if len(sys.argv)>3:
    have={f.lower() for f in os.listdir(sys.argv[3])}; want=[v.d.rstrip(b'\0').decode() for o in B.values() for (p,t),v in o.items() if pn(p).endswith('MACL:FileName')]
    print('audio links',len(want),'missing in folder',[w for w in want if w.lower() not in have][:10])