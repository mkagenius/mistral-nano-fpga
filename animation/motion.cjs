const {createCanvas,GlobalFonts,ImageData}=require('@napi-rs/canvas'),fs=require('node:fs'),assert=require('node:assert/strict'),{once}=require('node:events');
const log='../experiment/logs/';
const disk=require(log+'reads-wide.json'),cpu=require(log+'forward-wide.json'),ram=require(log+'forward-resident-wide.json'),digest=require(log+'output-digests.json'),report=require(log+'summary.json');
assert.equal(digest.wide,digest['resident-wide']);assert.equal(cpu.n_logits,ram.n_logits);
assert.equal(disk.reads.length,41);assert.equal(disk.reads.reduce((v,a)=>v+a[3],0),64884736);
const cams=fs.readFileSync('camera.txt','utf8').trim().split('\n').map(r=>r.trim().split(/ +/).map(Number));
for(const [font,style] of [['dm-sans/DMSans_400Regular','Body'],['dm-sans/DMSans_700Bold','Strong'],['dm-mono/DMMono_400Regular','Digits']])GlobalFonts.registerFromPath('fonts/'+font+'.ttf',style);
const w=1080,h=1350,out=createCanvas(w,h),c=out.getContext('2d');
const off='#f1f7f8',muted='#b6c8ce',mint='#75fada',amber='#ffbf61',shade='#080d14',hair='#43535c',pi=Math.PI;
const n=val=>val.toLocaleString('en-US'),cl=(x)=>Math.min(1,Math.max(0,x)),ease=x=>cl(x)**2*(3-2*cl(x)),lerp=(a,b,t)=>a+(b-a)*t;
const bar=[0,...disk.reads.map(a=>a[3])].reduce((arr,x)=>[...arr,(arr.at(-1)||0)+x],[]),logits=n(cpu.n_logits),meg=x=>(x/1e6).toFixed(1),gib=(report.storage.all_resident_without_alignment/2**30).toFixed(2);
function label(s,x,y,size,color=off,font='Strong',align='left',maxWidth=962){
 c.save();c.font=size+'px '+font;c.textAlign=align;c.fillStyle=color;
 let width=c.measureText(s).width;if(width>maxWidth){let k=maxWidth/width;c.translate(x,y);c.scale(k,1);x=y=0;width=maxWidth}
 c.fillText(s,x,y);c.restore();return width;
}
function span(items,x,y,size,font='Strong',limit=963){
 c.save();c.font=size+'px '+font;let total=items.reduce((a,item)=>a+c.measureText(item[0]).width,0);c.translate(x,y);c.scale(Math.min(1,limit/total),1);let dx=0;
 for(let [txt,color] of items){c.fillStyle=color||off;c.fillText(txt,dx,0);dx+=c.measureText(txt).width}c.restore()
}
function gradient(y0,y1,alpha,end=0){
 const g=c.createLinearGradient(0,y0,0,y1);g.addColorStop(0,'rgba(8,13,20,'+alpha+')');g.addColorStop(.48,'rgba(8,13,20,'+(.79*alpha)+')');g.addColorStop(1,'rgba(8,13,20,'+end+')');c.fillStyle=g;c.fillRect(0,Math.min(y0,y1),1080,Math.abs(y0-y1))
}
function line(a,b,col,width=1){c.strokeStyle=col;c.lineWidth=width;c.beginPath();c.moveTo(...a);c.lineTo(...b);c.stroke()}
function dot(x,y,r,col){c.fillStyle=col;c.beginPath();c.arc(x,y,r,0,pi*2);c.fill()}
function glow(x,y,size,col,a){
 let g=c.createRadialGradient(x,y,.1,x,y,size);g.addColorStop(0,col);g.addColorStop(.27,col+'85');g.addColorStop(.61,col+'28');g.addColorStop(1,col+'00');
 c.save();c.globalAlpha*=a;c.globalCompositeOperation='lighter';c.fillStyle=g;c.fillRect(x-size,y-size,size*2,size*2);c.restore()
}
function lens(i){
 let [a,b,px,py,mag,dist,ox,oy,oz,lift,tilt,slide]=cams[i];let A=Math.sin(a),B=Math.cos(a),C=Math.sin(b),D=Math.cos(b);
 return (x,y,z,mobile=false)=>{
   if(mobile){let v=x+2.63,t=z-.31;
   x=-2.63+v*Math.cos(tilt)+t*Math.sin(tilt)+slide;z=.31-v*Math.sin(tilt)+t*Math.cos(tilt)+lift}
   x-=ox;y-=oy;z-=oz;let k=mag*dist/(dist-(A*D*x-B*D*y+C*z));
   return [px+(B*x+A*y)*k,py-(-A*C*x+B*C*y+D*z)*k]
 }
}
function objectLine(points,clr,width,glowWidth,al=1,fill=null){
 c.save();c.lineWidth=width;c.strokeStyle=clr;c.globalAlpha*=al;c.lineCap='round';c.lineJoin='round';

 c.beginPath();c.moveTo(...points[0]);for(let p of points.slice(1))c.lineTo(...p);if(fill){c.fillStyle=fill;c.fill()};
 if(glowWidth){c.save();c.globalAlpha*=.1;c.lineWidth=width+13;c.stroke();c.globalAlpha*=1.5;c.lineWidth=width+6;c.stroke();c.restore()}
 c.stroke();c.restore()
}
function perimeter(p,x,y,z,dx,dy,col,al=1,m=false){
 let pts=[[x-dx,y-dy],[x+dx,y-dy],[x+dx,y+dy],[x-dx,y+dy],[x-dx,y-dy]].map(([x,y])=>p(x,y,z,m));
 objectLine(pts,col,3.5,9,al);objectLine(pts,'#f3fffa',1.1,1,al*.8)
}
function burst(p,flow,alive,t,short=false){
 const color=flow==='ssd'?amber:mint;
 let ssd=flow==='ssd';
 let start=ssd?3.23:-3.04,end=ssd?.78:-1.114,go=ssd?-1:1;
 let count=0,impact=0;
 c.save();c.globalAlpha*=alive;
 if(ssd)perimeter(p,3.95,-.811,.45,.87,1.67,color,.77);
 else perimeter(p,-3.89,0,.567,1.222,2.656,mint,.83,true);
 function point(phase,lane){
   const f=phase,dy=(lane-1.5)*.372,yy=ssd?-.376:-.07;
   const slope=ease((f-.13)/.74),x=lerp(start,end,f),y=lerp(yy+dy, -.095+dy*.71,slope);
   return p(x,y,lerp(ssd?.56:.65,.454,f)+(.846+lane*.055)*Math.sin(f*pi));
 }
 const prog=cl(t);
 for(let lane=0;lane<4;lane++){
  const path=Array.from({length:38},(_,i)=>point(i/37,lane));
  objectLine(path,'#07090d',5,0,.41);objectLine(path,color,1.9,0,.54)
 }
 const nP=ssd?disk.reads.length:Math.ceil(ram.matrix_events.length/35);
 for(let i=0;i<nP;i++){
   const lane=ssd?(i===0?2:[3,13,23,33].indexOf(disk.reads[i][0])):i%4;
   const when=ssd?(i===0?0:.063+((i-1)*.0173+Math.floor((i-1)/10)*.018)):(i/(nP-1))*.784;
   const duration=ssd?.204:.18;
   let phase=(prog-when)/duration;
   if(phase>=1){count++;continue}
   if(phase<0)continue;
   const a=cl(phase); const path=Array.from({length:9},(_,k)=>point(Math.max(0,a-(8-k)*.017),lane));const pt=path[8];
   for(let k=2;k<9;k++)line(path[k-1],path[k],color+['00','10','29','38','52','78','AA','DA','FF'][k],2.6+k*.54);
   glow(...pt,30,color,.62);dot(...pt,5.4,color);dot(...pt,3.2,'#fffff6');
   impact+=Math.pow(a,11);
 }
 let ix=p(end,-.07,.53);glow(...ix,91,color,.095+.29*impact);
 perimeter(p,-.15,-.14,.426,.971,.973,color,.57+.26*cl(impact));
 c.restore();return count
}
function top(i,short,stage){
 glow(67,67,23,mint,.28);dot(67,67,7.2,mint);
 label('FPGA SIMULATION',88,76,27,mint,'Digits');label('SYNTHETIC WEIGHTS',1020,76,26,muted,'Digits','right');
}
function foot(i,stage,short){
 line([60,1249],[1020,1249],hair,1.4);
 label('Board concept based on Hummingbird+ by Jindong Li et al.',60,1301,26,'#a5b6bd','Body');
 let chapters=short?[0,59,91,118,150]:[0,75,165,279,336,411,495];
 let f=i/chapters.at(-1);
 let x=60;for(let j=1;j<chapters.length;j++){
   let right=60+960*chapters[j]/chapters.at(-1);line([x,1249],[right-4,1249],hair,3);
   if(60+f*960>x)line([x,1249],[Math.min(60+f*960,right-4),1249],mint,3);
   x=right+6;
 }
}
function countBlock(count,ssd,short=false){
 const tone=ssd?amber:mint;
 const total=short&&ssd?disk.reads.length:count;
 if(short&&ssd){
   const x=60,gap=960/disk.reads.length;
   for(let j=0;j<disk.reads.length;j++){
     line([x+gap*j+3,1048],[x+gap*(j+1)-3,1048],j<count?amber:'#4c5153',5);
   }
 }
 let bytes=ssd?bar[total]:0,read=ssd?String(total):'0';
 const countText=+read===1?' read':' reads';
 const x=60,Y=1144;
 span([[read,tone],[countText,off]],x,Y,78,'Strong',430);
 span([[bytes<10000&&bytes>0?'4.1':bytes>0?meg(bytes):'0',tone],[bytes<10000&&bytes>0?' KB':' MB',off]],560,Y,78,'Strong',457);
 label('Storage traffic for one simulated decode step',x,Y+60,38,muted,'Body');
}
function memorySwap(p,t){
 let before=cl((.46-t)*6),after=cl((t-.53)*6),g=cl(t*1.7);
 if(before>0)perimeter(p,-3.895,0,.594,1.215,2.65,amber,before,true);
 if(after>0)perimeter(p,-3.895,0,.594,1.215,2.65,mint,after,true);
 perimeter(p,1.94,-.191,.199,.607,1.612,mint,.65);
}
function proof(short){
 if(!short){
  span([['All '],[logits,mint],[' scores']],60,181,85);
  label('matched bit for bit.',60,270,85);
 }else{
  label('Mistral 5 Nano',60,178,81);span([[logits,mint],[' identical scores']],60,256,69)
 }
 label('24 GiB + SSD',60,1110,46,off);label('40 GiB RAM',60,1193,46,off);
 label('41 reads',722,1110,41,off,'Body','right');label('0 reads',722,1193,41,off,'Body','right');label(meg(disk.total)+' MB',1019,1110,47,amber,'Strong','right');label('0 MB',1019,1193,47,mint,'Strong','right');
 line([60,1140],[1020,1140],hair,1.6)
}
// Each raised cell represents a multiplier. Layer activity and the running
// count are sequenced from the simulation, with time compressed for display.
const totalCycles=cpu.counters.matrix_cycles;
const cum=[];let cyc=0;for(const e of cpu.matrix_events){cyc+=e[6];cum.push(cyc)}
assert.equal(cyc,totalCycles);assert.equal(cum.length,989);
function silicon(p,t){
  let clock=totalCycles*cl((t-.065)/.815);
  let done=cum.findIndex(ct=>ct>clock);if(done===-1)done=cum.length;
  const layer=cpu.matrix_events[Math.min(done,cum.length-1)][0];
  const show=ease(t/.155)*ease((1-t)/.105);
  c.save();c.globalAlpha=show;
  const z=.466;
  const pt=(x,y,h=0)=>p(-.15+x,-.14+y,z+h);
  const face=(vertices,tint,stroke=null,width=1)=>{
   c.beginPath();c.moveTo(...vertices[0]);for(const v of vertices.slice(1))c.lineTo(...v);c.closePath();
   c.fillStyle=tint;c.fill();if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}
  };
  face([pt(-.897,-.897),pt(.897,-.897),pt(.897,.897),pt(-.897,.897)],'#091f26',mint,2.6);
  for(const sg of [-1,1]){
   for(let a=0;a<37;a++){let x=(a-18)*.0428;line(pt(x,sg*.835),pt(x,sg*.874),a%9===2?mint:'#98ac9f',3.4)}
   for(let a=0;a<23;a++){let v=(a-11)*.068;line(pt(.818*sg,v),pt(.874*sg,v),a%6===1?mint:'#68867d',3)}
  }
  for(let j=7;j>=0;j--)for(let k=0;k<16;k++){
    const x=(k-7.5)*.098+(k>=8?.011:-.011),y=(j-3.5)*.193+(j>=4?.018:-.018);
    const a=.038,b=.072;
    let phase=(t*3.75-(k+.83*j)/15+1);
    const value=.24+.72*Math.pow((1+Math.cos(phase*pi*2))/2,2)+.04*Math.sin((layer+j*3+k)*1.5);
    const top=.025+.121*value;
    let tint='rgb('+Math.round(22+100*value)+','+Math.round(93+161*value)+','+Math.round(95+124*value)+')';
    const p0=pt(x-a,y-b,top),p1=pt(x+a,y-b,top),p2=pt(x+a,y+b,top),p3=pt(x-a,y+b,top);
    face([pt(x-a,y-b),pt(x+a,y-b),p1,p0],'#0e4a4b');face([pt(x+a,y-b),pt(x+a,y+b),p2,p1],'#258879');
    face([p0,p1,p2,p3],tint,'#92fae555',1.1);
    if(value>.82)glow(...pt(x,y,top),33,mint,.16)
  }
  c.restore();
  return done
}
function draw(f,short){
 let i=f,sc=0,phase=0,ti=0;
 if(!short){if(f>=75&&f<165)i=405+f-75;else if(f>=165)i=f-90}
 if(short){
   if(f<59){i=Math.round(79+f/58*108);sc=1;phase=f/58;ti=.5}
   else if(f<91){i=Math.round(189+(f-59)/31*56);sc=2;phase=(f-59)/31}
   else if(f<118){i=Math.round(247+(f-91)/26*73);sc=3;phase=(f-91)/26}
   else{i=Math.round(321+(f-118)/31*83);sc=4;phase=(f-118)/31}
 }else{
   const marks=[0,75,189,246,321,405,495];
   sc=marks.findLastIndex(j=>j<=i);phase=(i-marks[sc])/(marks[sc+1]-marks[sc]);ti=(i-marks[sc])/30;
 }
 const p=lens(i);
 const file='frames/'+('0000'+i).slice(-4)+'.rgba';
 const bytes=fs.readFileSync(file);assert.equal(bytes.length,w*h*4);
 c.putImageData(new ImageData(new Uint8ClampedArray(bytes.buffer,bytes.byteOffset,bytes.length),w,h),0,0);
 c.lineCap='round';
 let count=0;
 if(sc===1||sc===3){
   let ssd=sc===1,live=short?.92:ease(phase*10)*ease((1-phase)*12);
   const flow=ssd?cl((phase-.021)/.77):cl((phase-.048)/.93);
   count=burst(p,ssd?'ssd':'ram',live,flow,short);
 }
 if(sc===2)memorySwap(p,phase);
 if(sc===5)count=silicon(p,phase);
 gradient(0,sc===5?461:sc===1?397:365,sc===5?1:.962);
 gradient(1350,sc===5?876:sc===1?906:971,.999);
 top(f,short,sc);
 if(sc===0){
  label('Mistral 5 Nano',60,181,89);
  span([['on a '],['24 GiB',amber],[' board?']],60,274,89);
  span([['Our IQ2 mix needs '],[gib+' GiB',amber],['.']],60,1123,60);
  label('That includes 2 GiB reserved for the system.',60,1191,38,muted,'Body')
 }else if(sc===1||sc===3){
  if(!short){
   span([[sc===1?'24 GiB':'40 GiB',sc===1?amber:mint],[sc===1?' + SSD':' of RAM']],60,183,86);
   label(sc===1?'The SSD supplies one row and 40 experts.':'All the weights now fit in memory.',60,249,44,off,'Body');
  }else{
   label('Mistral 5 Nano',60,175,81);label(sc===1?'24 GiB + SSD':'40 GiB of RAM',60,253,67,sc===1?amber:mint);
  }
  countBlock(count,sc===1,short);
 }else if(sc===2){
  label('Swap the RAM module',60,178,78);
  label('The onboard 8 GiB stays in place.',60,246,43,off,'Body');
  // The projected module and onboard RAM are already outlined.
  label('16 GiB',63,1170,85,phase<.43?amber:muted);label('32 GiB',1017,1170,85,phase>.49?mint:muted,'Strong','right');
  let start=397,end=683,x=lerp(start,end,cl(phase*1.7));line([start,1142],[end,1142],hair,4);line([start,1142],[x,1142],mint,5);
  objectLine([[x-19,1124],[x,1142],[x-19,1160]],mint,5,0);
 }else if(sc===5){
  span([['128 ',mint],['FPGA multipliers']],60,181,80);
  label('The CPU handles routing and attention.',60,249,43,off,'Body');
  span([[String(count),mint],[' matrix products']],60,1130,76);
  label('One simulated decode step',60,1196,38,muted,'Body');
 }else if(sc===4){
  proof(short)
 }
 foot(f,sc,short)
}
async function main(){
 const args=process.argv.slice(2),short=args[0]==='short',frames=short?150:495;
 if(args.length>1){
  for(let a of args.slice(1)){draw(+a,short);fs.writeFileSync('preview/'+args[0]+a+'.png',out.toBuffer('image/png'))}return;
 }
 for(let f=Number(process.env.START||0);f<Number(process.env.END||frames);f++){
  draw(f,short);const data=out.data();
  if(!process.stdout.write(data))await once(process.stdout,'drain');
 }
}
main().catch(e=>{console.error(e);process.exitCode=1})
