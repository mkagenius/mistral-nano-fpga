"""One full-shape synthetic decode. No checkpoint, training or text generation."""
import os
for var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[var] = '1'
import argparse
import json
from collections import Counter
from pathlib import Path
import numpy as np
from design import (HERE, CFG, D, V, M, E, K, L, F, H, Q, Z, R, NH, HD, IH, ID,
                    TOP, DENSE, CONV, LAYERS, BLOCKS, MIXES, packed)
u8 = np.uint8
f32 = np.float32
tbl = bytes.fromhex((HERE/'vendor/iq2.hex').read_text())
more = bytes.fromhex((HERE/'vendor/iq1and3.hex').read_text())
IQ1 = np.frombuffer(more[:16384],np.int8).reshape(2048,8)
IQ3 = np.frombuffer(more[16384:],u8).reshape(256,4)
GRID = np.frombuffer(tbl[:2048], u8).reshape(256,8)
SIGNS = np.frombuffer(tbl[2048:], u8)
SIGNV = 1 - 2*((SIGNS[:,None] >> np.arange(8)) & 1).astype(np.int8)
# Every possible sign/grid combination, used only by the CPU test.
LUT = (SIGNV[:,None,:] * GRID[None,:,:].astype(np.int8)).reshape(-1,8)
assert LUT.shape==(32768,8)

def unpack(a, fmt):
    """Little-endian GGML packed block rows to an FP32 matrix of decoded values."""
    block, n = BLOCKS[fmt]
    if a.ndim!=2 or a.dtype!=u8 or a.shape[1]!=n:
        raise ValueError('incorrect row shape or type')
    if fmt=='mxfp4':
        b = a[:,1:]
        fp4 = np.array([0,1,2,3,4,6,8,12,0,-1,-2,-3,-4,-6,-8,-12],np.int8)
        q = fp4[np.concatenate([b&15,b>>4],axis=1)]
        return q*np.exp2(a[:,0:1].astype(f32)-128)
    scale = a[:,:2].copy().view('<f2').astype(f32)
    b = a[:,2:]
    if fmt=='q8_0':
        return b.view(np.int8)*scale
    if fmt=='q4_0':
        q = np.concatenate((b&15,b>>4),1).astype(np.int8)-8
        return q*scale
    if fmt=='iq1_s':
        bits = b[:,32:].copy().view('<u2')
        offset = np.where(bits&32768,f32(-.125),f32(.125)).reshape(-1,1,1)
        dl = scale*(2*((bits>>12)&7)+1).astype(f32)
        key = ((bits.reshape(-1,1)>>np.array([0,3,6,9],np.uint16))&7)*256
        key += b[:,:32].reshape(-1,4)
        return ((IQ1[key]+offset)*dl.reshape(-1,1,1)).reshape(-1,block)
    if fmt=='iq3_xxs':
        bits = b[:,64:].copy().view('<u4')
        factor = scale*((bits>>28).astype(f32)+f32(.5))*f32(.5)
        signs = (bits.reshape(-1,1)>>np.array([0,7,14,21],np.uint32))&127
        v = IQ3[b[:,:64]].reshape(-1,4,8).astype(np.int8)
        return (v*SIGNV[signs]*factor.reshape(-1,1,1)).reshape(-1,block)
    if fmt!='iq2_xxs':
        raise ValueError('unsupported packing')
    b = b.reshape(-1,8)
    code = b[:,4:].copy().view('<u4')
    key = ((code>>np.array([0,7,14,21],dtype=np.uint32)) & 127)*256 + b[:,:4]
    amp = ((code>>28).astype(f32)+f32(0.5))*f32(0.25)
    out = LUT[key].reshape(-1,32)*amp
    out = out.reshape(-1,block)
    out *= scale
    return out

