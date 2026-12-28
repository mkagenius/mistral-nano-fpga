"""Write the offline interface using the exact same event inventory as the CLI."""
from base64 import b64encode
from collections import Counter
import json
from design import HERE,MIXES
from simulate import workload,inventory,BOARDS,CLOCK,LAUNCH,PHASES

def generate():
    data={'boards':BOARDS,'clock':CLOCK,'launch':LAUNCH,'phases':PHASES,'sets':{}}
    logs=HERE/'experiment'/'logs'
    study=json.loads((logs/'summary.json').read_text())
    digests=json.loads((logs/'output-digests.json').read_text())
    if digests['wide'] != digests['resident-wide']:
        raise ValueError('The two memory placements have different output scores')
    data['experiment']={
        'staged':study['runs']['wide']['cycles'],
        'resident':study['runs']['resident-wide']['cycles'],
        'bytes':study['storage']['staged_step_bytes']
    }
    for mix in MIXES:
        data['sets'][mix]={}
        for ctx in (363,1024,4096,16384,32768,131072,524288):
            c,state,read,experts=inventory(mix,ctx)
            jobs=workload(mix,ctx)
            attention=sum(j.capacity for j in jobs if j.name=='attention state')
            groups=Counter((j.phase,j.group,j.traffic,j.macs,j.unpack,j.tiles)
                           for j in jobs if j.traffic)
            data['sets'][mix][ctx]={'cap':c,'cache':state,'attention':attention,'read':read,'experts':experts,
                                    'jobs':[[*key,n] for key,n in groups.items()]}
    html=(HERE/'template.html').read_text()
    # Embed the fonts and all three photos so the simulator works offline.
    assets=HERE/'assets'
    photos={'{{DEMO}}':('hummingbird-demo.jpg','jpeg'),
            '{{FIG1}}':('hummingbird-fig1.png','png'),
            '{{FIG8}}':('hummingbird-fig8.jpg','jpeg')}
    for token in ('/*DATA*/','/*TYPE*/',*photos):
        assert html.count(token)==1, token
    html=html.replace('/*TYPE*/',(assets/'typography.css').read_text(encoding='utf-8'))
    for token,(name,format_) in photos.items():
        photo=b64encode((assets/name).read_bytes()).decode('ascii')
        html=html.replace(token,'data:image/'+format_+';base64,'+photo)
    html=html.replace('/*DATA*/',json.dumps(data,separators=(',',':')))
    (HERE/'docs').mkdir(exist_ok=True)
    (HERE/'docs/index.html').write_text(html, encoding='utf-8')
if __name__=='__main__':generate()
