"""Compare a fixed-arithmetic CPU oracle, FP32, and isolated precision changes.
All share the same synthetic input generator. The logits have no semantic target.
"""
from model import n,np,fx,fx_recurrence,F
from pathlib import Path
import json,sys,time

ORIGINAL=n.topk
class Oracle(n.Step):
    def __init__(self,which):
        super().__init__(7,4095,'iq2')
        self.which=which
        self.selection_rounding=which in ('selection','fixed')
        self.quantized_act=which in ('activations','fixed','wide')
        self.limit=32767 if which=='wide' else 2047
        self.quantized_state=which in ('state','fixed')

    def matrix(self,name,rows,x,fmt=None):
        fmt=fmt or self.main
        width=len(x)
        scale=float(np.abs(x).max())/self.limit or 1.0
        a=np.rint(x.astype(np.float64)/scale)
        assert np.max(np.abs(a))<=self.limit
        rng=self.generator(name)
        result=np.empty(rows,dtype=n.f32)
        # Each intermediate random draw must consume a whole number of
        # 32-bit RNG words. The reference used a 1365-row tile at width
        # 768, discarding two bytes between tiles of IQ2_XXS. All draws
        # here match a continuous row-major stream, as in the RTL driver.
        tile=max(4,(1048576//width)//4*4)
        for off in range(0,rows,tile):
            k=min(rows-off,tile)
            b=n.make_blocks(rng,k*width//n.BLOCKS[fmt][0],fmt,width)
            assert b.nbytes%4==0
            w=n.unpack(b,fmt).reshape(k,width)
            if self.quantized_act:
                result[off:off+k]=(w.astype(np.float64)@a)*scale
            else:
                result[off:off+k]=w@x
        if name=='output':
            self.logits=result.copy()
        return result

    def gdp(self,x):
        if not self.quantized_state:
            return super().gdp(x)
        # Independent call path to the identical integer recurrence specification.
        H,Q,Z,R=n.H,n.Q,n.Z,n.R
        rng=self.generator('state')
        qkv=np.concatenate([self.matrix(name,s,x) for name,s in
                           [('q',H*Q),('k',R*H*Q),('v',R*H*Z)]])
        hist=rng.standard_normal((3,n.CONV),dtype=n.f32)
        inp=np.vstack([hist,qkv])
        t=np.sum(inp*rng.standard_normal(inp.shape,dtype=n.f32),axis=0)*n.f32(.5)
        t*=n.sigmoid(t)
        q,k,v=np.split(t,[H*Q,H*Q*(1+R)])
        beta=n.sigmoid(self.matrix('beta',H*R,x)).reshape(R,H)
        decay=n.sigmoid(-self.matrix('alpha',H,x))
        prior=rng.standard_normal((H,Q,Z),dtype=n.f32)*n.f32(.01)
        _,y=fx_recurrence(fx(n.unit(k.reshape(R,H,Q))),fx(n.unit(q.reshape(H,Q))),
                          fx(v.reshape(R,H,Z)),fx(beta),fx(decay),fx(prior))
        g=self.matrix('gate',H*Z,x).reshape(H,Z)
        ret=n.norm((y.astype(n.f32)/n.f32(F))*g*n.sigmoid(g))
        return self.matrix('o',n.D,ret.ravel())
    def rank(self,scores,k):
        if not self.selection_rounding:return ORIGINAL(scores,k)
        scale=float(abs(scores).max())/32767 or 1.
        sc=np.rint(scores.astype(np.float64)/scale).astype(np.int32)
        ids=np.sort(np.argsort(-sc,kind='stable')[:k])
        return ids[np.argsort(-scores[ids],kind='stable')]

    def run(self):
        n.topk=self.rank
        try:r=super().run()
        finally:n.topk=ORIGINAL
        return {'argmax':int(np.argmax(self.logits)),'routes':r['routes'],'activation_rms':r['activation_rms']}

def exercise(which):
    assert which in ('fp32','fixed','state','selection','activations','wide')
    t=time.monotonic()
    step=Oracle(which)
    res=step.run()
    print(which,res['argmax'],'seconds on host',round(time.monotonic()-t,1),flush=True)
    if which=='fixed':
        ref=np.load('build/output-iq2.npy')
        assert ref.tobytes()==step.logits.tobytes(),'fixed arithmetic differs'
        assert json.loads(json.dumps(res['routes']))==json.load(open('logs/forward-iq2.json'))['routes']
        print('PASS CPU oracle with matching fixed arithmetic reproduces all routes and all 262,144 logit bit patterns')
    np.save(f'build/aligned-{which}.npy',step.logits)
    Path(f'build/aligned-{which}.json').write_text(json.dumps(res)+'\n')

def compare():
    fp=np.load('build/aligned-fp32.npy').astype(np.float64)
    base=json.load(open('build/aligned-fp32.json'))
    rows={}
    for which in ['fp32','fixed','state','activations','selection','wide']:
        ref=np.load(f'build/aligned-{which}.npy').astype(np.float64)
        res=json.load(open(f'build/aligned-{which}.json'))
        selected={k:len(set(v)&set(res['routes'][k])) for k,v in base['routes'].items()}
        rows[which]=dict(argmax=res['argmax'],shared_expert_slots=sum(selected.values()),shared_by_layer=selected,
            cosine_vs_fp32=float((fp@ref)/(np.linalg.norm(fp)*np.linalg.norm(ref))),
            rel_l2_vs_fp32=float(np.linalg.norm(fp-ref)/np.linalg.norm(fp)))
        print(which,rows[which]['argmax'],sum(selected.values()),round(rows[which]['cosine_vs_fp32'],5))
    assert np.load('build/aligned-fixed.npy').tobytes()==np.load('build/output-iq2.npy').tobytes()
    Path('logs/precision.json').write_text(json.dumps(rows,indent=1)+'\n')
if __name__=='__main__':
    if sys.argv[1]=='compare':compare()
    else:exercise(sys.argv[1])
