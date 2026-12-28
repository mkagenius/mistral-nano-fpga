"""Offline GGUF v3 directory audit. Does not read payloads or certify a model.
See https://github.com/ggml-org/ggml/blob/master/docs/gguf.md and
https://github.com/ggml-org/llama.cpp/blob/master/ggml/include/ggml.h .
"""
import argparse,io,json,struct
from collections import Counter
from pathlib import Path
FORMATS={2:'q4_0',8:'q8_0',16:'iq2_xxs'}
NUMBERS={v:k for k,v in FORMATS.items()}
WIDTH={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
def inventory(file):
    file.seek(0,2)
    extent=file.tell()
    file.seek(0)
    def get(length):
        if length>extent-file.tell():raise ValueError('Truncated directory')
        x=file.read(length)
        if len(x)!=length:raise ValueError('Truncated directory')
        return x
    def skip(length):
        if length>extent-file.tell():raise ValueError('Truncated metadata')
        file.seek(length,1)
    def u32():return int.from_bytes(get(4),'little')
    def u64():return int.from_bytes(get(8),'little')
    def name():
        n=u64()
        if n>65535:raise ValueError('Unexpected key or tensor name length')
        return get(n).decode('utf8')
    def field(kind,depth=0):
        if depth>8:raise ValueError('Unsupported metadata nesting')
        if kind in WIDTH:skip(WIDTH[kind])
        elif kind==8:skip(u64())
        elif kind==9:
            elem,length=u32(),u64()
            if elem in WIDTH:skip(length*WIDTH[elem])
            else:
                if length>10000000:raise ValueError('Unsupported metadata count')
                for _ in range(length):field(elem,depth+1)
        else:raise ValueError('Unsupported metadata value type')
    if get(4)!=b'GGUF' or u32()!=3:raise ValueError('Expected little-endian GGUF v3')
    nt,nk=u64(),u64()
    if max(nt,nk)>1000000:raise ValueError('Unexpected header size')
    info={}
    for _ in range(nk):
        key,kind=name(),u32()
        if key=='general.architecture' and kind==8:info[key]=name()
        elif key in ('split.count','split.no') and kind in (0,2,4,10):
            info[key]=int.from_bytes(get(WIDTH[kind]),'little')
        else:field(kind)
    tensors={}
    for _ in range(nt):
        key,nd=name(),u32()
        if key in tensors or not 1<=nd<=4:raise ValueError('Unexpected tensor directory')
        dims=tuple(u64() for i in range(nd))
        t=u32()
        offset=u64()
        if min(dims)<=0:raise ValueError('Empty tensor')
        tensors[key]=(dims,t,offset)
    return info,tensors

def required():
    rows=json.loads((Path(__file__).resolve().parent/'logs/forward-wide.json').read_text())['matrix_events']
    items={('input','embedding'):((3072,262144),8)}
    for layer,name,fmt,n,m,*_ in rows:
        shape=(m,n)
        if name.startswith('expert-'):
            name='expert-'+name.split('-')[-1]
            shape+=(512,)
        items[layer,name]=(shape,NUMBERS[fmt])
    assert len(items)==486
    return items
def summarize(items):
    expected=Counter(required().values())
    observed=Counter((dims,kind) for dims,kind,_ in items.values())
    missing=expected-observed
    def describe(p):
        return [dict(dims=list(shape),type=FORMATS[kind],count=count) for (shape,kind),count in sorted(p.items())]
    others=Counter(kind for (dims,kind,_offset) in items.values() if len(dims)>1 and kind not in FORMATS)
    return dict(total_directory_entries=len(items),expected_large_matrices=expected.total(),
            missing_exact_shape_and_type_count=missing.total(),missing=describe(missing),
            other_matrix_type_ids=dict(sorted(others.items())),
            interpretation='Counts ignore names and offsets. Missing shapes or types require review or conversion. A matching count cannot establish compatibility. No tensor payload or output was tested.')
def self_test():
    def pack(fmt,*x):return struct.pack('<'+fmt,*x)
    def string(v):return pack('Q',len(v))+v
    def fixture(items):
        h=b'GGUF'+pack('IQQ',3,len(items),3)
        h+=string(b'general.architecture')+pack('I',8)+string(b'nemochonk')
        h+=string(b'tokens')+pack('IIQ',9,8,2)+string(b'hi')+string(b'bye')
        h+=string(b'scores')+pack('IIQff',9,6,2,1.,2.)
        for i,(shape,t) in enumerate(items.values()):
            h+=string(str(i).encode())+pack('I',len(shape))+pack('Q'*len(shape),*shape)+pack('IQ',t,i*32)
        return h
    items=required()
    raw=fixture(items)
    meta,d=inventory(io.BytesIO(raw))
    assert meta['general.architecture']=='nemochonk' and summarize(d)['missing_exact_shape_and_type_count']==0
    key=next(k for k,(s,t) in items.items() if t==16)
    items[key]=(items[key][0],18)
    result=summarize(inventory(io.BytesIO(fixture(items)))[1])
    assert result['missing_exact_shape_and_type_count']==1 and result['other_matrix_type_ids']=={18:1}
    try:inventory(io.BytesIO(raw[:-1]))
    except ValueError:pass
    else:raise AssertionError('Incomplete headers should fail')
    print('PASS synthetic GGUF directories with 486 expected tensors, 1 format change and 1 truncated header.')
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--test',action='store_true')
    ap.add_argument('files',type=Path,nargs='*')
    args=ap.parse_args()
    if args.test:self_test()
    elif not args.files:ap.error('Specify a local GGUF file or all shards in order')
    else:
        all_tensors={};entries=[]
        for path in args.files:
            with path.open('rb') as f:meta,tensors=inventory(f)
            if all_tensors.keys()&tensors.keys():raise ValueError('Duplicate tensor across shards')
            entries.append(meta)
            all_tensors.update(tensors)
        if any(x.get('split.count',len(entries))!=len(entries) for x in entries):
            raise ValueError('Include every shard')
        print(json.dumps(dict(metadata=entries,**summarize(all_tensors)),indent=2))
