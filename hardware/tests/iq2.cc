#include "Viq2_dot256.h"
#include "verilated.h"
#include "../../vendor/decoder_reference.cc"
#include <random>
#include <iostream>
#include <deque>
#include <stdexcept>
struct Expected { bool valid; bool bad; double value; };
int main(int argc,char**argv){
    Verilated::commandArgs(argc,argv);
    Viq2_dot256 dut;
    std::mt19937 rng(91327);
    std::deque<Expected> queue(11,Expected{false,false,0});
    static_assert(sizeof(block_iq2_xxs)==66);
    static_assert(sizeof(_Float16)==2);
    unsigned passed=0, bad=0, dropped=0, bubbles=0;
    auto tick=[&](bool reset,bool valid,int which){
        block_iq2_xxs blk{};
        uint16_t raw=uint16_t(rng());
        if((raw & 0x7c00)==0x7c00)raw^=0x400;
        // Explicit zero, subnormal, signed, maximum-finite, invalid scales.
        const uint16_t scales[]={0,0x8000,1,0x83ff,0x0400,0x3c00,0xbc00,0x7bff,0xfbff,0x7c00,0xfe00};
        if(which>=0 && which<11) raw=scales[which];
        std::memcpy(&blk.d,&raw,2);
        for(auto &u:blk.qs) u=uint16_t(rng());
        if(which==7||which==8){
            for(int i=0;i<8;i++){
                blk.qs[4*i]=0xffff;blk.qs[4*i+1]=0xffff;
                blk.qs[4*i+2]=0;blk.qs[4*i+3]=0xf000;
            }
        }
        if(which>=11 && which<1035){
            for(int i=0;i<8;i++){
                uint32_t info=(uint32_t(which&15)<<28);
                uint32_t indices=0;
                for(int j=0;j<4;j++){
                    int code=(which-11)*32+i*4+j;
                    info|=uint32_t(code>>8)<<(7*j);
                    indices|=uint32_t(code&255)<<(8*j);
                }
                std::memcpy(blk.qs+4*i,&indices,4);
                std::memcpy(blk.qs+4*i+2,&info,4);
            }
        }
        dut.block_i[16]=0;std::memcpy(&dut.block_i[0],&blk,66);
        bool invalid=(raw&0x7c00)==0x7c00;
        float weights[256]{};
        if(!invalid)dequantize_row_iq2_xxs(&blk,weights,256);
        double expected=0;
        for(int w=0;w<96;w++)dut.act_i[w]=0;
        for(int i=0;i<256;i++){
            int val=which==7?-2048:which==8?2047:int(rng()%4096)-2048;
            expected+=double(weights[i])*val;
            int bit=i*12, word=bit/32, shift=bit%32;
            auto u=unsigned(val)&4095;
            dut.act_i[word] |= u<<shift;
            if(shift>20)dut.act_i[word+1]|=u>>(32-shift);
        }
        dut.rst=reset;dut.in_valid=valid;
        dut.clk=0;dut.eval();dut.clk=1;dut.eval();
        if(reset)for(auto &p:queue){dropped+=p.valid;p.valid=false;}
        if(!valid&&!reset)bubbles++;
        queue.push_back({valid&&!reset,invalid,expected});
        auto ref=queue.front();queue.pop_front();
        if(dut.out_valid!=ref.valid)throw std::runtime_error("IQ2 pipeline valid mismatch");
        if(!ref.valid)return;
        if(dut.bad_scale!=ref.bad)throw std::runtime_error("IQ2 special scale mismatch");
        if(ref.bad){bad++;return;}
        int64_t sig=dut.significand;
        if(sig&(1LL<<44))sig-=(1LL<<45);
        int exp=dut.exponent;
        if(exp&64)exp-=128;
        const double got=std::ldexp(double(sig),exp);
        if(got!=ref.value){std::cerr<<"Expected "<<ref.value<<" got "<<got<<" cycle "<<which<<"\n";throw std::runtime_error("IQ2 exact value mismatch");}
        passed++;
    };
    tick(true,false,-1);
    for(int i=0;i<10;i++)tick(false,true,-1);
    tick(true,false,-1);
    for(int i=0;i<4098;i++){
        if(i>1100 && (rng()%5==0))tick(false,false,-1);
        tick(false,true,i);
    }
    for(int i=0;i<11;i++)tick(false,false,-1);
    if(passed!=4096 || bad!=2 || dropped!=10)throw std::runtime_error("IQ2 test coverage");
    std::cout<<"PASS IQ2_XXS: "<<passed<<" finite 256-term dots exactly match GGML scalar decode + FP64 dot.\n"
             <<"PASS all 32768 grid/sign index combinations exercised, "<<bad<<" non-finite scales flagged, "
             <<dropped<<" in-flight blocks flushed. "<<bubbles<<" idle inputs including drain.\n";
    dut.final();
}
