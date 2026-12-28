#include "Vsparse_topk.h"
#include "verilated.h"
#include <algorithm>
#include <numeric>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>
int main(int argc,char**argv){
    Verilated::commandArgs(argc,argv);
    Vsparse_topk d;
    auto tick=[&](){d.clk=1;d.eval();d.clk=0;d.eval();};
    std::mt19937 gen(4218);
    d.rst=1;d.in_valid=0;tick();d.rst=0;d.eval();
    int total=0;
    for(int test=0;test<128;test++){
        bool moe=test%2;
        int n=moe?512:4096,k=moe?10:2048;
        std::vector<int> values(n),gold(n),out;
        d.expert_i=moe;
        for(int i=0;i<n;i++){
            int s=int(gen()%65536)-32768;
            switch(test/2){
                case 0:s=0;break;
                case 1:s=32767;break;
                case 2:s=-32768;break;
                case 3:s=i-255;break;
                case 4:s=210-i;break;
                case 5:s=i%2?32767:-32768;break;
                default:if(test%4<2)s=s%5;
            }
            values[i]=s;
            if(gen()%31==0){d.in_valid=0;tick();}
            if(!d.in_ready||d.index_valid||d.done)throw std::runtime_error("score input protocol");
            d.score_i=uint16_t(s);d.in_valid=1;tick();
        }
        d.in_valid=0;
        std::iota(gold.begin(),gold.end(),0);
        std::stable_sort(gold.begin(),gold.end(),[&](int a,int b){return values[a]>values[b];});
        gold.resize(k);std::sort(gold.begin(),gold.end());
        for(int t=0;t<18*(n+1);t++){
            if(d.in_ready||d.done)throw std::runtime_error("score readout protocol");
            if(d.index_valid)out.push_back(d.index_o);
            tick();
        }
        if(!d.done||out!=gold)throw std::runtime_error("selected set mismatch");
        total+=int(out.size());tick();
    }
    std::cout<<"PASS selection: 64 x top 2048 of 4096, 64 x top 10 of 512. "
             <<total<<" indices match stable sort, including ties and int16 extremes.\n";
    d.final();
}
