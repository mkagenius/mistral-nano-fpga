"""Run the public synthetic Nano step through the combined Verilator core.

Host executes embeddings, pre/post-processing, normalization, convolution,
activation functions, DSA score generation & attention, residuals and control.
Every active matrix-vector multiply, recurrent state update/readout, and
precomputed score selection is executed by the **same** Verilated top.
"""
from model import Model, fx, n, np, F, FMT, ROOT
from collections import Counter
from storage import Reads,SSD
from bus import System
from pathlib import Path
import json,sys,time
import simulate

class StreamStep(n.Step):
    framed=False
    bits=12
    def __init__(self,seed,mix,r=4,with_bus=False):
        super().__init__(seed,4095,mix)
        self.r=r
        self.with_bus=with_bus
        self.device=System() if with_bus else Model(r)
        self.info=Counter()
        self.per_layer=[]
        self.calls=[]
        self.last_cycle=self.device.counters()[0]
        self.orig=n.topk
        self.storage=None

    def info_add(self,key,amount=1):
        self.info[key]+=int(amount)

    def matrix(self,name,rows,x,fmt=None):
        fmt=fmt or self.main
        width=len(x)
        assert np.isfinite(x).all() and width%256==0
        rng=self.generator(name)
        ans=np.empty(rows,dtype=n.f32)
        # Each matrix has a single host-supplied activation scale. A power of
        # two is unnecessary since the host rescales the wide exact row sums.
        limit=(1<<(self.bits-1))-1
        scale=float(np.abs(x).max())/limit or 1.0
        act=np.ascontiguousarray(np.rint(x.astype(np.float64)/scale),np.int16)
        assert np.abs(act.astype(np.int32)).max()<=limit
        # Keep generation bounded independently of the simulated on-chip RAM.
        step=4096
        chunks=0
        before=self.device.counters()
        for off in range(0,rows,step):
            count=min(step,rows-off)
            if self.storage and name.startswith('expert-') and self.i in SSD:
                assert off==0 and count==rows and fmt=='iq2_xxs'
                blks=self.storage.expert(self.i,name)
            else:
                blks=n.make_blocks(rng,count*width//n.BLOCKS[fmt][0],fmt,width)
            if self.with_bus:
                self.device.locate(self.i,name,n.packed(off*width,fmt),blks.nbytes,1)
            y=self.device.gemv(fmt,blks,act)
            assert np.isfinite(y).all()
            ans[off:off+count]=y*scale
            chunks+=1
        elapsed,words,holds,gaps=(self.device.counters()-before).tolist()
        size=n.packed(rows*width,fmt)
        assert size==words*16*self.r and gaps==0
        # The last IQ2 word in each chunk uses its second cycle during
        # draining. There is no next input to stall, but it is still work.
        if not self.with_bus and fmt=='iq2_xxs':
            assert words*32==33*(holds+chunks)
            holds+=chunks
        if not self.with_bus:assert elapsed==words+holds+chunks*(width//32+11)
        self.totals[fmt]+=size
        self.events.append([self.i,name,fmt,rows,width,size])
        self.calls.append([self.i,name,fmt,rows,width,size,elapsed,chunks,holds])
        for k,z in [('matrices',1),('matrix_rows',rows),('matrix_elements',rows*width),
                    (fmt+'_cycles',elapsed),(fmt+'_bytes',size),(fmt+'_rows',rows),
                    ('matrix_cycles',elapsed),('matrix_bytes',size),('matrix_chunks',chunks),
                    ('act_beats',chunks*(width//32)),('iq2_holds',holds)]:
            self.info_add(k,z)
        if name=='output':
            self.logits=ans.copy()
        return ans

    def gdp(self,x):
        # Match numeric.py's synthetic convolution, decay, state and gating.
        # Only the recurrence and raw q^T state are in the Q3.12 tile.
        H,Q,Z,R=n.H,n.Q,n.Z,n.R
        assert (H,Q,Z,R)==(24,128,64,3)
        rng=self.generator('state')
        qkv=np.concatenate([self.matrix('q',H*Q,x),self.matrix('k',H*Q*R,x),
                          self.matrix('v',H*Z*R,x)])
        a=np.zeros((4,n.CONV),n.f32)
        a[:3]=rng.standard_normal((3,n.CONV),dtype=n.f32)
        a[-1]=qkv
        t=(a*rng.standard_normal(a.shape,dtype=n.f32)).sum(0)*n.f32(.5)
        t*=n.sigmoid(t)
        q=n.unit(t[:H*Q].reshape(H,Q))
        keys=n.unit(t[H*Q:H*Q*(1+R)].reshape(R,H,Q))
        vals=t[H*Q*(1+R):].reshape(R,H,Z)
        beta=n.sigmoid(self.matrix('beta',R*H,x)).reshape(R,H)
        decay=n.sigmoid(-self.matrix('alpha',H,x))
        prior=rng.standard_normal((H,Q,Z),dtype=n.f32)*n.f32(.01)
        before=self.device.counters()[0]
        state,y=self.device.recur(*map(fx,[keys,q,vals,beta,decay,prior]))
        cycles=self.device.counters()[0]-before
        assert cycles==1+96*1033
        self.info_add('recurrent_cycles',cycles)
        self.info_add('recurrent_calls')
        self.info_add('state_values',state.size)
        self.info_add('query_readouts',y.size)
        self.info_add('state_at_limit',np.count_nonzero((state==-32768)|(state==32767)))
        self.info_add('readout_at_limit',np.count_nonzero((y==-32768)|(y==32767)))
        y=y.astype(n.f32)/n.f32(F)
        gate=self.matrix('gate',H*Z,x).reshape(H,Z)
        return self.matrix('o',n.D,n.norm(y*gate*n.sigmoid(gate)).ravel())

    def select(self,scores,k):
        assert scores.size in (4096,512) and k in (10,2048)
        scale=float(abs(scores).max())/32767 or 1.0
        sc=np.ascontiguousarray(np.rint(scores.astype(np.float64)/scale),np.int16)
        before=self.device.counters()[0]
        ids=self.device.select(sc)
        cycles=self.device.counters()[0]-before
        assert cycles==1+19*len(sc)+19
        typ='sparse' if k==2048 else 'expert'
        self.info_add(typ+'_calls')
        self.info_add(typ+'_cycles',cycles)
        self.info_add(typ+'_indices',len(ids))
        self.info_add(typ+'_changed_by_score_rounding',len(set(self.orig(scores,k))-set(ids)))
        # Host restores descending score order for repeatable reductions.
        return ids[np.argsort(-scores[ids],kind='stable')]

    def generator(self,name):
        if self.i>=0 and name in ('state','q','output') and (len(self.per_layer)==0 or self.per_layer[-1][0]!=self.i):
            self.per_layer.append([self.i,int(self.device.counters()[0]-self.last_cycle)])
            if self.i%4==0:print('layer',self.i,'clock edges so far',self.per_layer[-1][1],flush=True)
        return super().generator(name)

    def run(self):
        n.topk=self.select
        original_blocks=n.make_blocks
        if self.storage:
            def first_row(rng,count,fmt,width):
                assert (self.i,count,fmt,width)==(-1,96,'q8_0',3072)
                n.make_blocks=original_blocks
                return self.storage.embedding()
            n.make_blocks=first_row
        try: result=super().run()
        finally:
            n.topk=self.orig
            n.make_blocks=original_blocks
        if self.storage:
            self.storage.finish(self.routes)
        cycles=self.device.counters()[0]-self.last_cycle
        if self.with_bus:
            stats=self.device.stats()
            assert stats['pl_read_bytes']+stats['ps_read_bytes']==self.info['matrix_bytes']
            total=stats['pl_stream_cycles']+stats['ps_stream_cycles']
            if self.framed:
                assert stats['input_bytes']==self.info['act_beats']*4*self.bits+16*stats['commands']
                assert stats['output_bytes']==self.info['matrix_rows']*12
            else:total+=self.info['act_beats']+2*stats['commands']
            assert total==self.info['matrix_cycles']
            result['bus']=stats
        self.device.close()
        assert cycles==sum(self.info[k+'_cycles'] for k in ('matrix','recurrent','sparse','expert'))
        self.info_add('cycles_total',cycles)
        if not self.framed:assert self.info['recurrent_calls']==32 and self.info['sparse_calls']==8 and self.info['expert_calls']==28
        inv=simulate.workload(self.mix,4096)
        mats=[j for j in inv if j.unpack and j.macs]
        assert len(mats)==self.info['matrices']
        assert sum(j.macs for j in mats)==self.info['matrix_elements']
        assert sum(j.traffic for j in mats)==self.info['matrix_bytes']
        assert all((j.macs,j.traffic)==(row[3]*row[4],row[5]) for j,row in zip(mats,self.calls))
        assert result['n_logits']==262144 and np.isfinite(self.logits).all()
        result.update(kind="One full-shape, synthetic, host-assisted Verilator step. No checkpoint or board.",
                      rows_parallel=self.r,counters=dict(sorted(self.info.items())),per_op_starts=self.per_layer,
                      matrix_events=self.calls, matrix_event_columns=['layer','matrix','format','rows','cols','payload_bytes','cycles','chunks','iq2_holds'])
        return result

if __name__=='__main__':
    name=sys.argv[1] if len(sys.argv)>1 else 'iq2'
    step=StreamStep(7,'iq2' if name in ('backed','system') else name,with_bus=(name=='system'))
    if name in ('backed','system'):
        step.storage=Reads(Path('build/expert-banks.bin'))
    began=time.monotonic()
    result=step.run()
    if name in ('backed','system'):
        baseline=json.loads(Path('logs/forward-iq2.json').read_text())
        current=json.loads(json.dumps(result))
        if name=='backed':assert current==baseline
        else:
            for k in ('routes','argmax_for_regression','activation_rms','matrix_bytes_by_format','logits_rms','mix','past'):
                assert current[k]==baseline[k]
            for a,b in zip(current['matrix_events'],baseline['matrix_events']):assert a[:6]==b[:6]
            print('PASS',current['bus'])
        ref=np.load('build/output-iq2.npy')
        assert ref.tobytes()==step.logits.tobytes()
        print('PASS all 262,144 synthetic logit bit patterns, all 28 expert routes and matrix ledgers match the generated-on-demand run.')
        result['identical_backing_file_test']=True
    print('PASS',json.dumps(result['counters'],indent=2),flush=True)
    print('PASS',result['n_logits'],'finite logits. This uses synthetic weights.')
    print('Verilator host seconds including checks',round(time.monotonic()-began,1))
    Path(f'logs/forward-{name}.json').write_text(json.dumps(result,indent=1)+'\n')
    np.save(f'build/output-{name}.npy',step.logits)
