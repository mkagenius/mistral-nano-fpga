// Node-only parity and event smoke test. Uses a minimal DOM substitute, no browser dependency.
const fs = require('node:fs'),vm = require('node:vm'),assert = require('node:assert/strict');
const html = fs.readFileSync(__dirname+'/docs/index.html','utf8');
const script = html.split('<script>')[1].split('</script>')[0];
class NodeStub {
  constructor(id){this.id=id;this.dataset={};this.style={setProperty(k,v){this[k]=v}};this.classList={toggle(){}};this.hooks={};this.attrs={};this.children=[]}
  setAttribute(key,value){this.attrs[key]=value}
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
  querySelectorAll:q=>q==='[data-ram]'?buttons:[items.context,items.mac,items.dec,items.layout,items.reserve],
  getElementById:id=>items[id]
};
const box=vm.createContext({document,Blob,URL:{createObjectURL:b=>{exportBlob=b;return 'download'},revokeObjectURL(){}},setTimeout:fn=>fn()});
vm.runInContext(script,box);
assert.equal(items.speed.textContent,'4.91');
assert.equal(items.spare.textContent,'12.90 GiB free');
items.board.hooks.click({target:buttons[0]});
assert.equal(items.fit.textContent,'Over capacity');
assert.equal(items.speed.textContent,'—');
assert.equal(items.plot.style['--limit'],'37.5%');
assert.equal((items.rows.innerHTML.match(/class="extra"/g)||[]).length,4);
const selectMix=id=>items.rows.hooks.click({target:{closest:()=>({dataset:{id}})},detail:1});
selectMix('iq1');
assert.equal(items.speed.textContent,'5.07');
items.util.value=60;items.util.hooks.input();
assert.equal(items.pct.textContent,'60%');
items.reset.click();
assert.equal(items.speed.textContent,'4.91');
assert.equal(items.plot.style['--limit'],'62.5%');
assert.equal(items.advanced.hidden,true);
items.tune.click();
assert.equal(items.advanced.hidden,false);
assert.equal(items.tune.attrs['aria-expanded'],'true');
selectMix('iq2h');
assert.equal(items.speed.textContent,'5.57');
assert.equal(items.spare.textContent,'13.65 GiB free');
items.board.hooks.click({target:buttons[2]});
assert.equal(items.plot.style['--limit'],'100%');
assert(!items.rows.innerHTML.includes('class="extra"'));
items.reset.click();
assert.equal(items.advanced.hidden,true);
assert.equal(items.tune.attrs['aria-expanded'],'false');
assert.equal(items.speed.textContent,'4.91');
assert(html.includes('data:image/jpeg;base64,')&&html.includes('data:font/woff;base64,'));
assert(html.includes('https://doi.org/10.1145/3748173.3779189'));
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
console.log('Controls, export and all 450 reference cases passed.');
