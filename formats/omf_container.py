"""Read and write OMF 2.0 files (Bento container). Proven: Pro Tools imported a file written by write().
load(bytes) -> {object_id: {(property_id, type_id): V}}  V.d = bytes, V.ref = id of the reference-list object or None
write(path, {id: {(prop,type): (bytes, ref)}})  object 1 is the container itself and is rebuilt."""
import struct,collections
def toc(d):
    magic,flags,blk,maj,mn,off,size=struct.unpack('<8sHHHHII',d[-24:])
    t=d[off:off+size]; p=0; out=[]; ops=collections.Counter(); ob=pr=ty=gen=0
    u=lambda:struct.unpack_from('<I',t,p)[0]
    B=blk*1024
    while p<size:
        c=t[p]; q=p; p+=1; ops[c]+=1
        if c==1: ob,pr,ty=struct.unpack_from('<III',t,p); p+=12
        elif c==2: pr,ty=struct.unpack_from('<II',t,p); p+=8
        elif c==3: ty,=struct.unpack_from('<I',t,p); p+=4
        elif c==4: gen=u(); p+=4
        elif c in(5,6): o,l=struct.unpack_from('<II',t,p); p+=8; out.append((ob,pr,ty,'o' if c==5 else 'oc',o,l,gen,q))
        elif c==9 or c==10 or c==11 or c==12 or c==13 or c==14:
            if c==9: v=b''
            else: v=t[p:p+4]; p+=4
            out.append((ob,pr,ty,'i%d'%(c-9),v,min(c-9,4),gen,q))
        elif c==15: out.append((ob,pr,ty,'ref',u(),0,gen,q)); p+=4
        elif c==24: p=((q//B)+1)*B; 
        elif c==25: break
        elif c==0xff: continue
        else: raise Exception('op %d at %d: %s'%(c,q,t[max(0,q-24):q+24].hex(' ')))
    return out,ops,(flags,blk,maj,mn,off,size),t
class V:
    __slots__=('d','ref','ty','gen')
def load(d):
    E,ops,h,t=toc(d); O=collections.OrderedDict()
    for ob,pr,ty,k,a,l,gen,q in E:
        o=O.setdefault(ob,collections.OrderedDict()); v=o.get((pr,ty))
        if v is None: v=V(); v.d=b''; v.ref=None; v.ty=ty; v.gen=gen; o[(pr,ty)]=v
        if k=='ref': v.ref=a
        elif k in('o','oc'):
            if ob==1 and pr in(4,5): v.d=struct.pack('<II',a,l)
            else: v.d+=d[a:a+l]
        else: v.d+=a[:l]
    return O
def names(O):
    # global names: property 7? find string props of ids >=65536
    N={}
    for ob,o in O.items():
        for (pr,ty),v in o.items():
            if v.d[:5].lower()==b'omfi:' and pr<65536: N[ob]=(pr,v.d.rstrip(b'\0').decode())
    return N

def write(path,O):
    """O: id -> {(prop,type):(bytes, refobj|None)} ; id 1 container props rebuilt"""
    ids=sorted(O); seed=ids[-1]+1
    data=bytearray(); ent=[]   # (ob,pr,ty,ref,kind,payload)
    for ob in ids:
        for (pr,ty),v in sorted(O[ob].items()) if ob!=1 else O[ob].items():
            b,r=v[0],v[1]
            if ob==1 and pr==2: b=struct.pack('<I',seed)
            if ob==1 and pr in(4,5): ent.append((ob,pr,ty,None,'S%d'%pr,None)); continue
            if len(b)<=4: ent.append((ob,pr,ty,r,'I',b))
            else: ent.append((ob,pr,ty,r,'O',(len(data),len(b)))); data+=b
    while len(data)%4: data.append(0)
    toc=bytearray(); po=pp=None; fix={}; first=True; blk=0
    for ob,pr,ty,r,k,pl in ent:
        def enc(gen):
            u=bytearray()
            u+=struct.pack('<BIII',1,ob,pr,ty) if ob!=po else struct.pack('<BII',2,pr,ty)
            if gen:u+=struct.pack('<BI',4,1)
            if r is not None:u+=struct.pack('<BI',15,r)
            s=len(u)
            if k=='I':
                n=len(pl); u+=bytes([9+n])+(pl.ljust(4,b'\0') if n else b'')
            elif k=='O':u+=struct.pack('<BII',5,*pl)
            else:u+=struct.pack('<BII',5,0,0)
            return u,s
        u,s=enc(first)
        if len(toc)%1024+len(u)>1023 or len(toc)//1024!=(len(toc)+len(u)-1)//1024:
            toc.append(24)
            while len(toc)%1024: toc.append(255)
            first=True; u,s=enc(True)
        if k[0]=='S': fix[k]=len(toc)+s+1
        toc+=u; first=(len(toc)%1024==0); po=ob
    toc.append(24)
    while len(toc)%4 : toc.append(255)
    off=len(data); size=len(toc); tot=off+size+24
    struct.pack_into('<II',toc,fix['S4'],off,size); struct.pack_into('<II',toc,fix['S5'],0,tot)
    lab=struct.pack('<8sHHHHII',b'\xa4CM\xa5Hdr\xd7',257,1,2,0,off,size)
    open(path,'wb').write(data+toc+lab)
