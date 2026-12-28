// Node-only parity and event smoke test. Uses a minimal DOM substitute, no browser dependency.
const fs = require('node:fs'),vm = require('node:vm'),assert = require('node:assert/strict');
const html = fs.readFileSync(__dirname+'/docs/index.html','utf8');
const script = html.split('<script>')[1].split('</script>')[0];
class NodeStub {
  constructor(id){this.id=id;this.dataset={};this.style={setProperty(k,v){this[k]=v}};this.classList={toggle(){}};this.hooks={};this.attrs={};this.children=[]}
  setAttribute(key,value){this.attrs[key]=value}
  getAttribute(key){return this.attrs[key]}
  showModal(){this.open=true}
  appendChild(child){this.children.push(child)}
  addEventListener(name,fn){this.hooks[name]=fn}
  closest(){return this}
  click(){if(this.hooks.click)this.hooks.click({target:this,detail:1})}
  remove(){}
}
const items = {};
for(const [_,id] of html.split('<script>')[0].matchAll(/ id="([^"]+)"/g)){
  assert(!items[id]);items[id]=new NodeStub(id);
}
const buttons = ['24','40','64'].map(n=>Object.assign(new NodeStub(''),{dataset:{ram:n}}));
let exportBlob = null;
const document = {
  body:new NodeStub('body'),createElement:tag=>new NodeStub(tag),
  querySelectorAll:q=>q==='[data-ram]'?buttons:[items.context,items.mac,items.dec,items.layout,items.reserve,items.peak],
  getElementById:id=>items[id]
};
const box=vm.createContext({document,Blob,URL:{createObjectURL:b=>{exportBlob=b;return 'download'},revokeObjectURL(){}},setTimeout:fn=>fn()});
items.trialClock.value='200';
items.trialDisk.value='500';
vm.runInContext(script,box);
assert.equal(items.left24.textContent,'436.3');
assert.equal(items.left40.textContent,'617.5');
const budgets=fs.readFileSync(__dirname+'/experiment/logs/budget.csv','utf8').trim().split(/\r?\n/).slice(1);
assert.equal(budgets.length,25);
for(const row of budgets){
  const [ram,mhz,speed,,matrix,io,left]=row.split(',').map(Number);
  items.trialClock.value=mhz;
  items.trialDisk.value=speed||500;
  items.trialClock.hooks.change();
  for (const [key,value] of Object.entries({matrix,io,left})){
    assert(Math.abs(+items[key+ram].textContent-value)<=0.0501,row);
  }
}
items.trialDisk.value=100;
items.trialDisk.hooks.change();
assert.equal(items.io24.textContent,'648.8');
assert.equal(items.io40.textContent,'0.0');
for(const name of ['nano-fpga-experiment.zip','nano-fpga-feasibility.pdf']){
  assert(html.includes('href="'+name+'"'));
  assert(fs.statSync(__dirname+'/docs/'+name).size>100000);
}
assert(html.includes('controls muted playsinline preload="none"'));
for(const file of ['nano-fpga-3d-poster.jpg','mistral-5-nano-fpga-3d.mp4','mistral-5-nano-fpga-3d-5s.mp4']){
  assert(html.includes('="'+file+'"'));
  assert(fs.statSync(__dirname+'/docs/'+file).size>10000);
}
const selectMix=id=>items.rows.hooks.click({target:{closest:()=>({dataset:{id}})},detail:1});
function checkDefault(){
  assert.equal(items.ssdLink.hidden,true);
  assert.equal(items.primaryValue.textContent,'27.10');
  assert.equal(items.rateUnit.textContent,'GiB required');
  assert.equal(items.metricValue.textContent,'25.03 GiB');
  assert.equal(items.roomNow.textContent,'12.90 GiB free');
  assert.equal(items.cacheNow.textContent,'40.0 MiB cache');
  assert.equal(items.bandwidthNow.textContent,'17.2 GB/s effective');
  assert.equal(items.caution.hidden,true);
  assert.equal(items.timing.attrs['aria-pressed'],'false');
  assert.equal(items.timeTitle.textContent,'Memory by component');
  assert(!items.rows.innerHTML.includes('4.91'));
}
function checkTiming(){
  items.timing.click();
  assert.equal(items.timing.attrs['aria-pressed'],'true');
  assert.equal(items.caution.hidden,false);
  assert.equal(items.rateUnit.textContent,'sim. tok/s');
  assert.equal(items.primaryValue.textContent,'4.91');
  assert.equal(items.timeTitle.textContent,'Simulated time per token');
}
checkDefault();
// The short contexts round to the same total. The cache readout should still change.
for(const [tokens,mib,required] of [[363,'3.5','27.07'],[1024,'10.0','27.07'],[4096,'40.0','27.10'],
  [16384,'160.0','27.22'],[32768,'320.0','27.37'],[131072,'1280.0','28.31'],[524288,'5120.0','32.06']]){
  items.context.value=tokens;items.context.hooks.change();
  assert.equal(items.cacheNow.textContent,mib+' MiB cache');
  assert.equal(items.primaryValue.textContent,required);
  assert.equal(items.metricValue.textContent,'25.03 GiB');
  assert.equal(items.bandwidthNow.textContent,'17.2 GB/s effective');
}
assert.equal(items.bytes.textContent,'4.38 GB');
selectMix('iq3');
assert.equal(items.fit.textContent,'Over capacity');
items.reset.click();
// The slider controls transfer time even when the timing column is hidden.
for(const [pct,bw,rate] of [[35,'8.6','2.48'],[95,'23.3','6.51']]){
  items.util.value=pct;items.util.hooks.input();
  assert.equal(items.bandwidthNow.textContent,bw+' GB/s effective');
  assert.equal(items.bw.textContent,bw+' GB/s');
  assert.equal(items.util.attrs['aria-valuetext'],pct+' percent, '+items.bandwidthNow.textContent);
  assert.equal(items.primaryValue.textContent,'27.10');
  assert.equal(items.roomNow.textContent,'12.90 GiB free');
  assert.equal(items.bytes.textContent,'3.31 GB');
  items.timing.click();
  assert.equal(items.primaryValue.textContent,rate);
  items.timing.click();
}
assert.equal(items.io24.textContent,'648.8');
items.reset.click();
checkDefault();
assert(html.includes('98,976') && html.includes('29,112'));
assert(html.includes('/hardware/results/replay.txt'));
assert(fs.existsSync(__dirname+'/docs/mistral-5-nano-memory.mp4'));
items.save.click();
exportBlob.text().then(text=>{
  for(const row of text.split('\n').slice(1))assert.deepEqual(row.split(',').slice(12,14),['','']);
}).catch(err=>{console.error(err);process.exitCode=1});
assert.equal(items.spare.textContent,'12.90 GiB free');
items.board.hooks.click({target:buttons[0]});
assert.equal(items.fit.textContent,'Over capacity');
assert.equal(items.ssdLink.hidden,false);
assert.equal(items.primaryValue.textContent,'27.10');
assert.equal(items.spare.textContent,'3.10 GiB short');
assert.equal(items.roomNow.textContent,'3.10 GiB short');
assert.equal(items.plot.style['--limit'],'37.5%');
assert.equal((items.rows.innerHTML.match(/class="extra"/g)||[]).length,4);
selectMix('iq1');
assert.equal(items.primaryValue.textContent,'21.85');
assert.equal(items.spare.textContent,'2.15 GiB free');
items.board.hooks.click({target:buttons[1]});
selectMix('iq3');
assert.equal(items.primaryValue.textContent,'37.60');
assert.equal(items.spare.textContent,'2.40 GiB free');
selectMix('iq2');
checkTiming();
items.timing.click();
checkDefault();
checkTiming();
items.board.hooks.click({target:buttons[0]});
assert.equal(items.primaryValue.textContent,'—');
selectMix('iq1');
assert.equal(items.primaryValue.textContent,'5.07');
items.util.value=60;items.util.hooks.input();
assert.equal(items.pct.textContent,'60%');
items.reset.click();
checkDefault();
checkTiming();
assert.equal(items.plot.style['--limit'],'62.5%');
assert.equal(items.advanced.hidden,true);
items.tune.click();
assert.equal(items.advanced.hidden,false);
assert.equal(items.tune.attrs['aria-expanded'],'true');
selectMix('iq2h');
assert.equal(items.primaryValue.textContent,'5.57');
assert.equal(items.spare.textContent,'13.65 GiB free');
items.board.hooks.click({target:buttons[2]});
assert.equal(items.plot.style['--limit'],'100%');
assert(!items.rows.innerHTML.includes('class="extra"'));
items.reset.click();
assert.equal(items.advanced.hidden,true);
assert.equal(items.tune.attrs['aria-expanded'],'false');
checkDefault();
checkTiming();
items.showSettings.click();
assert.equal(items.advanced.hidden,false);
items.peak.value='paper';items.peak.hooks.change();
assert.match(items.hwline.textContent,/34\.00 GB\/s peak \(paper bandwidth\)/);
assert.equal(items.primaryValue.textContent,'6.53');
assert.equal(items.bw.textContent,'23.8 GB/s');
assert.equal(items.bandwidthNow.textContent,'23.8 GB/s effective');
assert.equal(box.simulate('iq2',box.settings()).cycles,38287664);
items.reserve.value='0';items.reserve.hooks.change();
assert.equal(items.primaryValue.textContent,'6.64');
assert.equal(items.spare.textContent,'14.90 GiB free');
assert.equal(box.simulate('iq2',box.settings()).cycles,37640304);
items.save.click();
exportBlob.text().then(text=>{
  const [header,...rows]=text.split('\n');
  assert.match(header,/,peak_ps_gbs,peak_pl_gbs$/);
  assert.equal(rows.length,5);
  assert(rows.some(r=>r.includes(',37640304,')));
  for(const row of rows)assert.match(row,/,17,17$/);
}).catch(err=>{console.error(err);process.exitCode=1});
items.board.hooks.click({target:buttons[0]});
assert.equal(items.spare.textContent,'1.10 GiB short');
assert.equal(items.primaryValue.textContent,'—');
selectMix('iq2h');
assert.equal(items.spare.textContent,'0.35 GiB short');
items.reset.click();
assert.equal(items.peak.value,'base');
assert.equal(+items.reserve.value,2);
checkDefault();
for(const [file,mime] of [['fig8.jpg','jpeg'],['fig1.png','png'],['demo.jpg','jpeg']]){
  const data=fs.readFileSync(__dirname+'/assets/hummingbird-'+file).toString('base64');
  assert(html.includes('data:image/'+mime+';base64,'+data));
}
assert(html.includes('data:font/woff;base64,'));
assert(html.includes('https://doi.org/10.1145/3748173.3779189'));
assert(html.includes('https://creativecommons.org/licenses/by/4.0/'));
items.paperPhoto.src='figure8';
for(const entry of [items.viewBoard,items.viewPrices,items.viewCost]){
  items.figure.open=false;
  entry.click();
  assert.equal(items.figure.open,true);
  assert.equal(items.fullFigure.src,'figure8');
  assert.equal(items.zoom.attrs['aria-pressed'],'false');
  items.zoom.hooks.click({detail:0});
  assert.equal(items.zoom.attrs['aria-pressed'],'true');
}
items.save.click();
assert(exportBlob && exportBlob.size>200);
const scenarios=fs.readFileSync(__dirname+'/results/scenarios.csv','utf8').trim().split(/\r?\n/);
const keys=scenarios.shift().split(',');
for(const row of scenarios){
  const values=row.split(',');
  const r=Object.fromEntries(keys.map((k,i)=>[k,values[i]]));
  const out=box.simulate(r.mix,{ram:+r.board,context:+r.context,eff:+r.efficiency,mac:+r.mac_lanes,
    dec:+r.unpack_lanes,layout:r.layout,reserve:+r.reserve_gib});
  assert.equal(out.fit,r.fit==='True');
  assert.equal(out.need*2**30,+r.required_bytes);
  assert.equal(out.read,+r.traffic_bytes);
  assert.equal(out.cycles,r.cycles===''?null:+r.cycles);
}
assert.equal(scenarios.length,450);
console.log('Controls, downloads, export, 25 time budgets and all 450 reference cases passed.');
