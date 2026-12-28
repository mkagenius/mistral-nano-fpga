"""Check both AXI readers, reply FIFO and local dispatch in one Verilated design."""
from model import Model,n,np,ct,I,P,FMT,ptr
from layout import layout,EEP,PAIR,SSD,PS,PL

class System(Model):
    def __init__(self):
        super().__init__(4,True)
        self.lib.configure.argtypes=[I,ct.c_uint64,I]
        self.lib.configure.restype=None
        self.lib.statistics.argtypes=[P]
        self.lib.statistics.restype=None
        self.lib.invalid_descriptor.argtypes=[ct.c_uint64,I]
        self.lib.inject.argtypes=[I]
        self.lib.inject.restype=None
        self.plan=layout()
        self.entries={d:{e['name']:e for e in self.plan[d]['allocations']} for d in ('PS','PL')}
    def stats(self):
        v=np.empty(10,dtype=np.uint64)
        self.lib.statistics(ptr(v))
        return dict(zip(('pl_read_bytes','ps_read_bytes','pl_bursts','ps_bursts','max_outstanding',
                    'r_stall_cycles','output_stall_cycles','pl_stream_cycles','ps_stream_cycles','commands'),v.tolist()))
    def locate(self,layer,name,rel,size,profile):
        dev='PL'
        if name.startswith('expert-'):
            _,index,which=name.split('-')
            if layer in SSD:
                # Use the first staging slot sequentially, one expert pair at a time.
                entry=self.entries['PS']['two 16 MiB staging buffers']
                dev='PS'
            else:
                dev='PS' if layer in PS else 'PL'
                entry=self.entries[dev]['bank '+str(layer)]
                rel+=int(index)*PAIR
            if which=='down':rel+=EEP
        else:entry=self.entries['PL'][f'{layer}/{name}']
        assert rel+size<=entry['bytes']
        offset=entry['offset']+rel
        assert offset+size<=self.plan[dev]['capacity'] and offset%64==0 and size%64==0
        if dev=='PS':
            # Symbolic high DDR mapping for the test slave, not a board prescription.
            assert offset>=2**31
            offset=(1<<35)+offset-(1<<31)
        self.lib.configure(int(dev=='PS'),offset,profile)

def exercise():
    m=System()
    for base,words in [(1,1),(0,0),(2**40-64,2)]:
        assert m.lib.invalid_descriptor(base,words)==1
    rng=np.random.default_rng(879)
    count=0
    for ps in [0,1]:
        for fmt in FMT:
            for l,(width,rows) in enumerate([(768,32),(3072,64),(4096,128),(12288,32),(256,2048)]):
                length=n.packed(width*rows,fmt)
                b=n.make_blocks(rng,width*rows//n.BLOCKS[fmt][0],fmt,width)
                a=rng.integers(-2048,2048,width,dtype=np.int16)
                base=((1<<35) if ps else (1<<32))+4096-64
                if l==0:base=(1<<40)-length
                # Errors are injected without changing data so the reference
                # remains known. A real client must discard the whole result.
                for profile in (0,1,2):
                    m.lib.configure(ps,base,profile)
                    if l==1 and profile in [1,2]:m.lib.inject(profile)
                    y=m.gemv(fmt,b,a)
                    assert np.isfinite(y).all()
                    count+=rows
    for L in (512,4096):
        m.select(rng.integers(-32768,32768,L,dtype=np.int16),True)
    def arr(*s):return rng.integers(-4096,4096,s,dtype=np.int16)
    m.recur(arr(3,2,128),arr(2,128),arr(3,2,64),arr(3,2),arr(2),arr(2,128,64),True)
    info=m.stats()
    assert info['max_outstanding']==8 and info['r_stall_cycles'] and info['output_stall_cycles']
    assert info['commands']==90
    print('PASS',count,'exact matrix rows, 90 descriptors on the 128/512-bit ports')
    print('PASS three invalid descriptors, 12 injected error responses or RLAST faults, random stalls, unaligned-to-page starts, 40-bit end boundary')
    print('PASS direct GDP and both selection modes')
    print(info)
    m.close()
if __name__=='__main__':exercise()
