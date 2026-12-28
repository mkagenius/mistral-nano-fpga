// A procedural, fully 3D model. Units in the scene are proportional to Figure 8.
#include <bits/stdc++.h>
using namespace std;
using u8=uint8_t;
constexpr float pi=3.14159265;
float sat(float x){return max(0.f,min(1.f,x));}
float ease(float x){x=sat(x);return x*x*(3-2*x);}
float mix(float a,float b,float t){return a+(b-a)*t;}
struct V{
 float x=0,y=0,z=0;
 V operator+(V a)const{return {x+a.x,y+a.y,z+a.z};}
 V operator-(V a)const{return {x-a.x,y-a.y,z-a.z};}
 V operator*(float t)const{return {x*t,y*t,z*t};}
 V operator*(V t)const{return {x*t.x,y*t.y,z*t.z};}
 float dot(V a)const{return x*a.x+y*a.y+z*a.z;}
 V cross(V a)const{return {y*a.z-z*a.y,z*a.x-x*a.z,x*a.y-y*a.x};}
 V norm()const{return *this*(1.f/sqrtf(1e-15f+dot(*this)));}
};
V col(unsigned n){return V{float(n>>16),float((n>>8)&255),float(n&255)};}
float sq(float x){return x*x;}
struct Mat{V base;float spec,metal,glow;int tex;
 Mat(unsigned c=0,float s=.1,float m=0,int t=-1,float g=0):base(col(c)),spec(s),metal(m),glow(g),tex(t){}
};
struct Corner{V p,n;float u=0,v=0;};
struct Tri{Corner a,b,c;Mat m;int mobile;};
vector<Tri> tris;
int mode=0;
const V I{1,0,0},J{0,1,0},K{0,0,1};
void tri(Corner a,Corner b,Corner c,Mat m){tris.push_back({a,b,c,m,mode});}
void quad(Corner a,Corner b,Corner c,Corner d,Mat m){tri(a,b,c,m);tri(a,c,d,m);}
void plaque(float x,float y,float z,float w,float h,int id,float s=0.1,float metal=0,bool rotated=false){
 V p{x,y,z},r=(rotated?J:I)*(w*.5),q=(rotated?I*-1:J)*(h*.5);
 quad({p-r+q,K,0,0},{p+r+q,K,1,0},{p+r-q,K,1,1},{p-r-q,K,0,1},Mat(0xffffff,s,metal,id));
}
void box(float x,float y,float z,float w,float h,float d,Mat m,float b=0){
 V center{x,y,z+d*.5f},half{w*.5f,h*.5f,d*.5f};
 b=min(b,.95f*min({half.x,half.y,half.z}));
 V ext=half-V{b,b,b};
 for(int k=0;k<3;k++){
  V a=k==0?I:k==1?J:K, r=k==0?J:k==1?K:I,t=k==0?K:k==1?I:J;
  for(float s:{1.f,-1.f}){
   V n=a*s,q=center+n*half;
   auto face=[&](float u,float v){return Corner{q+(r*u+t*v)*ext,n};};
   quad(face(-1,-1),face(1,-1),face(1,1),face(-1,1),m);
   if(!b)continue;
   for(float e:{1.f,-1.f}){
    V nr=r*e,axis=center+(n+nr)*ext;
    auto v=[&](float a,V norm){return Corner{axis+norm*b+(t*a)*ext,norm};};
    quad(v(-1,n),v(1,n),v(1,nr),v(-1,nr),m);
    if(k==2)for(float f:{-1.f,1.f}){
      V nt=t*f,p=center+(n+nr+nt)*ext;
      tri({p+n*b,n},{p+nr*b,nr},{p+nt*b,nt},m);
    }
   }
  }
 }
}
void cyl(float x,float y,float z,float r,float h,Mat m,int steps=20,float rin=0){
 V p{x,y,z},up=K*h;
 for(int i=0;i<steps;i++){
   float a=i*2*pi/steps,b=(i+1)*2*pi/steps;
   V n={cosf(a),sinf(a),0},q={cosf(b),sinf(b),0},l=p+n*r,k=p+q*r,li=p+n*rin,ki=p+q*rin;
   quad({l,n},{k,q},{k+up,q},{l+up,n},m);
   quad({li+up,K},{l+up,K},{k+up,K},{ki+up,K},m);
   if(rin)quad({li,n*-1},{ki,q*-1},{ki+up,q*-1},{li+up,n*-1},m);
 }
}
Mat pcb(0x114e43,.2),solder(0xb9c3c8,.75,.75),sil(0xd7dee2,.82,.63),iron(0x84919d,.6,.68),gold(0xe7ae52,.79,.6),plastic(0x242935,.13),chip(0x151b25,.17),pin(0xa7a6a2,.46,.42),ceramic(0x938470,.09),socket(0x070c17,.06),green(0x28ffba,.3,0,-1,.85),amber(0xffb141,.3,0,-1,.7);
void cap(float x,float y,float s=1,int side=0,float z=.006){
 float w=s*.079f,h=s*.158f;if(side)swap(w,h);
 box(x,y,z,w,h,.043*s,solder);
 box(x,y,z+.009,w*(side?.59:1.02),h*(side?1.02:.59),.047*s,ceramic);
}
void ic(float x,float y,float size,int pins=9){
 for(int i=0;i<pins;i++)for(float s:{-1.f,1.f}){
   float k=size*.87f*((i+.5f)/pins-.5f);
   box(x+k,y+size*.525*s,.02,size*.43/pins,.12,.058,pin);
   box(x+size*.525*s,y+k,.02,.12,size*.43/pins,.058,pin);
 }
 box(x,y,.053,size,size,.119,plastic,.021);
 cyl(x-size*.32,y-size*.32,.172,.029,.002,iron,10);
}
void usb(float x,float w,float h){
 box(x,3.47,.014,w,.74,h,iron,.055); box(x,3.49,h-.056,w+.016,.72,.098,sil,.032);
 for(int k:{-1,1})box(x+k*w*.24,3.51,h+.044,.073,.232,.008,plastic);
 for(int k=0;k<12;k++)box(x+(k-5.5)*w/13,3.078,.02,.026,.172,.053,pin);
}
void model(){
 box(0,0,-.191,10,7.40,.19,pcb,.065);
 plaque(0,0,0,9.905,7.31,0,.09);
 // Four plated mounting holes, gold header and bare passives
 for(float x:{-4.68f,4.68f})for(float y:{-3.39f,3.39f}){
   if(x>0&&y<0)x=3.31;
   cyl(x,y,.001,.199,.018,gold,36,.131);cyl(x,y,.002,.129,.004,socket,36);
   cyl(x,y,-.441,.157,.261,iron,6);cyl(x,y,-.47,.19,.04,socket,24);
 }
 for(int i=0;i<20;i++)for(int k=0;k<2;k++){
   float x=(i-9.5f)*.195f+.34f,y=-3.31f-.198f*k;
   cyl(x,y,.004,.07,.017,gold,12,.036);cyl(x,y,.01,.037,.004,socket,12);
 }
 // DDR connector with lever clamps, gold pads and fine contacts
 box(-2.456,0,.01,.55,5.83,.287,plastic,.04);
 box(-2.54,0,.276,.354,5.53,.125,iron,.028);
 box(-2.41,0,.37,.235,5.54,.086,plastic,.024);
 for(int i=0;i<132;i++){
   float y=(i-65.5)*.0415;
   if(i==69||i==70)continue;
   box(-2.15,y,.009,.231,.020,.044,pin);
   box(-2.32,y,.031,.051,.02,.253,pin);
   box(-2.737,y,.264,.155,.021,.027,gold);
 }
 for(float s:{-1.f,1.f}){
  box(-3.345,2.823*s,.036,1.9,.132,.236,plastic,.027);
  box(-4.17,2.803*s,.192,.288,.218,.19,iron,.032);
  box(-4.15,2.76*s,.291,.189,.21,.126,solder,.023);
 }
 // Processor package and die lid
 box(-.15,-.14,.032,2.07,2.07,.126,Mat(0x254c40,.19),.055);
 box(-.15,-.14,.165,1.99,1.99,.066,gold,.026);
 box(-.15,-.14,.209,1.96,1.96,.174,iron,.068);
 box(-.15,-.14,.323,1.805,1.805,.112,sil,.055);
 plaque(-.15,-.14,.437,1.698,1.698,1,.68,.5);
 cyl(-1.031,.74,.386,.028,.009,socket,16);
 // Four soldered memory ICs
 for(int j=0;j<4;j++){
  float y=1.02f-j*.806f;
  box(1.94,y,.018,1.105,.728,.043,iron,.013);
  box(1.94,y,.048,1.152,.756,.124,chip,.027);
  plaque(1.94,y,.174,1.092,.699,5,.09);
  for(int r=0;r<4;r++)cap(2.682,y+(r-1.5f)*.168f,.85,1);
 }
 plaque(1.955,-1.922,.005,1.23,.272,6,.08);
 // SSD, underlying M.2 connector and hold-down screw
 box(3.949,1.048,.015,1.776,.54,.306,plastic,.041);
 for(int r=0;r<63;r++)box(3.96+(r-31)*.026,1.368,.032,.012,.218,.056,pin);
 box(3.947,-.802,.225,1.721,3.387,.105,Mat(0x252330,.18),.042);
 for(int j=0;j<2;j++)box(3.945,-.409-j*1.19,.339,1.456,1.103,.13,plastic,.022);
 for(int j=0;j<11;j++)cap(4.61,.46-j*.234,.81,0,.333);
 box(3.902,-.79,.464,1.194,2.62,.027,Mat(0x30303a,.13),.01);
 plaque(3.902,-.79,.493,2.613,1.185,4,.12,.02,true);
 cyl(3.95,-2.514,.007,.19,.345,gold,28);
 cyl(3.95,-2.514,.352,.143,.069,iron,28);cyl(3.95,-2.514,.421,.106,.015,sil,28,.041);
 box(3.95,-2.514,.437,.153,.035,.008,plastic);
 box(3.95,-2.514,.437,.035,.153,.008,plastic);
 for(int k=0;k<7;k++)cyl(3.205,-2.3+.83*k/7,.331,.026,.004,gold,9,.015);
 // Connectors and switches
 usb(-2.028,.711,.38);usb(.973,.704,.375);usb(3.904,.796,.41);
 box(2.411,2.991,.009,1.436,1.774,1.136,iron,.072);
 box(2.411,3.011,1.075,1.477,1.741,.105,sil,.039);
 box(2.41,2.09,.1,1.148,.053,.707,plastic,.021);
 for(int i=0;i<8;i++)box(2.41+(i-3.5)*.115,2.059,.08,.045,.064,.368,gold);
 for(float x:{1.923f,2.912f})box(x,2.068,.88,.178,.058,.11,x>2.3?amber:green,.021);
 box(-1.109,3.275,.031,.929,.507,.256,chip,.033);
 for(int i=0;i<8;i++){float x=-1.109+(i-3.5)*.107;
  box(x,3.27,.291,.081,.287,.017,socket);
  box(x,3.24+(i%3==0?.115:-.048),.309,.058,.109,.069,sil);
  for(int s:{-1,1})box(x,3.27+.31*s,.01,.048,.169,.079,gold);
 }
 box(4.556,-3.386,.022,1.104,.511,.506,plastic,.058);
 box(4.96,-3.385,.019,.291,.569,.546,socket,.047);
 for(int i=0;i<4;i++)cyl(3.183+i*.149,-3.037,.04,.051,.074,i==0?green:i==1?amber:iron,12);
 // Discrete components
 ic(.016,2.458,.736,20);ic(1.116,2.43,.38,10);ic(-.905,2.059,.33,8);
 ic(-1.484,2.056,.293,7);ic(-2.881,3.395,.304,7);ic(3.574,2.39,.319,8);ic(4.081,2.39,.312,8);ic(3.631,1.795,.262,7);
 for(float x:{-.95f,.284f}){
  box(x,1.398,.033,.634,.631,.117,sil,.056);
  box(x,1.398,.128,.544,.571,.302,Mat(0x727171,.232),.06);
  box(x-.031,1.391,.429,.064,.267,.008,plastic);
 }
 for(int i=0;i<13;i++){
  cap(-1.957,-1.252+.156*i,.755,1);cap(2.9,-1.35+.185*i,.774,1);
  cap(.685+i*.151,-2.259,.91,1);
 }
 for(int j=0;j<2;j++) ic(-.591+j*.861,-1.689,.498,6);
 for(int j=0;j<5;j++){
  float x=-.965+j*.609;
  ic(x,-2.417,.239,5);cap(x-.235,-2.475,.96,0);cap(x+.237,-2.472,.83,0);cap(x,-2.826,1.443,1);
 }
 for(int j=0;j<2;j++)for(int i=0;i<5;i++){
  cap(-1.993+.179*i,2.767+j*.124,.8,1);cap(.816+.176*i,1.302+.141*j,.89,1);
  cap(3.301+.185*i,2.808+.131*j,.906,1);cap(4.486+.17*j,1.62+i*.237,.94,1);
  cap(-3.632+.144*j,3.077+i*.123,.826,1);
 }
 for(int i=0;i<3;i++)for(int j=0;j<4;j++)cap(-.49+i*.16,1.179+j*.132,.9,1);
 ic(2.421,-2.735,.284,7);box(1.962,-2.69,.018,.44,.432,.268,iron,.057);
 for(int i=0;i<6;i++)cap(2.823+(i%2)*.153,-2.798+(i/2)*.18,.94,1);
 // Two interchangeable SO-DIMMs
 for(mode=1;mode<=2;mode++){
   Mat ram=mode==1?Mat(0x217451,.21):Mat(0x13585a,.21);
   box(-3.876,0,.285,2.49,5.463,.106,ram,.032);
   for(int i=0;i<128;i++)if(i!=66&&i!=67) box(-2.821,(i-63.5)*.0415,.394,.277,.022,.012,gold);
   for(int s:{-1,1})cyl(-3.277,2.521*s,.394,.069,.011,socket,14);
   for(int i=0;i<4;i++){
     float y=(i-1.5)*1.204;
     for(int p=0;p<2;p++)box(-4.559+.989*p,y,.402,.896,1.067,.143,chip,.028);
     for(int p=0;p<6;p++)cap(-4.91+.39*p,y+.562,.512,1,.4);
   }
   box(-4.091,0,.548,1.197,4.307,.046,Mat(mode==1?0xcbd4d0:0x91e1d6,.082),.016);
   plaque(-4.091,0,.596,4.299,1.169,1+mode,.079,0,true);
 }
 mode=0;
}
