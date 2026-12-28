"""Exercise the fallback using a real backing file of generated expert matrices.
No on-board storage is accessed or timed. The local filesystem may cache reads.
"""
from model import n,np
import os,sys,json
from pathlib import Path
from layout import PAGE,EEP,PAIR,EMB,BANK,PS,PL,SSD,layout

def write_image(filename):
    plan=layout()
    # Use a temporary sibling and replace it only after a full image write.
    tmp=filename.with_suffix('.partial')
    gen=n.Step(7,4095,'iq2')
    assert gen.i==-1
    with tmp.open('wb') as out:
        rng=gen.generator('embedding-1')
        for j in range(0,n.V,1024):
            data=np.zeros((1024,PAGE),np.uint8)
            b=n.make_blocks(rng,1024*n.D//32,'q8_0',n.D)
            data[:,:EMB]=b.reshape(1024,EMB)
            out.write(data)
        for b,i in enumerate(SSD):
            gen.i=i
            assert out.tell()==n.V*PAGE+b*BANK
            print('Filling all 512 experts in bank',i,flush=True)
            for e in range(n.E):
                for tag,w in [('up',n.L),('down',n.F)]:
                    arr=n.make_blocks(gen.generator(f'expert-{e}-{tag}'),n.F*n.L//256,'iq2_xxs',w)
                    assert arr.nbytes==EEP
                    out.write(arr)
        assert out.tell()==plan['SSD']['used']
        out.flush()
        os.fsync(out.fileno())
        if hasattr(os,'posix_fadvise'):
            os.posix_fadvise(out.fileno(),0,0,os.POSIX_FADV_DONTNEED)
    tmp.replace(filename)
    print('PASS generated',filename.stat().st_size,'bytes')
class Reads:
    def __init__(self,path,trace="logs/reads.json"):
        self.trace=Path(trace)
        self.path=path
        assert path.stat().st_size==layout()['SSD']['used']
        self.fd=os.open(path,os.O_RDONLY)
        self.entries=[]
        self.cached={}
    def get(self,offset,size,layer,slot):
        assert offset%PAGE==0 and size%PAGE==0
        data=os.pread(self.fd,size,offset)
        assert len(data)==size
        self.entries.append([layer,slot,offset,size])
        return data
    def embedding(self):
        return np.frombuffer(self.get(0,PAGE,-1,0)[:EMB],dtype=np.uint8).reshape(-1,34)
    def expert(self,layer,name):
        assert layer in SSD
        _,e,tag=name.split('-')
        e=int(e)
        assert 0<=e<n.E and tag in ('up','down')
        key=layer,e
        if tag=='up':
            assert not self.cached
            offset=n.V*PAGE+BANK*SSD.index(layer)+e*PAIR
            data=self.get(offset,PAIR,layer,e)
            self.cached[key]=data[EEP:]
            data=data[:EEP]
        else:
            data=self.cached.pop(key)
        return np.frombuffer(data,dtype=np.uint8).reshape(-1,66)
    def finish(self,routes):
        os.close(self.fd)
        assert not self.cached and len(self.entries)==41
        for i in SSD:
            assert [t[1] for t in self.entries if t[0]==i]==routes[i]
        total=sum(t[3] for t in self.entries)
        assert total==layout()['summary']['nvme_payload_per_step']
        self.trace.write_text(json.dumps({'columns':['bank','expert_or_input_row','offset','size'],
                'reads':self.entries,'total':total},indent=1)+'\n')
        print('PASS',len(self.entries),'application reads totaling',total,'bytes')
if __name__=='__main__':
    write_image(Path('build/expert-banks.bin'))
