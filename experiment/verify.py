"""Audit the stored evidence with the Python standard library. Use --refresh after a replay."""
import csv,io,json,sys,hashlib
from pathlib import Path
from collections import Counter
from math import isfinite
if not __debug__: raise SystemExit("Python assertions must be enabled.")
base=Path(__file__).resolve().parent
root=base/'logs'
refresh='--refresh' in sys.argv
def read(key):
    return json.loads((root/(key+'.json')).read_text())
def save(file,data):
    p=root/file
    if refresh:p.write_text(data)
    else:assert p.read_text()==data,file
def resources(item):
    c=Counter(read(item)['design']['num_cells_by_type'])
    return dict(lut_logic=sum(c[f'LUT{i}'] for i in range(1,7)),ff=sum(c[i] for i in c if i.startswith('FD')),
                bram36=c['RAMB36E2']+c['RAMB18E2']*.5,dsp=c['DSP48E2'])
def add(*items):
    return {k:sum(d[k] for d in items) for k in items[0]}
def memory(d):
    used=0
    entries=d['allocations']
    if isinstance(entries,dict):entries=entries.values()
    for e in entries:
        assert e['offset']%4096==0 and e['offset']>=used and e['bytes']>=0
        used=e['offset']+e['bytes']
    assert used==d['used']
    if d['capacity']:assert d['capacity']==d['used']+d['free'] and d['free']>=0

results={}
parts={k:resources(k) for k in ['core1','core2','core4','system','link','wide']}
spec=dict(lut_logic=70560,ff=141120,bram36=216,dsp=360)
mig=dict(lut_logic=14969,ff=20274,bram36=25.5,dsp=3)
dma=dict(lut_logic=3264,ff=5590,bram36=8,dsp=0)
results['mapping']=dict(yosys=parts,capacity=spec,hummingbird_fig9_mig=mig,
     amd_xcku5p_UltraScalePlus_mm2s_128DW_2_200=dma,
     arithmetic_only_wide_plus_mig_plus_dma=add(parts['wide'],mig,dma))
