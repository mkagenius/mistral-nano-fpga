// End-to-end framed matrix traffic. No direct access to preloaded activations,
// internal row sums, or control registers. All traffic crosses simulated ports.
#include "Vnano_link.h"
#include "verilated.h"
#include "../input/decoder_reference.cc"
#include <vector>
#include <deque>
#include <array>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <iostream>
using namespace std;
using big=__int128_t;
using ubig=__uint128_t;
#include "exact.hh"
static Vnano_link *top;
static uint64_t ticks=0,words=0,stats[12]{},base_addr=0,seed=3551237;
static bool ps=false;
static int profile=1,inject_error=0;
static void check(bool ok,const char *msg){if(!ok)throw runtime_error(msg);}
static unsigned rnd(){seed^=seed<<13;seed^=seed>>7;seed^=seed<<17;return unsigned(seed);}
static void rise(){top->clk=1;top->eval();ticks++;}
static void low(){top->clk=0;top->eval();}
static void reset(){
    auto &d=*top;
    d.rst=1;d.s_tvalid=0;d.s_tlast=0;d.m_tready=0;
    d.pl_arready=0;d.ps_arready=0;d.pl_rvalid=0;d.ps_rvalid=0;
    d.pl_rlast=0;d.ps_rlast=0;d.pl_rresp=0;d.ps_rresp=0;
    low();rise();d.rst=0;low();
}
extern "C" void init_model(){Verilated::threadContextp()->threads(1);top=new Vnano_link;reset();}
extern "C" void finish_model(){top->final();delete top;top=nullptr;}
extern "C" void configure(int is_ps,uint64_t base,int test){ps=is_ps;base_addr=base;profile=test;}
extern "C" void inject(int which){inject_error=which;}
extern "C" void statistics(uint64_t *d){memcpy(d,stats,sizeof(stats));}
extern "C" void counters(uint64_t *d){d[0]=ticks;d[1]=words;d[2]=d[3]=0;}
static void offer(const void *data,bool last){
    auto &d=*top;
    d.pl_rvalid=d.ps_rvalid=0;d.pl_arready=d.ps_arready=0;
    if(profile && rnd()%10<2){d.s_tvalid=0;low();rise();}
    d.s_tvalid=1;d.s_tlast=last;memcpy(&d.s_tdata[0],data,16);
    for(int i=0;i<10;i++){
        low();bool ok=d.s_tready;
        check(!d.halted && !d.m_tvalid && !d.pl_arvalid && !d.ps_arvalid,"bad state in request");
        rise();
        if(ok){d.s_tvalid=0;return;}
    }
    throw runtime_error("request blocked");
}
static void header(uint64_t cmd,bool tlast){
    uint64_t buf[2]={cmd,0};offer(buf,tlast);
}
extern "C" int malformed(uint64_t cmd,int test){
    try{
        reset();header(cmd,test==1);
        if(test==2)header(0,true);
        for(int i=0;i<4;i++){low();rise();}
        bool good=top->halted && !top->s_tready && !top->m_tvalid && !top->pl_arvalid && !top->ps_arvalid;
        reset();return good;
    }catch(...){return -1;}
}
struct Burst{unsigned len;uint64_t time;};
extern "C" int gemv(int fmt,int width,int rows,const uint8_t *w,const int16_t *a,double *output,int,int){
  try{
    int block=fmt==2?256:32,stride=fmt==2?66:fmt==1?34:18,B=width/block,span=B*stride;
    check(fmt>=0 && fmt<=2 && width>0 && width<=12288 && width%block==0 &&
        rows>0 && rows<=4096 && rows%4==0 && rows/4*B%8==0,"dimensions");
    const uint64_t size=uint64_t(span)*rows;
    vector<uint8_t> data;
    data.reserve(size);
    auto emit=[&](int id,int offset,int n){
        for(int r=0;r<4;r++){
            auto src=w+size_t(id/B*4+r)*span+(id%B)*stride+offset;
            data.insert(data.end(),src,src+n);
        }
    };
    // Only the testbench does this per call. A board needs prepacked images.
    for(int base=0;base<rows/4*B;base+=8){
        for(int r=0;r<4;r++)for(int k=0;k<8;k++){
            int id=base+k;
            auto src=w+size_t(id/B*4+r)*span+(id%B)*stride;
            data.push_back(src[0]);data.push_back(src[1]);
        }
        for(int k=0;k<8;k++)for(int o=2;o<stride;o+=16)emit(base+k,o,16);
    }
    check(size==data.size(),"packed size");
    auto &d=*top;
    uint64_t start=ticks;
    header(base_addr|(uint64_t(ps)<<40)|(uint64_t(fmt)<<41)|(uint64_t(width/32)<<43)|
           (uint64_t(rows/4)<<52),false);
    for(int i=0;i<width;i+=32){
#ifdef WIDE
        for(int p=0;p<4;p++)offer(a+i+8*p,i+32==width && p==3);
#else
        uint8_t v[48]{};
        for(int j=0;j<32;j+=2){
            int aa=unsigned(a[i+j])&4095,bb=unsigned(a[i+j+1])&4095;
            v[j*3/2]=aa;v[j*3/2+1]=(aa>>8)|(bb<<4);v[j*3/2+2]=bb>>4;
        }
        for(int p=0;p<3;p++)offer(v+p*16,i+32==width && p==2);
#endif
    }
#ifdef WIDE
    stats[10]+=16+width*2;
#else
    stats[10]+=16+width*3/2;
#endif
    words+=size/64;
    uint64_t issued=0,received=0;
    bool hold=false,wait_ar=false,wait_res=false,last_res=false,flagged=false;
    unsigned bw=ps?16:64;
    unsigned latency=profile==0?1:profile==1?32:64;
    unsigned success=profile==0?1000:profile==1?700:500;
    array<uint32_t,12> reply{},saved{};
    uint64_t old_addr=0;
    unsigned old_len=0;
    int count=0,piece=0,bad_count=0;
    auto &arready=ps?d.ps_arready:d.pl_arready;
    auto &rvalid=ps?d.ps_rvalid:d.pl_rvalid;
    auto &rlast=ps?d.ps_rlast:d.pl_rlast;
    auto &rresp=ps?d.ps_rresp:d.pl_rresp;
    auto *rdata=ps?&d.ps_rdata[0]:&d.pl_rdata[0];
    deque<Burst> q;
    for(uint64_t t=0;count<rows;t++){
        check(t<(size/bw)*80+150000,"packet timeout");
        arready=!profile || rnd()%5!=0;
        d.m_tready=!profile || (profile==1 ? rnd()%100>=5 : t%20000>=8200 && rnd()%4!=0);
        if(!hold){
            rvalid=!q.empty() && q.front().time<=t && (!profile || rnd()%1000<success);
            if(rvalid){
                check(received+bw<=size,"read outside descriptor");
                memcpy(rdata,data.data()+received,bw);
                rlast=q.front().len==1;
                if(inject_error==2 && received==0)rlast=!rlast;
                rresp=(inject_error==1 && received+bw==size)?2:0;
            }
        }
        low();
        check(!d.halted && !d.s_tready && !(ps?d.pl_arvalid:d.ps_arvalid),"issue state");
        bool av=ps?d.ps_arvalid:d.pl_arvalid;
        uint64_t addr=ps?d.ps_araddr:d.pl_araddr;
        unsigned n=(ps?d.ps_arlen:d.pl_arlen)+1;
        if(wait_ar)check(av && old_addr==addr && old_len==n,"stalled AR");
        old_addr=addr;old_len=n;wait_ar=av && !arready;
        if(av && arready){
            check((ps?d.ps_arburst:d.pl_arburst)==1 && (1u<<(ps?d.ps_arsize:d.pl_arsize))==bw,"burst mode");
            check(addr==base_addr+issued && (addr&63)==0 && n*bw==min(size-issued,uint64_t(4096-(addr&4095))) && n<=256,"address span");
            q.push_back({n,t+latency});issued+=n*bw;stats[ps?3:2]++;
            check(q.size()<=8,"outstanding");
            stats[4]=max(stats[4],uint64_t(q.size()));
        }
        bool ready=ps?d.ps_rready:d.pl_rready;
        if(rvalid && ready){
            check(!q.empty(),"response without address");
            received+=bw;
            if(--q.front().len==0)q.pop_front();
        }
        hold=rvalid && !ready;
        if(hold)stats[5]++;
        if(wait_res)check(d.m_tvalid && !memcmp(&d.m_tdata[0],saved.data(),16) && last_res==d.m_tlast,"reply changed while stalled");
        wait_res=d.m_tvalid && !d.m_tready;
        if(wait_res){stats[6]++;memcpy(saved.data(),&d.m_tdata[0],16);last_res=d.m_tlast;}
        if(d.m_tvalid && d.m_tready){
            check(bool(d.m_tlast)==(piece==2 && count+4==rows),"reply boundary");
            memcpy(reply.data()+piece*4,&d.m_tdata[0],16);stats[11]+=16;
            if(++piece==3){
                piece=0;
                check(reply[11]==0 && (reply[10]>>5)==0,"padding");
                flagged|=(reply[10]&16)!=0;
                for(int r=0;r<4;r++){
                    bool bad=false;
                    auto truth=reference(fmt,w+size_t(count)*span,a,width,bad);
                    auto actual=get80(reply,r);
                    check(((reply[10]>>r)&1)==unsigned(bad),"invalid-scale flags");
                    check(bad || truth==actual,"wrong exact sum");
                    output[count++]=bad?NAN:ldexp(double(actual),-27);
                    bad_count+=bad;
                }
            }
        }
        rise();
    }
    check(issued==size && received==size && q.empty() && d.s_tready,"command completion");
    check(flagged==bool(inject_error),"response status");
    inject_error=0;
    stats[ps?1:0]+=size;stats[ps?8:7]+=ticks-start;stats[9]++;
    return bad_count;
  }catch(const exception &e){cerr<<"FAIL "<<e.what()<<endl;return -1;}
}