def make_blocks(rng, n, fmt, width):
    """Generate legal code words directly, with FP16 scales, never allocate a model."""
    a = rng.integers(0,256,(n,BLOCKS[fmt][1]),dtype=u8)
    if fmt=='mxfp4':
        a[:,0] = round(128+np.log2(.8/(5.9*np.sqrt(width))))
        return a
    rms = {'iq1_s':6.7, 'iq3_xxs':100., 'iq2_xxs':51., 'q4_0':4.63, 'q8_0':74.}[fmt]
    # Q4_0 spans -8..7. A random sign on its signed block scale removes
    # the half-step bias of uniform nibbles, without changing any byte counts.
    sign = a[:,1]&128 if fmt=='q4_0' else 0
    a[:,:2] = np.frombuffer(np.array([0.8/(rms*np.sqrt(width))],dtype='<f2').tobytes(),u8)
    a[:,1] |= sign
    return a

def norm(x):
    return x/np.sqrt(np.mean(x*x,axis=-1,keepdims=True)+f32(CFG['norm_eps']))

def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x,-40,40)))

def unit(x):
    return x/np.sqrt(np.sum(x*x,axis=-1,keepdims=True)+f32(1e-6))

def topk(scores,k):
    ids = np.argpartition(-scores,k-1)[:k]
    return ids[np.argsort(-scores[ids],kind='stable')]

def relu2(x):
    c = f32(CFG['squared_relu_tanh_clamp_scale'])
    return np.maximum(0, c*np.tanh(x/c))**2

