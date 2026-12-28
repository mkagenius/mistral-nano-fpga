"""Two-controller, tiled, single-token decode simulator. Standard library only."""
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path
from functools import lru_cache
import math
import json
import argparse
import csv
from design import (CFG, D, V, E, K, L, F, H, Q, Z, R, NH, HD, IH, ID, TOP, DENSE,
                    CONV, LAYERS, GIB, MIXES, packed)

# Processor memory GiB, fabric memory GiB, peak decimal GB/s in the same order.
BOARDS = {24:(8,16,9.600,14.928),40:(8,32,9.600,14.928),64:(32,32,14.928,14.928)}
# peak / sustained -> assume the two buses make independent progress
PHASES = ('GDP','Sparse attention','Dense FFN','Routing + shared','Routed experts','Vocabulary')
GROUPS = ('hot','experts','embedding')
TILE = 32768
RESERVE = 2*GIB
LAUNCH = 96             # cycles per event
CLOCK = 250_000_000     # nominal, independent of DRAM clock
CACHE_BYTES = 2         # FP16 K, V and index keys
STATE_BYTES = 4         # FP32 GDP and conv history
def up(x): return math.ceil(x)
def align(n): return (n+63)//64*64

@dataclass(frozen=True)
class Job:
    layer: int
    name: str
    phase: int
    group: int
    capacity: int
    traffic: int
    macs: int
    unpack: int
    tiles: int

@dataclass(frozen=True)
class Spec:
    mix: str='iq2'
    board: int=40
    context: int=4096             # tokens including the current token
    efficiency: int=70
    mac_lanes: int=256            # sustained MACs per clock
    unpack_lanes: int=256         # scalar weights decoded per clock
    layout: str='hot'
    reserve_gib: float=RESERVE/GIB
    peak_ps: float=0              # zero uses preset
    peak_pl: float=0
    def __post_init__(self):
        if self.mix not in MIXES or self.board not in BOARDS or self.layout not in ('hot','capacity'):
            raise ValueError('unknown profile')
        if not (1<=self.context<=CFG.get('max_position_embeddings',1048576)):
            raise ValueError('context must be 1..1048576')
        if not (0<self.efficiency<=100 and self.mac_lanes>=1 and self.unpack_lanes>=1):
            raise ValueError('invalid throughput setting')
        if not 0<=self.reserve_gib<BOARDS[self.board][0]:
            raise ValueError('reserve must fit in processor RAM')
        if not all(math.isfinite(x) and 0<=x<=10000 for x in (self.peak_ps,self.peak_pl)):
            raise ValueError('invalid peak bandwidth')

