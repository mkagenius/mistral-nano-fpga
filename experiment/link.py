"""Processor-side alternative. Keep recurrent state, top-k and non-GEMV math in FP32."""
from model import Model,n,np,ct,I,P,ROOT
from bus import System
from collections import Counter
from forward import StreamStep
from layout import layout
from storage import Reads
from pathlib import Path
import sys,time,json
class Link(System):
    def __init__(self,bits=12):
        self.r=4
        assert bits in (12,16)
        lib=ct.CDLL(str(ROOT/('build/wide/libnano.so' if bits==16 else 'build/link/libnano.so')))
        for name,args in [('init_model',[]),('finish_model',[]),('counters',[P]),('statistics',[P]),
                          ('configure',[I,ct.c_uint64,I]),('inject',[I])]:
            routine=getattr(lib,name)
            routine.argtypes=args
            routine.restype=None
        lib.gemv.argtypes=[I,I,I,P,P,P,I,I]
        lib.malformed.argtypes=[ct.c_uint64,I]
        lib.init_model()
        self.lib=lib
        self.plan=layout()
        self.entries={d:{e['name']:e for e in self.plan[d]['allocations']} for d in ('PS','PL')}
    def stats(self):
        v=np.empty(12,dtype=np.uint64)
        self.lib.statistics(v.ctypes.data_as(P))
        return dict(zip(('pl_read_bytes','ps_read_bytes','pl_bursts','ps_bursts','max_outstanding',
            'r_stall_cycles','output_stall_cycles','pl_stream_cycles','ps_stream_cycles','commands',
            'input_bytes','output_bytes'),v.tolist()))
    def recur(self,*args):raise AssertionError('host only')
    def select(self,*args):raise AssertionError('host only')

def exercise(bits=12):
    m=Link(bits)
    bound=1<<(bits-1)
    cmd=(24<<43)|(8<<52)
    for v,test in [(cmd|1,0),(cmd|3<<41,0),(0,0),(cmd|2**63,0),(cmd|((1<<40)-64),0),
                   (cmd,1),(cmd,2),((8<<43)|(1<<52)|(2<<41),0),((385<<43)|(8<<52),0)]:
        assert m.lib.malformed(v,test)==1
    rng=np.random.default_rng(198404)
    count=0
    for ps in (0,1):
        for fmt in ('iq2_xxs','q4_0','q8_0'):
            for l,(width,rows) in enumerate([(768,32),(3072,64),(4096,128),(12288,32),(256,2048),(256,4096)]):
                length=n.packed(width*rows,fmt)
                b=n.make_blocks(rng,width*rows//n.BLOCKS[fmt][0],fmt,width)
                a=rng.integers(-bound,bound,width,dtype=np.int16)
                base=((1<<35) if ps else (1<<32))+4096-64
                if l==0:base=(1<<40)-length
                if l==2:b[0,:2]=[0,124]
                for profile in (0,1,2):
                    m.lib.configure(ps,base,profile)
                    if l==1 and profile in (1,2):m.lib.inject(profile)
                    y=m.gemv(fmt,b,a)
                    assert np.count_nonzero(np.isnan(y))==int(l==2)
                    count+=rows
    info=m.stats()
    assert info['max_outstanding']==8 and info['r_stall_cycles'] and info['output_stall_cycles']
    assert info['commands']==108 and info['output_bytes']==count*12
    print('PASS',count-18,'exact finite rows, 18 bad scales, 108 framed commands')
    print('PASS 9 invalid commands, 12 response faults, randomized stalls, both ports, no reset between valid commands')
    print(info)
    m.close()

class ProcessorStep(StreamStep):
    framed=True
    def __init__(self,bits=12):
        self.bits=bits
        n.Step.__init__(self,7,4095,'iq2')
        self.r=4
        self.with_bus=True
        self.device=Link(bits)
        self.info=Counter()
        self.calls=[]
        self.per_layer=[]
        self.last_cycle=self.device.counters()[0]
        self.orig=n.topk
        self.storage=Reads(Path('build/expert-banks.bin'),'logs/reads-link.json' if bits==12 else 'logs/reads-wide.json')
    def select(self,scores,k):
        self.info_add('host_topk')
        return self.orig(scores,k)
    def gdp(self,x):
        self.info_add('host_gdp')
        return n.Step.gdp(self,x)
def run(bits=12):
    target="wide" if bits==16 else "link"
    refname="wide" if bits==16 else "activations"
    t=time.monotonic()
    step=ProcessorStep(bits)
    result=step.run()
    result['kind']='Processor-assisted packet simulation with all non-matrix operations on CPU. Synthetic data.'
    ref=np.load(f'build/aligned-{refname}.npy')
    assert ref.tobytes()==step.logits.tobytes()
    assert result['counters']['host_gdp']==32 and result['counters']['host_topk']==36
    assert json.loads(json.dumps(result['routes']))==json.load(open(f'build/aligned-{refname}.json'))['routes']
    result['identical_activation_oracle']=True
    print('PASS all 262,144 logit bit patterns and all routes match the CPU with the same activation rounding.')
    print(result['bus'],result['counters'])
    np.save(f'build/output-{target}.npy',step.logits)
    Path(f'logs/forward-{target}.json').write_text(json.dumps(result,indent=1)+'\n')
    print('Host elapsed seconds incl. all checks',round(time.monotonic()-t,1))
if __name__=='__main__':
    bits=16 if "wide" in sys.argv else 12
    if "full" in sys.argv:run(bits)
    else: exercise(bits)
