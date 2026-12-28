#include "model.cpp"
const int S=2,W=1080*S,H=1350*S;
constexpr float t0=2.5,t1=6.3,t2=8.2,t3=10.7,tt=13.5;
struct Texture{
 int w,h;vector<u8> a;
 void read(int id,int iw,int ih){w=iw;h=ih;a.resize(w*h*4);ifstream("tex"+to_string(id)+".rgba",ios::binary).read((char*)a.data(),a.size());}
 V tex(float u,float v)const{
  float x=sat(u)*(w-1.001f),y=sat(v)*(h-1.001f);
  int i=x,j=y,k=(w*j+i)*4;
  auto pixel=[&](int q)->V{return {(float)a[q],(float)a[q+1],(float)a[q+2]};};
  float f=x-i,g=y-j;
  return (pixel(k)*(1-f)+pixel(k+4)*f)*(1-g)+(pixel(k+w*4)*(1-f)+pixel(k+w*4+4)*f)*g;
 }
};
Texture tex[7];
struct Cam{
 float az,elev,px,py,mag,dist,lift,tilt,slide;
 int module;
 V origin,R,U,D;
 void setup(float t){
   float e=ease((t-5.68)/2.5);
   float a=0,b=0,x=0,y=0,z=.22f;
   px=540;py=681;
   if(t<t0){float f=t/t0,u=1-powf(1-f,2.55f);a=mix(-25,-9,u);b=mix(26,48,u)+2*f;mag=115-28*u-2*f;dist=21;}
   else if(t<t1){float f=(t-t0)/(t1-t0);a=mix(12,-3,f);b=55+7*f;mag=109-4*f;dist=21;x=1.24-0.11*f;y=-.155;py=676;}
   else if(t<t2){float f=(t-t1)/(t2-t1);a=mix(-14,5,ease(f));b=42+7*f;mag=117-10*ease(f);dist=22;x=-1.172f+.32*f;y=-.14;}
   else if(t<t3){float f=(t-t2)/(t3-t2);a=4+8*f;b=50+10*f;mag=94-10*f;dist=23;x=-.416f*(1-f);y=-.15*f;}
   else{float f=(t-t3)/(tt-t3);a=mix(12,22,f);b=60-21*f;mag=84-6*ease(f);x=0;y=-.15*(1-f);dist=23;py=668-18*ease(f);}
   if(t>=tt){float f=(t-tt)/3.f; a=mix(-11,8,ease(f));b=mix(51,69,ease(f));mag=276+18*ease(f);dist=16;x=-.15f;y=-.14f;z=.46f;py=661;}
   module=(t<7.22||t>=tt?1:2);
   float up=module==1?ease((t-6.365f)/.828f):ease((8.114f-t)/.866f);
   lift=up*3.9;slide=-ease((up-.21)/.79f)*5.f;tilt=up*.492;
   az=a*pi/180;elev=b*pi/180;origin={x,y,z};
   R={cosf(az),sinf(az),0};U={-sinf(az)*sinf(elev),cosf(az)*sinf(elev),cosf(elev)};D=R.cross(U);
 }
 V rotate(V p)const{return {p.x*cosf(tilt)+p.z*sinf(tilt),p.y,-p.x*sinf(tilt)+p.z*cosf(tilt)};}
 V move(V p)const{V center{-2.63,0,.31};return center+rotate(p-center)+V{slide,0,lift};}
 V project(V p)const{V a=p-origin;float depth=(dist-D.dot(a));float s=mag*dist/depth;return {(px+s*R.dot(a))*S,(py-s*U.dot(a))*S,depth};}
};
constexpr int N=860,L=N*2;
struct Buffer{
 vector<float> depth;vector<unsigned> ids;vector<V> img;
 vector<float> hill;
 Cam cam;
 Buffer():depth(W*H,1e4f),ids(W*H,0),img(1080*1350),hill(L*L,-1.f){}
 void heightMap(){
   for(const auto &t:tris){
     if(t.mobile&&t.mobile!=cam.module)continue;
     if(t.a.n.z<.98f) continue;
     auto get=[&](V p){if(t.mobile)p=cam.move(p);return V{(p.x+6)*(L/12.f),(p.y+6)*(L/12.f),p.z};};
     V a=get(t.a.p),b=get(t.b.p),c=get(t.c.p);
     float z=(a.z+b.z+c.z)/3;if(z<.004||z>1.7)continue;
     int x0=max(0,(int)min({a.x,b.x,c.x})),x1=min(L-1,(int)max({a.x,b.x,c.x}));
     int y0=max(0,(int)min({a.y,b.y,c.y})),y1=min(L-1,(int)max({a.y,b.y,c.y}));
     for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++)hill[y*L+x]=max(hill[y*L+x],z);
   }
 }
 float occlusion(V p)const{
   int x=(p.x+6)*(L/12.f),y=(p.y+6)*(L/12.f);if(x<80||x>=L-80||y<80||y>=L-80)return 0;
   const float* q=&hill[x+y*L];
   const int steps[]={1,-1,L,-L,L+1,L-1,-L+1,-L-1};float o=0;
   for(int d:steps){
     float h1=q[3*d]-p.z-.006f,h2=q[11*d]-p.z-.01f,h3=q[34*d]-p.z-.012f,h4=q[63*d]-p.z-.02f;
     o+=sat(max({h1*23.f,h2*6.f,h3*1.62f,h4*.65f}));
   }
   float shadow=0;
   for(int d:{L-1,2*L-1,L-2}){
     float h1=q[6*d]-p.z-.068f,h2=q[14*d]-p.z-.157f,h3=q[29*d]-p.z-.33f;
     shadow+=sat(max({h1*8,h2*4,h3*2}));
   }
   return min(.8f,o*.079f+shadow*.073f);
 }
 void raster(int k){
   const auto &t=tris[k];
   if(t.mobile&&t.mobile!=cam.module)return;
   auto project=[&](V p){return cam.project(t.mobile?cam.move(p):p);};
   V A=project(t.a.p),B=project(t.b.p),C=project(t.c.p),b=B-A,c=C-A;
   float area=b.x*c.y-b.y*c.x;
   if(fabsf(area)<.001f)return;
   int x0=max(0,(int)floorf(min({A.x,B.x,C.x}))),x1=min(W-1,(int)ceilf(max({A.x,B.x,C.x})));
   int y0=max(0,(int)floorf(min({A.y,B.y,C.y}))),y1=min(H-1,(int)ceilf(max({A.y,B.y,C.y})));
   float inv=1.f/area;float iz=1/A.z,ib=1/B.z-iz,ic=1/C.z-iz;
   float dx1=c.y*inv,dx2=-b.y*inv;
   for(int y=y0;y<=y1;y++){
     int o=y*W+x0;float yy=y+.5f-A.y;
     float v=(.5f+x0-A.x)*dx1-yy*c.x*inv,w=(.5f+x0-A.x)*dx2+yy*b.x*inv;
     for(int x=x0;x<=x1;x++,o++,v+=dx1,w+=dx2){
       if(v<-.00002f||w<-.00002f||v+w>1.00002f)continue;
       float z=1.f/(iz+ib*v+ic*w);
       if(z<depth[o]){depth[o]=z;ids[o]=k+1;}
     }
   }
 }
 V shade(int idx,int x,int y)const{
   auto &t=tris[ids[idx]-1];float z=depth[idx];
   V p=cam.origin+cam.D*(cam.dist-z)+(cam.R*((x+.5f)/S-cam.px)+cam.U*(cam.py-(y+.5f)/S))*(z/(cam.mag*cam.dist));
   V q=p;
   if(t.mobile){
    V center{-2.63,0,.31},v=p-center-V{cam.slide,0,cam.lift};q=center+V{v.x*cosf(cam.tilt)-v.z*sinf(cam.tilt),v.y,v.x*sinf(cam.tilt)+v.z*cosf(cam.tilt)};
   }
   V n=t.a.n;Mat m=t.m;V base=m.base;
   bool smooth=(t.b.n-t.a.n).dot(t.b.n-t.a.n)>1e-6 || (t.c.n-t.a.n).dot(t.c.n-t.a.n)>1e-6;
   if(smooth||m.tex>=0){
     V ab=t.b.p-t.a.p,ac=t.c.p-t.a.p,bq=q-t.a.p;
     float ab2=ab.dot(ab),ac2=ac.dot(ac),abc=ab.dot(ac),abq=ab.dot(bq),acq=ac.dot(bq),iv=1.f/(ab2*ac2-abc*abc+1e-18f);
     float v=(ac2*abq-abc*acq)*iv,w=(ab2*acq-abc*abq)*iv,u=1-v-w;
     if(smooth)n=(n*u+t.b.n*v+t.c.n*w).norm();
     if(m.tex>=0)base=tex[m.tex].tex(t.a.u*u+t.b.u*v+t.c.u*w,t.a.v*u+t.b.v*v+t.c.v*w);
   }
   if(t.mobile)n=cam.rotate(n);
   V view=(cam.origin+cam.D*cam.dist-p).norm();
   V key=(V{-5,1.5,8}-p).norm(),fill=(V{5,-3.5,4}-p).norm();
   float NdotV=sat(n.dot(view));V refl=n*(2*NdotV)-view;
   float rim=1-NdotV;rim=rim*rim*rim;
   float ao=occlusion(p);
   if(t.mobile)ao*=1.f-.67f*sat(cam.lift);
   float s=(.274f+.55f*sat(n.dot(key))+.305f*sat(n.dot(fill))+.135f*sat(n.dot(V{0,.84,.55})));
   V color=base*(s*(1.f-m.metal*.38f));
   float a0=sat(1.f-fabsf(refl.x+refl.z*.29f+.084f*p.x-.126f*p.y)/.63f);
   float band=.06f+.68f*a0*a0+.25f*sat(refl.z+.2f)-.26f*sat((refl.y-.55f)*3);
   float other=sat(1-fabsf(refl.y-.91f)*7);
   float warm=sat(1-fabsf(refl.x-.75f)*4)*sat(.45f-refl.z*.5f);
   V spec=V{189,220,249}*(max(0.f,band)*(.1f+m.metal*.9f))+V{195,231,255}*(other*.69f)+V{255,183,92}*(warm*.83f);
   color=color+(spec*(m.spec)+V{31,73,83}*(rim*(.25f+m.spec)));
   color=color*(1-ao*.88f)+base*m.glow;
   float lamp=sat(1-sq((p.x-3.18f)/.27f)-sq((p.y+3.04f)/.23f));
   color=color+V{30,135,92}*(lamp*lamp)+V{1,3,6};
   return color;
 }
 void frame(int f){
   cam.setup(f/30.f);heightMap();
   for(int i=0;i<(int)tris.size();i++)raster(i);
   vector<unsigned char> pixels(1080*1350*4);
   for(int y=0;y<1350;y++)for(int x=0;x<1080;x++){
     int o=4*(y*1080+x);
     float vx=(x-540)/540.f,vy=(y-652)/670.f;
     float edge=sat(1-sq(vx*.72f)-vy*vy),fog=sat(1-sq(vx+.39f)*.65f-sq(vy+.1f)*1.5f);
     V bg=V{8,13,20}+V{9,18,22}*(edge*edge)+V{6,18,17}*fog;
     float shadow=sat(1-sq(vx*.981f)-sq((vy-.31f)*2.97f));
     bg=bg*(1-.72f*shadow*shadow);
     V rgb{};
     for(int k=0;k<S;k++)for(int l=0;l<S;l++){
       int i=(y*S+k)*W+x*S+l;
       rgb=rgb+(ids[i]?shade(i,x*S+l,y*S+k):bg);
     }
     rgb=rgb*(1.f/(S*S));
     unsigned h=unsigned(y*128304923u+x*931872753u);h=(h^(h>>15))*0x85ebca6b;
     float grain=((h>>16)/65535.f-.5f)*2.58f;
     auto quant=[&](float v){return (u8)max(0.f,min(255.f,v+grain+.5f));};
     pixels[o]=quant(rgb.x);pixels[o+1]=quant(rgb.y);pixels[o+2]=quant(rgb.z);pixels[o+3]=255;
   }
   char name[180];sprintf(name,"frames/%04d.rgba",f);ofstream(name,ios::binary).write((char*)pixels.data(),pixels.size());
 }
};
int main(int argc,char**argv){
 tex[0].read(0,2048,1536);tex[1].read(1,640,640);tex[2].read(2,1024,256);tex[3].read(3,1024,256);tex[4].read(4,768,320);tex[5].read(5,320,192);tex[6].read(6,640,140);
 model();
 if(argc==1){cout.precision(9);for(int i=0;i<495;i++){Cam c;c.setup(i/30.f);for(float v:{c.az,c.elev,c.px,c.py,c.mag,c.dist,c.origin.x,c.origin.y,c.origin.z,c.lift,c.tilt,c.slide})cout<<v<<" ";cout<<"\n";}return 0;}
 int n=argc>3?stoi(argv[3]):1;
 #pragma omp parallel for schedule(dynamic,1) num_threads(n)
 for(int i=stoi(argv[1]);i<=stoi(argv[2]);i++){
  char name[160];sprintf(name,"frames/%04d.rgba",i);
  if(ifstream(name,ios::binary|ios::ate).tellg()==1080*1350*4)continue;
  Buffer b; b.frame(i);
  if(i%10==0)cerr<<i<<' '<<flush;
 }
}
