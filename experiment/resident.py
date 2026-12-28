"""All-DRAM option using the same processor-facing matrix engine on 8 + 32 GiB."""
from link import Link,ProcessorStep,n,json,Path,time,np,Counter
import sys
from layout import align,BANK,PAIR,EEP,MOE,PAGE
import simulate

def resident_plan():
    caps={'PL':32<<30,'PS':8<<30}
    entries={dev:{} for dev in caps}
    used={dev:0 for dev in caps}
    def reserve(dev,key,size):
        start=align(used[dev])
        assert key not in entries[dev] and start+size<=caps[dev]
        entries[dev][key]=dict(offset=start,bytes=size)
        used[dev]=start+size
    reserve('PS','OS and scratch',2**31)
    for job in simulate.workload('iq2',4096):
        if job.group==1:continue
        dev='PL' if job.macs and job.unpack else 'PS'
        reserve(dev,f'{job.layer}/{job.name}',job.capacity)
    for i in MOE:reserve('PL','bank '+str(i),BANK)
    return {dev:dict(allocations=entries[dev],capacity=caps[dev],used=used[dev],
                     free=caps[dev]-used[dev]) for dev in caps}

class Resident(Link):
    def __init__(self,bits=12):
        super().__init__(bits)
        self.plan=resident_plan()
        self.entries=self.plan['PL']['allocations']
    def locate(self,layer,name,rel,size,profile):
        if name.startswith('expert-'):
            _,i,direction=name.split('-')
            rel+=PAIR*int(i)+(EEP if direction=='down' else 0)
            entry=self.entries[f'bank {layer}']
        else:entry=self.entries[f'{layer}/{name}']
        base=entry['offset']+rel
        assert rel+size<=entry['bytes'] and base+size<=(32<<30) and base%64==0
        self.lib.configure(0,base,profile)

class ResidentStep(ProcessorStep):
    def __init__(self,bits=12):
        n.Step.__init__(self,7,4095,'iq2')
        self.r=4
        self.with_bus=True
        self.bits=bits
        self.device=Resident(bits)
        self.info=Counter()
        self.calls=[]
        self.per_layer=[]
        self.last_cycle=self.device.counters()[0]
        self.orig=n.topk
        self.storage=None
if __name__=='__main__':
    t=time.monotonic()
    bits=16 if 'wide' in sys.argv else 12
    target='resident-wide' if bits==16 else 'resident'
    refname='wide' if bits==16 else 'activations'
    step=ResidentStep(bits)
    Path('logs/resident.json').write_text(json.dumps(step.device.plan,indent=1)+'\n')
    for dev,d in step.device.plan.items():
        print(dev,d['used'],d['free'])
    result=step.run()
    result['kind']='All-resident address replay, without a physical DDR controller. Synthetic inputs.'
    ref=np.load(f'build/aligned-{refname}.npy')
    assert ref.tobytes()==step.logits.tobytes()
    assert result['bus']['ps_read_bytes']==0
    assert json.loads(json.dumps(result['routes']))==json.load(open(f'build/aligned-{refname}.json'))['routes']
    result['identical_activation_oracle']=True
    print('PASS all 262,144 logit bit patterns and 28 routes match the CPU with activation rounding.')
    print(result['bus'],result['counters'])
    np.save(f'build/output-{target}.npy',step.logits)
    Path(f'logs/forward-{target}.json').write_text(json.dumps(result,indent=1)+'\n')
    print('Host elapsed seconds incl. all checks',round(time.monotonic()-t,1))