class Step:
    """Generate weights once per active matrix, work in tiles, keep a transfer ledger."""
    def __init__(self,seed,past,mix="iq2"):
        if mix not in MIXES: raise ValueError("unknown mix")
        self.mix = mix
        self.routed, self.main, self.head = MIXES[mix]
        if not (0<=past<=32768 and 0<=seed<2**32):
            raise ValueError('past must be 0..32768 and seed a uint32')
        self.seed, self.past = seed, past
        self.events, self.routes = [], {}
        self.totals = Counter()
        self.i = -1

    def generator(self,name):
        # Independent of route iteration order. Each tensor has its own stream.
        return np.random.default_rng([self.seed,self.i+1,*name.encode('ascii')])

    def matrix(self,name,n,x,fmt=None):
        fmt = fmt or self.main
        width = len(x)
        rng = self.generator(name)
        ans = np.empty(n,dtype=f32)
        step = max(1, 1048576//width)
        for j in range(0,n,step):
            rows = min(n-j,step)
            blocks = make_blocks(rng,rows*width//BLOCKS[fmt][0],fmt,width)
            w = unpack(blocks,fmt).reshape(rows,width)
            ans[j:j+rows] = w@x
        size = packed(n*width,fmt)
        self.totals[fmt] += size
        self.events.append([self.i,name,fmt,n,width,size])
        return ans

    def gdp(self,x):
        # Earlier convolution samples and the recurrent matrix are synthetic.
        rng = self.generator('state')
        qkv = np.concatenate([self.matrix('q',H*Q,x),self.matrix('k',H*Q*R,x),
                              self.matrix('v',H*Z*R,x)])
        a = np.zeros((4,CONV),f32)
        n = min(self.past,3)
        if n: a[3-n:3] = rng.standard_normal((n,CONV),dtype=f32)
        a[-1] = qkv
        t = (a*rng.standard_normal(a.shape,dtype=f32)).sum(0)*f32(0.5)
        t *= sigmoid(t)
        q = unit(t[:H*Q].reshape(H,Q))
        keys = unit(t[H*Q:H*Q*(1+R)].reshape(R,H,Q))
        values = t[H*Q*(1+R):].reshape(R,H,Z)
        beta = sigmoid(self.matrix('beta',R*H,x)).reshape(R,H,1)
        decay = sigmoid(-self.matrix('alpha',H,x))
        state = np.zeros((H,Q,Z),dtype=f32)
        if self.past: state[:] = rng.standard_normal(state.shape,dtype=f32)*f32(0.01)
        state *= decay[:,None,None]
        for j in range(R):
            k = keys[j]
            delta = beta[j]*(values[j]-np.einsum('hq,hqv->hv',k,state))
            state += k[:,:,None]*delta[:,None,:]
        y = np.einsum('hq,hqv->hv',q,state)
        gate = self.matrix('gate',H*Z,x).reshape(H,Z)
        return self.matrix('o',D,norm(y*gate*sigmoid(gate)).ravel())

    def sparse(self,x):
        n = self.past+1
        rng = self.generator('kv')
        q = self.matrix('q',NH*HD,x).reshape(NH,HD)
        keys = rng.standard_normal((n,HD),dtype=f32)
        vals = rng.standard_normal((n,HD),dtype=f32)
        keys[-1] = self.matrix('k',HD,x)
        vals[-1] = self.matrix('v',HD,x)
        ki = self.matrix('ik',ID,x)
        if n>TOP:
            idx = rng.standard_normal((n,ID),dtype=f32)
            idx[-1] = norm(ki-ki.mean())
            qi = self.matrix('iq',IH*ID,norm(x-x.mean())).reshape(IH,ID)
            cw = self.matrix('iw',IH,x)
            ids = topk(np.maximum(0,idx@qi.T)@cw,TOP)
            keys,vals = keys[ids],vals[ids]
        logits = (q@keys.T)*f32(HD**-0.5)
        p = np.exp(logits-logits.max(1,keepdims=True))
        y = (p/p.sum(1,keepdims=True))@vals
        return self.matrix('o',D,y.ravel())

    def ffn(self,key,x,hidden,fmt=None):
        up = self.matrix(key+'-up',hidden,x,fmt)
        return self.matrix(key+'-down',len(x),relu2(up),fmt)

    def moe(self,x,shortcut):
        scores = sigmoid(self.matrix('router',E,shortcut))
        bias = self.generator('bias').standard_normal(E,dtype=f32)*f32(.01)
        ids = topk(scores+bias,K)
        self.routes[self.i] = ids.tolist()
        p = M['routed_scale']*scores[ids]/scores[ids].sum()
        z = self.matrix('latent-in',L,shortcut)
        mix = np.zeros(L,dtype=f32)
        for weight,e in zip(p,ids):
            mix += weight*self.ffn('expert-'+str(e),z,F,self.routed)
        return self.ffn('shared',x,F) + self.matrix('latent-out',D,norm(mix))

    def run(self):
        # Three streams with deterministic synthetic shortcut weights, identity gains.
        row = make_blocks(self.generator('embedding-1'),D//32,self.head,D)
        x = unpack(row,self.head).ravel()
        self.totals[self.head] += row.nbytes
        self.events.append([-1,'embedding-1',self.head,1,D,row.nbytes])
        s = np.tile(x,(3,1))
        def read(w): return norm(np.array(w,dtype=f32)@s)
        def write(y):
            s[:] = f32(.97)*s + np.array([.4,.55,.7],f32)[:,None]*y
        checks=[]
        for i,(op,ff) in enumerate(LAYERS):
            self.i = i
            u = read([.3,.4,.3])
            shortcut = read([.1,.3,.6]) if ff=='E' else None
            write(self.gdp(u) if op=='M' else self.sparse(u))
            if ff:
                u = read([.2,.5,.3])
                write(self.moe(u,shortcut) if ff=='E' else self.ffn('dense',u,DENSE))
            if not np.isfinite(s).all(): raise ArithmeticError('non-finite activation')
            checks.append(float(np.sqrt(np.mean(s*s))))
        self.i = len(LAYERS)
        logits = self.matrix('output',V,read([.2,.3,.5]),self.head)
        if not np.isfinite(logits).all(): raise ArithmeticError('non-finite logits')
        return dict(kind='synthetic full-shape numerical exercise, no trained weights',
                    mix=self.mix,seed=self.seed,past=self.past,attention_blocks=len(checks),
                    sublayers=len(CFG['hybrid_layer_pattern']),routes=self.routes,
                    matrix_bytes_by_format=dict(self.totals),bytes_read=sum(self.totals.values()),
                    activation_rms=checks,n_logits=int(logits.size),argmax_for_regression=int(logits.argmax()),
                    logits_rms=float(np.sqrt(np.mean(logits**2))),matrix_events=self.events)

if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--mix',choices=MIXES,default='iq2')
    ap.add_argument('--past',type=int,default=4095)
    ap.add_argument('--seed',type=int,default=7)
    ap.add_argument('--output',type=Path,default=Path('numeric.json'))
    opts = ap.parse_args()
    result=Step(opts.seed,opts.past,opts.mix).run()
    opts.output.write_text(json.dumps(result,indent=1)+'\n')
    print({k:v for k,v in result.items() if k not in ('activation_rms','routes','matrix_events')})
