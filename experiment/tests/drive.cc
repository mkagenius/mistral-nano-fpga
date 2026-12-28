// Synthetic-input driver for a single Verilated top. Compare *all* matrix
// outputs against exact accumulation of the independent GGML scalar decoders.
#ifdef BUS
#include "Vnano_soc.h"
using Vnano_core=Vnano_soc;
#define data_i local_data
#define in_valid local_valid
#define in_ready local_ready
#define data_o result
#define bad_o bad
#else
#include "Vnano_core.h"
#endif
#include "verilated.h"
#include "../input/decoder_reference.cc"
#include <vector>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <iostream>
#include <cstdio>
using namespace std;
using big = __int128_t;
using ubig = __uint128_t;
static_assert(sizeof(block_iq2_xxs)==66 && sizeof(block_q4_0)==18 && sizeof(block_q8_0)==34);
static const int R=NROWS;
static Vnano_core *top;
static uint64_t clkcount=0, nwords=0, stalls=0, gaps=0;
static unsigned seed=0;
static void require(bool p,const char *what){if(!p) throw runtime_error(what);}
static void edge(){
    auto &d=*top;
    d.clk=0;d.eval();d.clk=1;d.eval();clkcount++;
}
#ifdef BUS
static void local_reset();
#endif
static void setup(int op){
#ifdef BUS
    local_reset();
#endif
    auto &d=*top;d.op=op;d.rst=1;d.load_act=0;d.in_valid=0;
    d.load_index=0;d.chunks=0;
    memset(&d.data_i[0],0,64);
    edge(); d.rst=0;
    d.clk=0;d.eval();
}
#ifdef BUS
#include "bus.hh"
#endif
extern "C" void init_model(){
    if(!top) {
        Verilated::threadContextp()->threads(1);
        top=new Vnano_core;
    }
    setup(0);
}
extern "C" void finish_model(){top->final();delete top;top=nullptr;}
extern "C" void counters(uint64_t *stats) {
    stats[0]=clkcount;stats[1]=nwords;stats[2]=stalls;stats[3]=gaps;
}
#include "exact.hh"
static int get16(const auto &v,int k){
    return int16_t(v[k/2]>>(16*(k%2)));
}
static void put16(auto &v,int k,int x){
    uint32_t mask=65535u<<(16*(k%2));
    v[k/2]=(v[k/2]&~mask)|(uint32_t(uint16_t(x))<<(16*(k%2)));
}
static void load(const int16_t *a,int n){
    auto &d=*top;
    d.load_act=1;
    for(int j=0;j<n/32;j++){
        d.load_index=j;
        auto *p=&d.data_i[0];
        for(int i=0;i<12;i++)p[i]=0;
        for(int i=0;i<32;i++){
            int v=a[j*32+i];
            require(-2048<=v && v<=2047,"activation out of range");
            unsigned u=unsigned(v)&4095;
            int bit=i*12, shift=bit%32;
            p[bit/32]|=u<<shift;
            if(shift>20)p[bit/32+1]|=u>>(32-shift);
        }
        edge();
    }
    d.load_act=0;d.clk=0;d.eval();
}
extern "C" int gemv(int fmt,int width,int rows,const uint8_t *weights,const int16_t *a,
                    double *output,int jitter,int reset_check){
  try{
    require(fmt>=0 && fmt<=2 && width>0 && width<=12288 && width%32==0,"GEMV dimensions");
    int block=fmt==2?256:32,stride=fmt==2?66:fmt==1?34:18;
    const int B=width/block, packed=B*stride;
    require(width%block==0 && rows%R==0 && (rows/R*B)%8==0,"packet alignment");
    auto &d=*top;
    int emitted=0,bad_count=0;
    uint64_t began=clkcount,first_gap=gaps;
    setup(fmt);d.chunks=width/32;
    load(a,width);
    if(reset_check){
        for(int i=0;i<7;i++){d.in_valid=1;edge();}
        setup(fmt);d.chunks=width/32;
    }
    auto receive=[&](){
        require(emitted+R<=rows,"extra matrix result");
        for(int r=0;r<R;r++){
            bool bad=false;
            big actual=get80(d.data_o,r);
            big truth=reference(fmt,weights+size_t(packed)*emitted,a,width,bad);
            require(((d.bad_o>>r)&1)==unsigned(bad),"matrix NaN/Inf flag");
            if(!bad && truth!=actual){
                fprintf(stderr,"GEMV mismatch fmt=%d width=%d output=%d got=%.17g want=%.17g\n",
                    fmt,width,emitted,ldexp(double(actual),-27),ldexp(double(truth),-27));
                throw runtime_error("80-bit sum");
            }
            if(bad)bad_count++;
            output[emitted++]=bad?NAN:ldexp(double(actual),-27);
        }
    };
#ifdef BUS
    vector<Packet> stream;
    stream.reserve(size_t(rows)*packed/64);
    auto send=[&](){
        Packet word;
        memcpy(word.data(),&d.data_i[0],64);
        stream.push_back(word);nwords++;
    };
#else
    auto step=[&](){edge();if(d.out_valid)receive();};
    auto send=[&](){
        int timeout=0;
        while(!d.in_ready){
            require(++timeout<=2,"matrix stalled");
            d.in_valid=1;step();stalls++;
        }
        if(jitter && ((seed=1664525u*seed+1013904223u)%13==0)){
            d.in_valid=0;step();gaps++;
            require(d.in_ready,"bubble changed ready");
        }
        d.in_valid=1;
        step();nwords++;
    };
#endif
    auto block_ptr=[&](int id,int r){
        return weights+(size_t(id/B)*R+r)*packed+(id%B)*stride;
    };
    // Convert a contiguous row-major matrix to the wire order without
    // changing its size. The target would do this once at install time.
    uint8_t *w=(uint8_t*)&d.data_i[0];
    for(int base=0;base<rows/R*B;base+=8){
        for(int r=0;r<R;r++)for(int k=0;k<8;k++)
            memcpy(w+16*r+k*2,block_ptr(base+k,r),2);
        send();
        for(int k=0;k<8;k++)for(int u=0;u<stride-2;u+=16){
            for(int r=0;r<R;r++)memcpy(w+16*r,block_ptr(base+k,r)+2+u,16);
            send();
        }
    }
    d.in_valid=0;
#ifdef BUS
    bus_transfer(stream,rows,emitted,receive);
#else
    for(int i=0;i<(fmt==2?11:10);i++)step();
    require(emitted==rows,"missing matrix result");
    uint64_t expected=1+width/32+10+uint64_t(rows/R)*B/8*(fmt==2?65:fmt==1?17:9);
    require(clkcount-began==expected+(gaps-first_gap)+(reset_check?8:0),"matrix cycle accounting");
#endif
    require(emitted==rows,"output count");
    return bad_count;
  }catch(const exception &e){cerr<<"FAIL "<<e.what()<<endl;return -1;}
}
extern "C" int topk(int expert,const int16_t *scores,uint16_t *indices,int jitter){
  try{
    int n=expert?512:4096, k=expert?10:2048;
    auto &d=*top;
    setup(expert?4:5);
    int emitted=0,wait=0;
    uint64_t start=clkcount;
    for(int i=0;i<n;i++){
        require(d.in_ready,"score load not ready");
        if(jitter && i%113==0){d.in_valid=0;edge();wait++;}
        d.in_valid=1;d.data_i[0]=uint16_t(scores[i]);edge();
    }
    d.in_valid=0;
    while(!d.select_done){
        require(clkcount-start<20*n+wait+50u,"selector timeout");
        if(d.out_valid){
            require(emitted<k && d.data_o[0]<unsigned(n),"selector index out of range");
            indices[emitted++]=d.data_o[0];
        }
        edge();
    }
    edge();
    require(emitted==k,"wrong winner count");
    require(clkcount-start==uint64_t(19*n+19+wait),"selector cycle accounting");
    return emitted;
  }catch(const exception &e){cerr<<"FAIL "<<e.what()<<endl;return -1;}
}
// Inputs are row-major. keys [3,h,128], vals [3,h,64], state [h,128,64].
extern "C" int recurrent(int h,const int16_t *keys,const int16_t *query,const int16_t *vals,
   const int16_t *beta,const int16_t *decay,int16_t *state,int16_t *y,int jitter){
  try{
    auto &d=*top;setup(3);
    int tiles=0;
    for(int head=0;head<h;head++)for(int offset=0;offset<64;offset+=16){
        auto &word=d.data_i;
        uint64_t start=clkcount;
        int wait=0;
        require(d.in_ready,"GDP no header");
        d.in_valid=1;
        put16(word,0,decay[head]);
        for(int j=0;j<3;j++)put16(word,1+j,beta[j*h+head]);
        for(int i=0;i<16;i++)put16(word,4+i,vals[head*64+offset+i]);
        edge();
        for(int j=1;j<3;j++)for(int i=0;i<16;i++)
            put16(word,(j-1)*16+i,vals[(j*h+head)*64+offset+i]);
        edge();
        for(int row=0;row<128;row++){
            if(jitter && (row+head)%53==0){d.in_valid=0;edge();wait++;}
            require(d.in_ready && !d.out_valid,"GDP row protocol");
            d.in_valid=1;
            for(int i=0;i<16;i++)put16(word,i,state[(head*128+row)*64+offset+i]);
            for(int j=0;j<3;j++)put16(word,16+j,keys[(j*h+head)*128+row]);
            put16(word,19,query[head*128+row]);edge();
        }
        d.in_valid=0;
        for(int i=0;i<774;i++){require(!d.in_ready && !d.out_valid,"early GDP output");edge();}
        for(int row=0;row<128;row++){
            require(d.state_row && d.out_valid && int(d.data_o[8])==row,"GDP output row");
            for(int i=0;i<16;i++)state[(head*128+row)*64+offset+i]=get16(d.data_o,i);
            edge();
        }
        require(!d.state_row && d.out_valid,"missing GDP readout");
        for(int i=0;i<16;i++)y[head*64+offset+i]=get16(d.data_o,i);
        edge();tiles++;
        require(clkcount-start==uint64_t(1033+wait),"GDP cycle accounting");
    }
    return tiles;
  }catch(const exception &e){cerr<<"FAIL "<<e.what()<<endl;return -1;}
}
