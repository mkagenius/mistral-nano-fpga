"""Three feedback steps on the 24 GiB placement, compared with an independent GEMV oracle.
The CPU owns recurrent history, sparse caches and greedy selection in both paths.
"""
from link import ProcessorStep,Link,n,np,Reads,Path,sys,json
from precision import Oracle
from layout import PAGE,EMB
from hashlib import sha256
import time

class TokenFile(Reads):
    def embedding(self):
        data=self.get(self.token*PAGE,PAGE,-1,self.token)
        return np.frombuffer(data[:EMB],np.uint8).reshape(-1,34)

class LinkDelta(Link):
    def __init__(self):
        super().__init__(16)
        self.at=super().stats()
    def stats(self):
        total=super().stats()
        return {k:v-self.at[k] if k!='max_outstanding' else v for k,v in total.items()}

class Carry:
    def setup_step(self,past,buf,token):
        self.past=past
        self.saved=buf
        self.token=token
        self.index_trace=[]
    def generator(self,name):
        rng=super().generator(name)
        if name=='embedding-1' and self.token:
            # Each padded input row contains 3264 consecutive random bytes.
            # Move to the same row in the unpadded NumPy stream.
            assert EMB%8==0 and isinstance(rng.bit_generator,np.random.PCG64)
            rng.bit_generator.advance(self.token*(EMB//8))
        return rng
    def gdp(self,x):
        H,Q,Z,R=n.H,n.Q,n.Z,n.R
        rng=self.generator('state')
        qkv=np.concatenate([self.matrix('q',H*Q,x),self.matrix('k',H*Q*R,x),self.matrix('v',H*Z*R,x)])
        if self.i not in self.saved:
            hist=rng.standard_normal((3,n.CONV),dtype=n.f32)
            kernel=rng.standard_normal((4,n.CONV),dtype=n.f32)
            state=rng.standard_normal((H,Q,Z),dtype=n.f32)*n.f32(.01)
        else:hist,kernel,state=self.saved[self.i]
        data=np.vstack((hist,qkv))
        t=(data*kernel).sum(0)*n.f32(0.5)
        t*=n.sigmoid(t)
        q=n.unit(t[:H*Q].reshape(H,Q))
        keys=n.unit(t[H*Q:H*Q*(1+R)].reshape(R,H,Q))
        values=t[H*Q*(1+R):].reshape(R,H,Z)
        beta=n.sigmoid(self.matrix('beta',H*R,x)).reshape(R,H,1)
        decay=n.sigmoid(-self.matrix('alpha',H,x))
        state*=decay[:,None,None]
        for j in range(R):
            k=keys[j]
            delta=beta[j]*(values[j]-np.einsum('hq,hqv->hv',k,state))
            state+=k[:,:,None]*delta[:,None,:]
        self.saved[self.i]=(data[-3:].copy(),kernel,state)
        y=np.einsum('hq,hqv->hv',q,state)
        gate=self.matrix('gate',H*Z,x).reshape(H,Z)
        return self.matrix('o',n.D,n.norm(y*gate*n.sigmoid(gate)).ravel())
    def sparse(self,x):
        size=self.past+1
        assert n.TOP<size<=4096
        d=n.HD
        q=self.matrix('q',n.NH*d,x).reshape(n.NH,d)
        if self.i not in self.saved:
            rng=self.generator('kv')
            keys,vals,idx=tuple(rng.standard_normal((4096,width),dtype=n.f32) for width in [d,d,n.ID])
            self.saved[self.i]=(keys,vals,idx)
        keys,vals,idx=self.saved[self.i]
        keys[self.past]=self.matrix('k',d,x)
        vals[self.past]=self.matrix('v',d,x)
        ki=self.matrix('ik',n.ID,x)
        idx[self.past]=n.norm(ki-ki.mean())
        qi=self.matrix('iq',n.IH*n.ID,n.norm(x-x.mean())).reshape(n.IH,n.ID)
        scores=np.maximum(0,idx[:size]@qi.T)@self.matrix('iw',n.IH,x)
        ids=n.topk(scores,n.TOP)
        assert len(ids)==2048 and ids.max()<size
        self.index_trace.append(sha256(ids.astype('<u2').tobytes()).hexdigest())
        l=(q@keys[ids].T)*n.f32(d**-0.5)
        p=np.exp(l-l.max(1,keepdims=True))
        y=(p/p.sum(1,keepdims=True))@vals[ids]
        return self.matrix('o',n.D,y.ravel())
    def state_digest(self):
        assert len(self.saved)==40 and len(self.index_trace)==8
        h=sha256()
        for i,x in sorted(self.saved.items()):
            for a in x:
                assert np.isfinite(a).all()
                h.update(a.tobytes())
        return h.hexdigest()

class Software(Carry,Oracle):
    def __init__(self,past,buf,token):
        super().__init__('wide')
        self.setup_step(past,buf,token)

class Hardware(Carry,ProcessorStep):
    def __init__(self,past,buf,token):
        from collections import Counter
        n.Step.__init__(self,7,past,'iq2')
        self.bits=16
        self.r=4
        self.with_bus=True
        self.device=LinkDelta()
        self.info=Counter()
        self.calls=[]
        self.per_layer=[]
        self.last_cycle=self.device.counters()[0]
        self.orig=n.topk
        self.storage=TokenFile(Path('build/expert-banks.bin'),f'logs/chain-reads-{past+1}.json')
        self.storage.token=token
        self.setup_step(past,buf,token)

def run(backend):
    assert backend in ('cpu','rtl')
    buf,token,results={},0,[]
    for pos in (4094,4095,4096):
        t=time.monotonic()
        step=(Software if backend=='cpu' else Hardware)(pos-1,buf,token)
        x=step.run()
        y=step.logits
        next_id=int(y.argmax())
        assert y.shape==(262144,) and np.isfinite(y).all()
        info=dict(position=pos,input_row=token,next_id=next_id,
                  routes=step.routes,logit_digest=sha256(y.tobytes()).hexdigest(),
                  state_digest=step.state_digest(),index_trace=step.index_trace)
        np.save(f'build/{backend}-chain-{pos}.npy',y)
        if backend=='rtl':
            info.update(counters=x['counters'],bus=x['bus'])
            assert x['counters']['matrix_rows']==2765856
        results.append(info)
        token=next_id
        print('PASS',backend,pos,info['input_row'],'->',token,info['logit_digest'][:12],
              info['state_digest'][:12],round(time.monotonic()-t,1),flush=True)
        Path(f'build/chain-{backend}.json').write_text(json.dumps(results,indent=1)+'\n')

def compare():
    a,b=[json.load(open('build/chain-'+k+'.json')) for k in ['cpu','rtl']]
    assert len(a)==len(b)==3
    for u,v in zip(a,b):
        p=u['position']
        assert all(v[k]==value for k,value in u.items())
        assert np.load(f'build/cpu-chain-{p}.npy').tobytes()==np.load(f'build/rtl-chain-{p}.npy').tobytes()
        print('PASS',p,'all logits, state, sparse indices and expert routes matched')
    Path('logs/sequence.json').write_text(json.dumps(dict(steps=b,identical_cpu=True),indent=1)+'\n')

if __name__=='__main__':
    if sys.argv[1]=='compare':compare()
    else:run(sys.argv[1])
