"""Typed, single-instance Verilator model and independent fixed-point references."""
import ctypes as ct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'input'))
import numeric as n
import numpy as np
I=ct.c_int
P=ct.c_void_p
F=4096
FMT=('q4_0','q8_0','iq2_xxs')
def ptr(a):
    assert a.flags.c_contiguous
    return ct.c_void_p(a.ctypes.data)

def fx(x):
    return np.ascontiguousarray(np.clip(np.floor(np.asarray(x,dtype=np.float64)*F+0.5),-32768,32767),dtype=np.int16)

def fx_recurrence(k,q,v,beta,decay,state):
    def sat(a):
        return np.clip(a,-32768,32767)
    def rnd(a):
        return (a+F//2)//F
    k,q,v,beta,decay,state=(np.asarray(i,dtype=np.int64) for i in (k,q,v,beta,decay,state))
    s=sat(rnd(state*decay[:,None,None]))
    for j in range(3):
        key=k[j,:,:,None]
        prediction=rnd((key*s).sum(axis=1))
        update=sat(rnd(sat(v[j]-prediction)*beta[j,:,None]))
        s=sat(s+rnd(key*update[:,None,:]))
    y=sat(rnd((q[:,:,None]*s).sum(axis=1)))
    return s,y

class Model:
    def __init__(self,r=4,bus=False):
        assert r in (1,2,4)
        self.r=r
        lib=ct.CDLL(str(ROOT/('build/system/libnano.so' if bus else f'build/model{r}/libnano.so')))
        lib.init_model.argtypes=[]
        lib.finish_model.argtypes=[]
        lib.counters.argtypes=[P]
        lib.init_model.restype=lib.finish_model.restype=lib.counters.restype=None
        lib.gemv.argtypes=[I,I,I,P,P,P,I,I]
        lib.recurrent.argtypes=[I,P,P,P,P,P,P,P,I]
        lib.topk.argtypes=[I,P,P,I]
        lib.init_model()
        self.lib=lib

    def counters(self):
        out=np.empty(4,dtype=np.uint64)
        self.lib.counters(ptr(out))
        return out.astype(np.int64)
    def gemv(self,fmt,weights,act,jitter=False,reset=False):
        size,byte=n.BLOCKS[fmt]
        assert weights.dtype==np.uint8 and weights.shape[1:]==(byte,)
        assert act.dtype==np.int16 and act.ndim==1
        rows,extra=divmod(len(weights)*size,len(act))
        assert not extra and rows%self.r==0
        out=np.empty(rows,np.float64)
        bad=self.lib.gemv(FMT.index(fmt),len(act),rows,ptr(weights),ptr(act),ptr(out),int(jitter),int(reset))
        if bad<0: raise AssertionError((fmt,rows,len(act)))
        assert bad==np.isnan(out).sum()
        return out
    def select(self,scores,jitter=False):
        assert len(scores) in (512,4096) and scores.ndim==1 and scores.dtype==np.int16
        k=10 if len(scores)==512 else 2048
        ids=np.empty(k,np.uint16)
        count=self.lib.topk(int(k==10),ptr(scores),ptr(ids),int(jitter))
        assert count==k
        ref=np.sort(np.argsort(-scores.astype(np.int32),kind='stable')[:k])
        np.testing.assert_array_equal(ref,ids)
        return ids.astype(np.int32)
    def recur(self,k,q,v,beta,decay,prior,jitter=False):
        h=len(q)
        args=(k,q,v,beta,decay,prior)
        for x,shape in zip(args,[(3,h,128),(h,128),(3,h,64),(3,h),(h,),(h,128,64)]):
            assert x.dtype==np.int16 and x.shape==shape
        state=prior.copy()
        y=np.empty((h,64),np.int16)
        tiles=self.lib.recurrent(h,*(ptr(a) for a in (k,q,v,beta,decay,state,y)),int(jitter))
        assert tiles==h*4
        sr,yr=fx_recurrence(*args)
        np.testing.assert_array_equal(sr,state)
        np.testing.assert_array_equal(yr,y)
        return state,y
    def close(self):
        self.lib.finish_model()

def exercise(r=4):
    m=Model(r)
    rng=np.random.default_rng(51987)
    special=[0,0x8000,1,0x83ff,0x400,0x3c00,0xbc00,0x7bff,0xfbff,0x7c00,0xfe00]
    for fmt in FMT:
        total=invalid=0
        size,byte=n.BLOCKS[fmt]
        for width in (768,1536,3072,4096,12288):
            rows=256
            a=rng.integers(-2048,2048,width,dtype=np.int16)
            a[:4]=[-2048,2047,0,-1]
            b=rng.integers(0,256,(rows*width//size,byte),dtype=np.uint8)
            b[:,1]^=((b[:,1]&124)==124).astype(np.uint8)*4
            for i,s in enumerate(special):
                b[i*width//size,:2]=[s&255,s>>8]
            out=m.gemv(fmt,b,a,True,True)
            invalid+=int(np.isnan(out).sum())
            total+=len(out)
        assert invalid==10
        print(f'PASS {fmt:<7} {total-invalid} exact finite rows, {invalid} non-finite flags, 5 widths, random bubbles and resets')
    for ns in [512,4096]:
        for i in range(20):
            score=rng.integers(-32768,32768,ns,dtype=np.int16) if i else np.zeros(ns,np.int16)
            if i==2:score[:]=np.arange(ns,dtype=np.int16)%5-3
            if i==3:score[::2]=-32768;score[1::2]=32767
            m.select(score,True)
    print('PASS 40 selections, 41,160 indices including ties')
    h=24
    def samples(*shape):
        return rng.integers(-4100,4100,shape,dtype=np.int16)
    s=samples(h,128,64)
    for i in range(3):
        s,y=m.recur(samples(3,h,128),samples(h,128),samples(3,h,64),samples(3,h),samples(h),s,True)
    print('PASS 288 recurrent tiles with feedback and bubbles, 589,824 states and 4,608 readouts')
    print('PASS',r*32,'multipliers in the row array.',m.counters().tolist(),'[clock edges, matrix words, IQ2 holds, injected matrix gaps]')
    m.close()

if __name__=='__main__':
    exercise(int(sys.argv[1]) if len(sys.argv)>1 else 4)
