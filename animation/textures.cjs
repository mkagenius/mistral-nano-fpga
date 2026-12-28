const {createCanvas,GlobalFonts}=require('@napi-rs/canvas'),fs=require('fs');
for(const [font,style] of [['dm-sans/DMSans_400Regular','Regular'],['dm-sans/DMSans_700Bold','Bold'],['dm-mono/DMMono_400Regular','Mono']]) GlobalFonts.registerFromPath('fonts/'+font+'.ttf',style);
let seed=19277;
const rand=()=>((seed=seed*16807%2147483647)-1)/2147483646;
let c;
function tex(id,w,h,color,draw){
 let t=createCanvas(w,h);c=t.getContext('2d');c.fillStyle=color;c.fillRect(0,0,w,h);draw(w,h);
 fs.writeFileSync('tex'+id+'.rgba',c.getImageData(0,0,w,h).data)
}
function text(s,sz,x,y,col,f='Mono'){c.font=sz+'px '+f;c.fillStyle=col;c.fillText(s,x,y)}
function line(x,y,X,Y,col,r){c.beginPath();c.strokeStyle=col;c.lineWidth=r;c.moveTo(x,y);c.lineTo(X,Y);c.stroke()}
function barcode(x,y,w,h,col){for(let a=0;a<w;){let z=1+Math.floor(rand()*5);c.fillStyle=col;c.fillRect(x+a,y,z,h);a+=z+1+Math.floor(rand()*5)}}
function qr(x,y,n,sz,col){for(let a=0;a<n;a++)for(let b=0;b<n;b++)if(rand()<.5||b===0||a===n-1){c.fillStyle=col;c.fillRect(x+a*sz,y+b*sz,sz,sz)}}
function trace(x,y,count,dx,dy,len,gap,col,thick){for(let n=0;n<count;n++){
 c.beginPath();c.strokeStyle=col;c.lineWidth=thick;c.moveTo(x+n*gap,y);c.lineTo(x+n*gap,y+dy*.3+n*gap*.4);c.lineTo(x+dx+n*gap,y+dy+n*gap*.4);c.lineTo(x+dx+n*gap,y+dy+len);c.stroke()}}
tex(0,2048,1536,'#135347',(w,h)=>{
 const grad=c.createLinearGradient(40,h,2020,0);grad.addColorStop(0,'#103832');grad.addColorStop(.58,'#135549');grad.addColorStop(1,'#205b52');c.fillStyle=grad;c.fillRect(0,0,w,h);
 for(let j=0;j<120;j++){
   c.save();c.translate(rand()*w,rand()*h);c.rotate(Math.floor(rand()*4)*Math.PI/2);
   trace(0,0,Math.floor(rand()*5)+2,40+rand()*130,50+rand()*120,30+rand()*140,6,rand()<.5?'#0b30294a':'#52977836',2);c.restore()
 }
 for(let i=0;i<480;i++){let x=rand()*w,y=rand()*h;c.fillStyle='#326955';c.beginPath();c.arc(x,y,3.4,0,7);c.fill();c.fillStyle='#0e3731';c.beginPath();c.arc(x,y,2,0,7);c.fill()}
 for(let s of [-1,1]){c.save();c.translate(1024,786);c.rotate(s*Math.PI/2);
 for(let n=0;n<7;n++)trace((n-3)*67,112,8,50*(n-3),169,390,6.7,'#79b89865',2.3);
 c.restore()}
 for(let n=0;n<5;n++)trace(870+n*73,195,8,32,75,299,7,'#5ca89877',2);
 let silk='#b0d3ba';c.strokeStyle=silk;c.lineWidth=3;
 for(let [x,y,a,b] of [[174,180,408,1203],[1637,502,342,839],[819,594,389,398],[693,1436,822,82],[1272,430,274,655]])c.strokeRect(x,y,a,b);
 text('PS - DDR4',25,1284,415,silk);text('M.2     NVMe',24,1662,480,silk);text('U1',20,828,580,silk);
 text('PL    /    SO-DIMM',22,232,1420,silk);text('I / O',22,1518,1496,silk);text('DC   IN',24,1788,1390,silk);
 text('USB',21,548,167,silk);text('JTAG',21,1180,172,silk);text('ETH',21,1400,377,silk);
 text('FPGA   /   01',22,723,1330,silk);text('POWER',17,1634,1406,silk)
});
tex(1,640,640,'#bcc6ca',(w,h)=>{
 let g=c.createLinearGradient(0,630,630,0);g.addColorStop(0,'#9aa6ad');g.addColorStop(.54,'#e0e4e6');g.addColorStop(1,'#c9c9c6');c.fillStyle=g;c.fillRect(0,0,640,640)
 let ink='#394551';text('ZYNQ',110,51,160,ink,'Bold');text('UltraScale+',48,63,226,ink,'Regular');line(62,267,580,267,'#839096',3);text('XCZU3EG',58,58,344,ink,'Mono');text('MPSoC',35,60,404,ink);text('CPU + FPGA',37,61,557,ink,'Bold');qr(455,446,20,6,'#4b535d')
});
for(let j of [0,1])tex(2+j,1024,256,j?'#96f4de':'#e1e5df',()=>{
 let ink='#102126';text(j?'32 GiB':'16 GiB',111,30,130,ink,'Bold');text('DDR4',73,420,109,ink,'Bold');text('SO-DIMM',33,435,160,ink);qr(806,35,21,8,ink);barcode(36,187,684,43,ink)
});
tex(4,768,320,'#292c36',()=>{
 text('NVMe',102,42,126,'#ebeef3','Bold');text('SSD',110,39,245,'#ffc772','Bold');text('M.2',50,477,223,'#ebeef3');barcode(457,65,246,67,'#d6dfeb');line(0,303,768,303,'#f3b556',31)
});
tex(5,320,192,'#242935',()=>{
 text('DDR4',50,33,72,'#b2c2cb','Mono');text('SDRAM   2G',26,34,116,'#82959f');line(38,145,258,145,'#799097',2);c.fillStyle='#a3aaa9';c.fillRect(14,148,13,13)
});
tex(6,640,140,'#092723',()=>{text('8 GiB',96,10,109,'#f3fffd','Bold');text('ONBOARD',44,320,97,'#8aebb9','Mono')});
