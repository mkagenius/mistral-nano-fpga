import json
from collections import Counter
from dataclasses import replace
import unittest
from design import (BLOCKS, GIB, MIXES, V, E, K, F, L, HERE, LAYERS, packed)
from simulate import (workload, inventory, Spec, run, BOARDS, placement, CLOCK)
from numeric import np, unpack

class Decode(unittest.TestCase):
    def test_packed_blocks(self):
        raw=json.loads((HERE/'vendor/decoder-vectors.json').read_text())
        self.assertEqual(set(raw),set(BLOCKS))
        for fmt,item in raw.items():
            with self.subTest(fmt=fmt):
                inp=np.frombuffer(bytes.fromhex(item['input']),np.uint8).reshape(-1,BLOCKS[fmt][1])
                oracle=np.frombuffer(bytes.fromhex(item['expected']),'<f4')
                np.testing.assert_array_equal(unpack(inp,fmt).ravel(),oracle)

    def test_shapes(self):
        self.assertEqual(Counter(a for a,f in LAYERS),{'M':32,'*':8})
        self.assertEqual(Counter(f for a,f in LAYERS),{'E':28,'-':4,'':8})
        js=workload('iq2',4096)
        self.assertEqual(sum(j.unpack for j in js),5951818752)
        self.assertEqual(sum(j.unpack for j in js if j.group==1),28*10*2*768*4096)
        static=inventory('iq2',4096)[0][1]
        self.assertEqual(static,28*512*packed(2*L*F,'iq2_xxs'))
        self.assertEqual(static,23253221376)

    def test_numerical_read_ledger(self):
        for mix in MIXES:
            with self.subTest(mix=mix):
                d=json.loads((HERE/'results'/f'{mix}.json').read_text())
                self.assertEqual(d['n_logits'],V)
                self.assertEqual(d['mix'],mix)
                self.assertEqual(d['sublayers'],72)
                self.assertEqual(len(d['routes']),28)
                self.assertEqual(len(d['activation_rms']),40)
                self.assertTrue(np.isfinite(d['activation_rms']).all())
                self.assertLess(max(d['activation_rms']),10)
                self.assertTrue(0<d['logits_rms']<100)
                for i,ids in d['routes'].items():
                    self.assertEqual(LAYERS[int(i)][1],'E')
                    self.assertEqual(len(set(ids)),K)
                    self.assertTrue(all(0<=e<E for e in ids))
                js=workload(mix,d['past']+1)
                measured=Counter()
                for i,name,fmt,n,w,b in d['matrix_events']:
                    self.assertEqual(packed(n*w,fmt),b)
                    if name.startswith('expert-'):
                        _,e,side=name.split('-')
                        slot=d['routes'][str(i)].index(int(e))
                        name=f'slot-{slot}-{side}'
                    measured[i,name,n*w]+=b
                expected=Counter({(j.layer,j.name,j.unpack):j.traffic for j in js if j.unpack})
                self.assertEqual(measured,expected)
                self.assertEqual(sum(measured.values()),d['bytes_read'])

class Timing(unittest.TestCase):
    def test_sizing(self):
        flags={mix:[run(Spec(mix,b))[0]['fit'] for b in BOARDS] for mix in MIXES}
        self.assertEqual(flags,{'iq1':[True]*3,'iq2':[False,True,True],'iq2h':[False,True,True],
                             'iq3':[False,True,True],'mx4':[False,False,True]})
        o,trace=run(Spec('iq2',24),True)
        self.assertIsNone(o['tps'])
        self.assertFalse(trace)
        self.assertGreater(o['weights_bytes'],24*GIB)
    def test_reservation(self):
        self.assertFalse(run(Spec('iq1',24,reserve_gib=5))[0]['fit'])
        self.assertFalse(run(Spec('iq3',40,524288))[0]['fit'])
        self.assertRaises(ValueError,Spec,context=0)
        self.assertRaises(ValueError,Spec,efficiency=0)
        self.assertRaises(ValueError,Spec,peak_ps=-1)
    def test_cache(self):
        for mix in MIXES:
            a,b,c=[run(Spec(mix,64,n))[0] for n in [2048,2049,4096]]
            self.assertEqual(a['weights_bytes'],b['weights_bytes'])
            self.assertEqual(b['state_bytes']-a['state_bytes'],8*640*2)
            self.assertEqual(c['traffic_bytes']-b['traffic_bytes'],8*128*2*(4096-2049))
            self.assertGreater(b['traffic_bytes'],a['traffic_bytes'])
    def test_placement(self):
        for mix in MIXES:
            for board in BOARDS:
                for ctx in (1,363,4096,131072,1048576):
                    for layout in ['hot','capacity']:
                        s=Spec(mix,board,ctx,layout=layout)
                        cap=inventory(mix,ctx)[0]
                        p,q,w,v=BOARDS[board]
                        avail=[(p-2)*GIB,q*GIB]
                        z=placement(cap,avail,[w,v],layout)
                        if z:
                            self.assertTrue(all(0<=r<=1 for r in z))
                            a=sum(r*x for r,x in zip(z,cap))
                            self.assertLessEqual(a,avail[0]+.001)
                            self.assertLessEqual(sum(cap)-a,avail[1]+.001)
                        else: self.assertGreater(sum(cap),sum(avail))
    def test_perfetto(self):
        for mix in MIXES:
            s=Spec(mix,64)
            o,t=run(s,True)
            self.assertEqual(o['traffic_bytes'],sum(j['args']['bytes'] for j in t))
            self.assertEqual(o['traffic_bytes'],o['ps_bytes']+o['pl_bytes'])
            self.assertEqual(o['cycles'],sum(j['args']['cycles'] for j in t))
            self.assertAlmostEqual(o['ms'],sum(o['phase_ms']))
            self.assertAlmostEqual(o['ms'],sum(o['limited_ms']))
            self.assertAlmostEqual(o['ms']*1000,t[-1]['ts']+t[-1]['dur'])
            self.assertAlmostEqual(o['cycles']*o['tps'],CLOCK)
            self.assertLessEqual(o['tps']*o['traffic_bytes']/1e9,o['sustained_gbs'])
            self.assertLessEqual(o['tps']*sum(j.unpack for j in workload(mix,4096)),s.unpack_lanes*CLOCK)
    def test_speed_controls(self):
        s=Spec()
        normal=run(s)[0]['tps']
        for k in [dict(efficiency=60),dict(mac_lanes=32),dict(unpack_lanes=16),
                  dict(peak_ps=2),dict(peak_pl=2),dict(layout='capacity')]:
            self.assertLess(run(replace(s,**k))[0]['tps'],normal)
        self.assertGreater(run(replace(s,efficiency=84))[0]['tps'],normal)
        self.assertGreater(run(replace(s,board=64))[0]['tps'],normal)
        self.assertGreater(run(replace(s,mix='iq2h'))[0]['tps'],normal)
if __name__=='__main__': unittest.main()