@lru_cache(maxsize=64)
def workload(mix,context):
    """Allocate all expert matrices. Fetch only the selected pairs on each token."""
    routed,main,head=MIXES[mix]
    jobs=[]
    def put(name,storage,traffic,macs=0,unpack=0,group=0):
        tiles=max(1,up(max(macs,unpack)/TILE))
        jobs.append(Job(i,name,phase,group,storage,traffic,macs,unpack,tiles))
    def mm(name,n,m,fmt=main,mult=1,group=0,read=True):
        count=n*m
        b=packed(count,fmt)
        put(name,b*mult,b if read else 0,count if read else 0,count if read else 0,group)
    i=-1
    phase=5
    put('embedding-1',packed(D*V,head),packed(D,head),0,D,2)
    for i,(op,ff) in enumerate(LAYERS):
        phase=0 if op=='M' else 1
        aux=(D+15)*4  # RMS gain and stream read, write, mix
        if op=='M':
            for name,n in [('q',H*Q),('k',H*Q*R),('v',H*Z*R),('beta',R*H),('alpha',H),('gate',H*Z)]:
                mm(name,n,D)
            aux+=(4*CONV+2*H+H*Z)*4
            state=(H*Q*Z+3*CONV)*STATE_BYTES
            work=(2*R+1)*H*Q*Z+4*CONV
            put('recurrent state + conv',state,2*state,work)
            mm('o',D,H*Z)
        else:
            for name,n in [('q',NH*HD),('k',HD),('v',HD),('ik',ID)]:
                mm(name,n,D)
            aux+=(D+ID)*2*4
            sparse=context>TOP
            mm('iq',IH*ID,D,read=sparse)
            mm('iw',IH,D,read=sparse)
            # Cache contains the current row. Count an append and a full relevant read.
            cache=context*(2*HD+ID)*CACHE_BYTES
            seen=min(TOP,context)
            io=(seen*2*HD+(context*ID if sparse else 0)+2*HD+ID)*CACHE_BYTES
            work=2*NH*HD*seen+(IH*ID*context if sparse else 0)
            put('attention state',cache,io,work)
            mm('o',D,NH*HD)
        put('attention parameters',aux,aux)
        if not ff: continue
        phase=2 if ff=='-' else 3
        aux=(D+15)*4
        if ff=='-':
            mm('dense-up',DENSE,D)
            mm('dense-down',D,DENSE)
        else:
            aux+=(D+L+E+3)*4
            mm('router',E,D)
            mm('latent-in',L,D)
            phase=4
            # Ten distinct selected IDs. All experts have the same dimensions.
            for slot in range(K):
                copies=E if slot==0 else 0
                mm(f'slot-{slot}-up',F,L,routed,copies,1)
                mm(f'slot-{slot}-down',L,F,routed,copies,1)
            phase=3
            mm('shared-up',F,D)
            mm('shared-down',D,F)
            mm('latent-out',D,L)
        put('ffn parameters',aux,aux)
    i=len(LAYERS)
    phase=5
    put('output norm',(D+3)*4,(D+3)*4)
    mm('output',V,D,head)
    return tuple(jobs)

def placement(capacity,available,peaks,layout):
    """Balance the often-read matrices across controllers before storing cold data."""
    if sum(capacity)>sum(available): return None
    if layout=='capacity': return [available[0]/sum(available)]*len(capacity)
    left,right=available
    fractions=[]
    target=peaks[0]/sum(peaks)
    for amount in capacity:
        a=min(left,max(round(amount*target),amount-right))
        left-=a
        right-=amount-a
        fractions.append(a/amount)
    return fractions

def price_event(j,share,bw,mac,unpack):
    """Double buffered tiles, overlapped load/unpack/MAC. Drain before next event."""
    if j.traffic==0: return 0,0,0,0,0
    t=j.tiles
    a=round(j.traffic*share)
    b=j.traffic-a
    # Distribute whole 64-byte beats across identical time slots, conservative rounding.
    mem=max(up(align(up(count/t))*CLOCK/(rate*1e9)) for count,rate in zip((a,b),bw))
    dec=up(j.unpack/(unpack*t))
    alu=up(j.macs/(mac*t))
    bottleneck=max(mem,dec,alu)
    cost=LAUNCH+mem+dec+alu+(t-1)*bottleneck
    return cost,mem*t,dec*t,alu*t,a

@lru_cache(maxsize=64)
def inventory(mix,context):
    js=workload(mix,context)
    capacity=[sum(j.capacity for j in js if j.group==g) for g in range(3)]
    state=sum(j.capacity for j in js if j.name in ('attention state','recurrent state + conv'))
    traffic=sum(j.traffic for j in js)
    routed=sum(j.traffic for j in js if j.group==1)
    return capacity,state,traffic,routed

