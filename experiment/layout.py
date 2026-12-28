"""A concrete 24 GiB placement. Offload complete expert banks and input embedding."""
from model import n
import simulate
import json
from pathlib import Path
MIB=2**20
PAGE=4096
EEP=n.packed(n.L*n.F,'iq2_xxs')
PAIR=2*EEP
BANK=PAIR*n.E
EMB=n.packed(n.D,'q8_0')
MOE=[i for i,(_,ff) in enumerate(n.LAYERS) if ff=='E']
SSD=[3,13,23,33]
PS=[5,9,14,19,24,29,34]
PL=[i for i in MOE if i not in SSD+PS]
assert len(PL)==17 and set(SSD+PL+PS)==set(MOE)
def location(i):
    if i in SSD:return 'SSD'
    if i in PS:return 'PS'
    return 'PL'
def align(n,a=PAGE):return ((n+a-1)//a)*a
def layout():
    js=simulate.workload('iq2',4096)
    cap,state,traffic,exp=simulate.inventory('iq2',4096)
    assert cap[1]==BANK*28 and cap[2]==n.V*EMB
    assert PAIR==396*PAGE and EMB==3264
    plan={}
    # These are offsets within each separate device, NOT physical AXI addresses.
    for dev,banks in [('PL',PL),('PS',PS),('SSD',SSD)]:
        allocations=[]
        used=0
        def reserve(name,size):
            nonlocal used
            used=align(used)
            allocations.append(dict(name=name,offset=used,bytes=size))
            used+=size
        if dev=='PS':
            reserve('OS and scratch',2**31)
            reserve('two 16 MiB staging buffers',32*MIB)
            reserve('one input row',PAGE)
        if dev=='PL':
            for j in js:
                if j.group==0:reserve(f'{j.layer}/{j.name}',j.capacity)
            reserve('additional staging',32*MIB)
        if dev=='SSD':
            reserve('input embedding with 4 KiB stride',n.V*PAGE)
        for i in banks: reserve(f'bank {i}',BANK)
        limit={'PS':8*2**30,'PL':16*2**30,'SSD':None}[dev]
        if limit:assert used<=limit
        plan[dev]={'capacity':limit,'used':used,'free':limit-used if limit else None,
                   'allocations':allocations}
    summary={'iq2_bytes':sum(cap)-state,'state_bytes':state,'bytes_per_pair':PAIR,
             'bank_bytes':BANK,'resident_expert_banks':len(PS+PL),
             'nvme_payload_per_step':PAIR*len(SSD)*n.K+PAGE,
             'offloaded_layers':SSD,'ps_layers':PS,'pl_layers':PL,
             'baseline_token_traffic':traffic,'pl_base':cap[0]}
    return dict(summary=summary,**plan)

if __name__=='__main__':
    obj=layout()
    for dev in ['PL','PS','SSD']:
        d=obj[dev]
        print(dev,'used MiB',round(d['used']/MIB,3),'free MiB',round(d['free']/MIB,3) if d['free'] else '-')
    print(obj['summary'])
    Path('logs/layout.json').write_text(json.dumps(obj,indent=1)+'\n')