lo=read('layout')
hi=read('resident')
for v in [lo['PL'],lo['PS'],lo['SSD'],hi['PL'],hi['PS']]:memory(v)
s=lo['summary']
assert s['bytes_per_pair']==2*768*4096//256*66
assert s['bank_bytes']==512*s['bytes_per_pair']
assert len(s['pl_layers'])==17 and len(s['ps_layers'])==7 and len(s['offloaded_layers'])==4
assert len(set(s['pl_layers']+s['ps_layers']+s['offloaded_layers']))==28
host_copy=sum(((a['bytes']+4095)//4096)*4096 for a in lo['PL']['allocations'] if
              any(k in a['name'] for k in ('parameters','state','output norm')))
assert host_copy==84295680 and host_copy<lo['PS']['free']
payload=4096+40*s['bytes_per_pair']
assert lo['SSD']['used']==262144*4096+4*s['bank_bytes']
assert s['nvme_payload_per_step']==payload==64884736
results['storage']=dict(custom_weights=s['iq2_bytes'],model_state=s['state_bytes'],
     all_resident_without_alignment=s['iq2_bytes']+s['state_bytes']+2**31,
     free_24_ps=lo['PS']['free'],free_24_pl=lo['PL']['free'],optional_processor_copy=host_copy,
     free_24_ps_after_copy=lo['PS']['free']-host_copy,staged_step_bytes=payload,
     backing_file_bytes=lo['SSD']['used'],resident_plan_free_ps=hi['PS']['free'],
     resident_plan_free_pl=hi['PL']['free'])
def check_reads(suffix,job,token=0):
    trace=read(suffix if suffix.startswith('chain-') else 'reads'+suffix)
    rows=trace['reads']
    assert rows[0]==[-1,token,token*4096,4096] and len(rows)==41
    assert sum(r[3] for r in rows)==trace['total']==payload
    for i,layer in enumerate(s['offloaded_layers']):
        assert [z[1] for z in rows if z[0]==layer]==job['routes'][str(layer)]
        for bank,expert,offset,size in rows[1+i*10:11+i*10]:
            assert bank==layer and 0<=expert<512 and size==s['bytes_per_pair']
            assert offset==2**30+i*s['bank_bytes']+expert*size
checks={}
cases=('iq2','iq2h','backed','system','link','resident','wide','resident-wide')
for case in cases:
    d=read('forward-'+case)
    c=d['counters']
    rows=d['matrix_events']
    assert len(rows)==c['matrices']==989
    assert c['matrix_rows']==sum(r[3] for r in rows)==2765856
    assert c['matrix_elements']==sum(r[3]*r[4] for r in rows)==5951815680
    assert c['matrix_cycles']==sum(r[6] for r in rows)
    assert c['matrix_chunks']==sum(r[7] for r in rows)==1156
    assert c['matrix_bytes']==sum(r[5] for r in rows)
    assert c['cycles_total']==c['matrix_cycles']+sum(c.get(k+'_cycles',0) for k in ['recurrent','sparse','expert'])
    for layer,name,fmt,n,m,byte,cycles,chunks,_ in rows:
        b,t={'iq2_xxs':(256,66),'q4_0':(32,18),'q8_0':(32,34)}[fmt]
        assert n*m*t==b*byte and cycles>0 and chunks==(n+4095)//4096
    assert d['seed']==7 and d['past']==4095 and d['n_logits']==262144 and isfinite(d['logits_rms'])
    assert len(d['routes'])==28 and all(len(set(ids))==len(ids)==10 for ids in d['routes'].values())
    if 'bus' in d:
        b=d['bus']
        assert b['commands']==1156 and b['pl_read_bytes']+b['ps_read_bytes']==c['matrix_bytes']==3213809664
        assert b['max_outstanding']<=8
        if case!='system':
            assert b['input_bytes']==16*1156+c['act_beats']*(64 if 'wide' in case else 48)
            assert b['output_bytes']==12*c['matrix_rows']
            assert c['host_gdp']==32 and c['host_topk']==36
            assert d['identical_activation_oracle']
    checks[case]=dict(cycles=c['cycles_total'],matrix_bytes=c['matrix_bytes'],argmax=d['argmax_for_regression'])
    if case in ('backed','system'):assert d['identical_backing_file_test']
    if case in ('system','wide','link'):check_reads('' if case=='system' else '-'+case,d)
digests={} if refresh else read('output-digests')
for a,b in [('iq2','backed'),('iq2','system'),('link','resident'),('wide','resident-wide')]:
    u,v=read('forward-'+a),read('forward-'+b)
    assert all(u[k]==v[k] for k in ['argmax_for_regression','activation_rms','logits_rms','routes'])
    assert [x[:6] for x in u['matrix_events']]==[x[:6] for x in v['matrix_events']]
    if refresh:
        h=lambda k:hashlib.sha256((base/'build'/f'output-{k}.npy').read_bytes()).hexdigest()
        for name in (a,b):digests[name]=h(name)
    assert digests[a]==digests[b] and len(digests[a])==64
save('output-digests.json',json.dumps(digests,indent=2)+'\n')
results['runs']=checks
results['floor']={}
for case in ('wide','resident-wide'):
    t=read('forward-'+case)
    b,c=t['bus'],t['counters']
    # 1 word for every 64 or 16 bytes. The 512-bit PL IQ2 path also needs
    # an extra cycle for each 64-byte code beat (32 of every 33 words).
    # Activation frames come first, in the same serial command timeline.
    iq_pl=c['iq2_xxs_bytes']-b['ps_read_bytes']
    assert iq_pl%2112==0 and b['input_bytes']%16==0
    floor=b['pl_read_bytes']//64+b['ps_read_bytes']//16+iq_pl//66+b['input_bytes']//16
    assert floor<c['cycles_total'] and floor*5>266000000
    results['floor'][case]=dict(cycles=floor,min_MHz_at_five=floor*5/1e6)

results['cpu']=dict(sparse_state_mac_terms=8*(2048*16*256*2+4096*4*128),
                    recurrent_convolution_mac_terms=32*(7*24*128*64+4*16896))
seeds=read('seeds')
assert sorted(map(int,seeds))==list(range(7,12))
results['precision']={}
for k in ('activations','wide'):
    assert seeds['7'][k]['argmax']==checks['wide' if k=='wide' else 'link']['argmax']
    results['precision'][k]=dict(shared_expert_slots=sum(v[k]['shared_expert_slots'] for v in seeds.values()),
           total_slots=1400,same_top_id=sum(v[k]['same_top_id'] for v in seeds.values()),runs=5,
           min_cosine=min(v[k]['cosine'] for v in seeds.values()),max_cosine=max(v[k]['cosine'] for v in seeds.values()))
feedback=read('sequence')
assert feedback['identical_cpu'] and len(feedback['steps'])==3
token=0
results['feedback']=[]
for pos,d in enumerate(feedback['steps'],4094):
    assert d['position']==pos and d['input_row']==token and 0<=d['next_id']<262144
    assert d['counters']['matrix_rows']==2765856 and d['counters']['matrices']==989
    assert d['bus']['commands']==1156 and d['counters']['matrix_bytes']==3213809664
    assert len(d['routes'])==28 and len(d['index_trace'])==8
    assert len(d['logit_digest'])==len(d['state_digest'])==64
    check_reads('chain-reads-'+str(pos),d,token)
    results['feedback'].append([pos,token,d['next_id']])
    token=d['next_id']
results['usd']=dict(paper_board=150,paper_chip=45,non_fpga_batch_inputs=105,
    chip_ceiling_for_300_without_extras=195,chip_plus_module_ceiling_for_40_without_extras=228,
    win_source_single=117.771,mouser_single=1408.43,hybrid_examples_only=[222.771,1513.43])
results['gguf_file_bytes']={'UD-IQ2_XXS':26760020512,'UD-Q2_K_XL':38325811744,'UD-IQ3_XXS':41400149536}
csv_buffer=io.StringIO()
table=csv.writer(csv_buffer,lineterminator='\n')
table.writerow(['plan_gib','assumed_mhz','assumed_effective_storage_MB_per_second','rtl_cycles',
    'rtl_ms','storage_ms','remaining_ms_for_1_token_per_second','remaining_ms_for_2_tokens_per_second'])
for gib,name in [(24,'wide'),(40,'resident-wide')]:
    count=checks[name]['cycles']
    for mhz in [100,150,200,250,266]:
        for disk in ([100,250,500,1000] if gib==24 else [0]):
            onchip=count/(1000*mhz)
            io_ms=payload/(disk*1000) if disk else 0
            table.writerow([gib,mhz,disk,count]+[round(x,4) for x in (onchip,io_ms,1000-onchip-io_ms,500-onchip-io_ms)])
save('budget.csv',csv_buffer.getvalue())
save('summary.json',json.dumps(results,indent=2)+'\n')
print('PASS 8 single-step logs, 3 feedback steps, both capacity maps, 6 storage traces, 6 mappings, 5 precision trials.')
print('16-bit matrix subsystem',parts['wide'])
print('Simulated matrix cycles',checks['wide']['cycles'],'and',checks['resident-wide']['cycles'])
print('One-step sensitivity',results['precision'])
print('No measured hardware, model quality, clock frequency or power.')