def run(s,keep_trace=False):
    js=workload(s.mix,s.context)
    capacity,state,traffic,routed=inventory(s.mix,s.context)
    ps,pl,p0,p1=BOARDS[s.board]
    peak=(s.peak_ps or p0,s.peak_pl or p1)
    rate=[x*s.efficiency/100 for x in peak]
    reserve=round(s.reserve_gib*GIB)
    free=[ps*GIB-reserve,pl*GIB]
    split=placement(capacity,free,peak,s.layout)
    out=dict(**asdict(s),weights_bytes=sum(capacity)-state,state_bytes=state,
        required_bytes=sum(capacity)+reserve,spare_bytes=sum(free)-sum(capacity),
        traffic_bytes=traffic,routed_bytes=routed,fit=split is not None,
        sustained_gbs=sum(rate),ps_share=split,ps_bytes=None,pl_bytes=None,
        cycles=None,ms=None,tps=None,phase_ms=None,limited_ms=None)
    trace=[]
    if split is None: return out,trace
    phase=[0]*len(PHASES)
    limits=[0]*4
    ps_traffic=0
    total=0
    for j in js:
        if not j.traffic: continue
        cyc,mem,dec,alu,a=price_event(j,split[j.group],rate,s.mac_lanes,s.unpack_lanes)
        if keep_trace:
            trace.append(dict(name=j.name,cat=PHASES[j.phase],ph='X',pid=1,tid=1,
                ts=total*1e6/CLOCK,dur=cyc*1e6/CLOCK,
                args=dict(layer=j.layer,bytes=j.traffic,macs=j.macs,tiles=j.tiles,
                          cycles=cyc,ps_bytes=a,pl_bytes=j.traffic-a)))
        total+=cyc
        ps_traffic+=a
        phase[j.phase]+=cyc
        costs=(mem,dec,alu)
        longest=max(costs)
        limits[costs.index(longest)]+=longest
        limits[3]+=cyc-longest
    out.update(cycles=total,ms=total*1e3/CLOCK,tps=CLOCK/total,ps_bytes=ps_traffic,
               pl_bytes=traffic-ps_traffic,phase_ms=[x*1e3/CLOCK for x in phase],
               limited_ms=[x*1e3/CLOCK for x in limits])
    return out,trace

def tracefile(s,path):
    o,t=run(s,True)
    if not o['fit']: raise ValueError('No fully resident schedule fits this board')
    Path(path).write_text(json.dumps({'traceEvents':t,'displayTimeUnit':'ms','experiment':o},separators=(',',':'))+'\n')

def sweep(path):
    rows=[]
    for mix in MIXES:
        for board in BOARDS:
            for ctx in [363,4096,16384,32768,131072]:
                for layout in ['hot','capacity']:
                    for efficiency in (60,70,84):
                        s=Spec(mix,board,ctx,efficiency,layout=layout)
                        o,_=run(s)
                        rows.append({k:v for k,v in o.items() if k not in ('phase_ms','limited_ms','ps_share')})
    with Path(path).open('w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def show(spec):
    o,_=run(spec)
    print(f"{spec.mix}   {spec.context:,} tokens including current   {spec.board} GiB")
    print(f"weights {o['weights_bytes']/GIB:.3f} GiB, state {o['state_bytes']/GIB:.3f} GiB, reserve {spec.reserve_gib:g} GiB")
    print(f"headroom {o['spare_bytes']/GIB:+.3f} GiB")
    if o['fit']:
        print(f"{o['traffic_bytes']/1e9:.3f} GB/step, {o['cycles']:,} modeled cycles, {o['ms']:.2f} ms, {o['tps']:.2f} simulated tok/s")
        for name,ms in zip(PHASES,o['phase_ms']): print(f"  {name:20} {ms:6.2f} ms")
    else: print('Does not fit resident. No rate is projected.')
    return o

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mix',choices=MIXES,default='iq2')
    p.add_argument('--board',choices=BOARDS,type=int,default=40)
    p.add_argument('--context',type=int,default=4096)
    p.add_argument('--efficiency',type=int,default=70)
    p.add_argument('--mac-lanes',type=int,default=256)
    p.add_argument('--unpack-lanes',type=int,default=256)
    p.add_argument('--layout',choices=['hot','capacity'],default='hot')
    p.add_argument('--reserve-gib',type=float,default=2)
    p.add_argument('--peak-ps',type=float,default=0,help='processor peak, GB/s')
    p.add_argument('--peak-pl',type=float,default=0,help='fabric peak, GB/s')
    p.add_argument('--trace',type=Path,help='write one Perfetto-compatible JSON trace')
    p.add_argument('--sweep',type=Path,help='write the standard 450-case CSV')
    opt=vars(p.parse_args())
    trace_path=opt.pop('trace')
    csv_path=opt.pop('sweep')
    try:
        s=Spec(**opt)
        show(s)
        if csv_path: sweep(csv_path)
        if trace_path: tracefile(s,trace_path)
    except ValueError as e:
        p.error(str(e))
