"""Strict subset of Intel OMF as emitted by the pinned BCC32 compiler.

Unsupported record/fixup forms fail closed. No relocation bytes are masked.
"""
from dataclasses import dataclass
from pathlib import Path

class OmfError(ValueError): pass

class Reader:
    def __init__(self,b): self.b=b; self.p=0
    def take(self,n):
        if n<0 or self.p+n>len(self.b): raise OmfError('truncated field')
        v=self.b[self.p:self.p+n];self.p+=n;return v
    def uint(self,n): return int.from_bytes(self.take(n),'little')
    def index(self):
        v=self.uint(1)
        return ((v&127)<<8)|self.uint(1) if v&128 else v
    def name(self): return self.take(self.uint(1)).decode('ascii')
    def more(self): return self.p<len(self.b)

def read_obj(path):
    raw=path if isinstance(path,bytes) else Path(path).read_bytes();r=Reader(raw)
    names=[''];externals=[''];segments={};publics={};fixups=[];last=None;ended=False
    while r.more():
        start=r.p;k=r.uint(1);n=r.uint(2)
        if n<1: raise OmfError('empty record')
        payload=r.take(n);record=raw[start:r.p]
        # OMF explicitly permits zero as the omitted checksum marker.
        if payload[-1] and sum(record)&255: raise OmfError('bad OMF checksum')
        b=Reader(payload[:-1]);w=4 if k&1 else 2
        if k in (0x80,0x82,0x88): pass
        elif k==0x96:
            while b.more(): names.append(b.name())
        elif k in (0x98,0x99):
            attr=b.uint(1)
            if attr>>5==0: raise OmfError('absolute segment unsupported')
            size=b.uint(w);ni=b.index();ci=b.index();oi=b.index()
            segments[len(segments)+1]=dict(name=names[ni],class_name=names[ci],size=size,
                data=bytearray(size),coverage=bytearray(size),attr=attr)
        elif k==0x9a:
            b.index()
            while b.more():
                if b.uint(1)!=0xff: raise OmfError('unsupported group component')
                b.index()
        elif k in (0x8c,0xb4):
            while b.more(): externals.append(b.name()); b.index()
        elif k in (0x90,0x91,0xb6,0xb7):
            group=b.index();seg=b.index()
            if not seg: raise OmfError('absolute PUBDEF unsupported')
            while b.more():
                name=b.name();off=b.uint(w);b.index()
                if name in publics: raise OmfError('duplicate PUBDEF')
                publics[name]=(seg,off)
        elif k in (0xa0,0xa1,0xa2,0xa3):
            seg=b.index();off=b.uint(w)
            if k in (0xa2,0xa3):
                def expand():
                    repeat=b.uint(w);count=b.uint(2)
                    content=b''.join(expand() for _ in range(count)) if count else b.take(b.uint(1))
                    if repeat*len(content)>16777216:raise OmfError('oversized LIDATA')
                    return content*repeat
                chunks=[]
                while b.more():chunks.append(expand())
                chunk=b''.join(chunks)
            else:chunk=b.take(len(b.b)-b.p)
            s=segments[seg]
            if off+len(chunk)>s['size']: raise OmfError('LEDATA outside SEGDEF')
            if any(s['coverage'][off:off+len(chunk)]): raise OmfError('overlapping LEDATA')
            s['data'][off:off+len(chunk)]=chunk;s['coverage'][off:off+len(chunk)]=b'\x01'*len(chunk)
            last=(seg,off,len(chunk))
        elif k in (0x9c,0x9d):
            if last is None: raise OmfError('FIXUPP without LEDATA')
            while b.more():
                first=b.uint(1)
                if not first&128: raise OmfError('threaded FIXUPP unsupported')
                loc=(first>>2)&15;at=((first&3)<<8)|b.uint(1);fd=b.uint(1)
                if fd&0x88: raise OmfError('threaded fixup unsupported')
                fm=(fd>>4)&7
                frame=b.index() if fm<=2 else (b.uint(2) if fm==3 else None)
                if fm!=5: raise OmfError('unsupported frame method; expected target frame')
                tm=fd&3;ti=b.index();disp=0 if fd&4 else b.uint(w)
                if loc!=9 or tm not in (0,2): raise OmfError(f'unsupported fixup {loc}/{tm}')
                if tm==2 and not 0<ti<len(externals):raise OmfError('bad external index')
                if tm==0 and ti not in segments:raise OmfError('bad segment target index')
                if at+4>last[2]: raise OmfError('fixup crosses LEDATA')
                fixups.append(dict(segment=last[0],offset=last[1]+at,absolute=bool(first&64),
                    target_method=tm,target=externals[ti] if tm==2 else ti,
                    displacement=disp,frame_method=fm,frame=frame))
        elif k in (0x8a,0x8b):
            ended=True
            if r.more(): raise OmfError('trailing records after MODEND')
        else: raise OmfError(f'unsupported record {k:02x}')
    if not ended: raise OmfError('missing MODEND')
    seen=set()
    for f in fixups:
        for i in range(4):
            key=(f['segment'],f['offset']+i)
            if key in seen: raise OmfError('overlapping fixups')
            seen.add(key)
    return dict(publics=publics,segments=segments,fixups=fixups)
