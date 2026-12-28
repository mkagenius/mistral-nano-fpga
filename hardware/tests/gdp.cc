#include "Vgdp_tile.h"
#include "verilated.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>
using namespace std;
constexpr int N=128, D=64, LANES=16, F=4096;
using Mat=array<array<int,D>,N>;
using RealMat=array<array<double,D>,N>;
static mt19937 gen(6603);
static Vgdp_tile *dut;
static long state_checks=0, output_checks=0, stalls=0, saturation=0;
static double sq_error=0, sq_target=0;
static int clip(int64_t x){
    if(x>32767||x< -32768)saturation++;
    return int(clamp<int64_t>(x,-32768,32767));
}
static int rnd(int64_t x){return int(floor(double(x)/F+0.5));}
static int mul(int a,int b){return clip(rnd(int64_t(a)*b));}
static void require(bool b,const char *what){if(!b)throw runtime_error(what);}
static void tick(){dut->clk=1;dut->eval();dut->clk=0;dut->eval();}
static void put(auto &v,int j,int x){if(j%2==0)v[j/2]=uint16_t(x);else v[j/2]|=uint32_t(uint16_t(x))<<16;}
static int get(const auto &v,int j){return int16_t(v[j/2]>>(16*(j%2)));}
struct Stimulus {
    int k[3][N],q[N],v[3][D],beta[3],decay;
    void unit(int *x){
        double sum=0;
        for(int j=0;j<N;j++){x[j]=int(gen()%8193)-4096;sum+=double(x[j])*x[j];}
        for(int j=0;j<N;j++)x[j]=int(round(x[j]*F/sqrt(sum)));
    }
    explicit Stimulus(int test){
        decay=3300+gen()%797;
        unit(q);
        for(int t=0;t<3;t++){
            unit(k[t]); beta[t]=gen()%4097;
            for(int j=0;j<D;j++)v[t][j]=int(gen()%8193)-4096;
        }
        if(test<0){
            decay=test==-1?0:F;
            for(int t=0;t<3;t++){
                beta[t]=test==-2?0:F;
                for(int r=0;r<N;r++)k[t][r]=r==t?F:0;
                if(test==-3)for(int c=0;c<D;c++)v[t][c]=(c%2)?32767:-32768;
            }
            if(test==-3)for(int &x:q)x=F;
        }
    }
};
static void run(Mat& prior,RealMat& exact,const Stimulus& data,bool directed){
    Mat ref{};
    int y[D]; double target[D];
    // Independent scalar reference. The second path keeps all intermediate
    // arithmetic in FP64 and starts with the same quantized input stimuli.
    for(int col=0;col<D;col++){
        for(int r=0;r<N;r++){
            ref[r][col]=mul(prior[r][col],data.decay);
            exact[r][col]*=double(data.decay)/F;
        }
        for(int t=0;t<3;t++){
            int64_t p=0;double pt=0;
            for(int r=0;r<N;r++){
                p+=int64_t(data.k[t][r])*ref[r][col];
                pt+=double(data.k[t][r])/F*exact[r][col];
            }
            int delta=mul(clip(data.v[t][col]-rnd(p)),data.beta[t]);
            double diff=(double(data.v[t][col])/F-pt)*data.beta[t]/F;
            for(int r=0;r<N;r++){
                ref[r][col]=clip(ref[r][col]+rnd(int64_t(delta)*data.k[t][r]));
                exact[r][col]+=diff*data.k[t][r]/F;
            }
        }
        int64_t p=0;target[col]=0;
        for(int r=0;r<N;r++){
            p+=int64_t(data.q[r])*ref[r][col];
            target[col]+=double(data.q[r])/F*exact[r][col];
        }
        y[col]=clip(rnd(p));
    }
    auto &d=*dut;
    for(int base=0;base<D;base+=LANES){
        d.decay_i=data.decay;d.beta_i=0;
        for(int t=0;t<3;t++){
            d.beta_i|=uint64_t(uint16_t(data.beta[t]))<<(16*t);
            for(int i=0;i<LANES;i++)put(d.values_i,t*LANES+i,data.v[t][base+i]);
        }
        for(int r=0;r<N;r++){
            require(d.in_ready && d.row_o==r && !d.out_valid && !d.state_valid,"load protocol error");
            if(!directed && gen()%47==0){
                d.in_valid=0;d.keys_i=0;tick();stalls++;
                require(d.in_ready && d.row_o==r,"stall consumed a row");
            }
            d.in_valid=1;d.query_i=data.q[r];d.keys_i=0;
            for(int t=0;t<3;t++)d.keys_i|=uint64_t(uint16_t(data.k[t][r]))<<(16*t);
            for(int i=0;i<LANES;i++)put(d.state_i,i,prior[r][base+i]);
            tick();
        }
        d.in_valid=0;
        for(int n=0;n<774;n++){
            require(!d.in_ready && !d.state_valid && !d.out_valid,"update protocol error");tick();
        }
        for(int r=0;r<N;r++){
            require(!d.in_ready && d.state_valid && !d.out_valid && d.row_o==r,"state stream error");
            for(int i=0;i<LANES;i++){
                int got=get(d.state_o,i);
                require(got==ref[r][base+i],"recurrent state mismatch");
                prior[r][base+i]=got;state_checks++;
            }
            tick();
        }
        require(d.out_valid && !d.state_valid && !d.in_ready,"readout protocol error");
        for(int i=0;i<LANES;i++){
            int observed=get(d.query_dot_o,i);
            require(observed==y[base+i],"readout mismatch");
            output_checks++;
            if(!directed) {
                double truth=target[base+i],e=double(observed)/F-truth;
                sq_error+=e*e;sq_target+=truth*truth;
            }
        }
        tick();
    }
}
int main(int argc,char **argv){
    Verilated::commandArgs(argc,argv);Vgdp_tile d;dut=&d;d.clk=0;d.rst=1;tick();
    d.rst=0;d.in_valid=1;
    for(int i=0;i<200;i++)tick();
    d.rst=1;tick();d.rst=0;d.eval();
    for(int t=-3;t<0;t++){
        Mat init{};RealMat exact{};
        for(int r=0;r<N;r++)for(int i=0;i<D;i++)init[r][i]=i%2?-32768:32767;
        run(init,exact,Stimulus(t),true);
    }
    require(saturation>0,"failed to exercise clipping");
    long edge_sat=saturation;state_checks=output_checks=saturation=0;
    vector<Mat> state(24);vector<RealMat> fp(24);
    for(int token=0;token<16;token++)for(int h=0;h<24;h++)
        run(state[h],fp[h],Stimulus(0),false);
    require(sq_target>0 && state_checks==16*24*N*D && output_checks==16*24*D,"GDP coverage");
    cout<<"PASS GDP tile: 3 directed heads, "<<edge_sat<<" clipping events, reset during work.\n"
        <<"PASS 16 consecutive synthetic steps x 24 heads x 128 x 64, 3 ordered updates per step.\n"
        <<"PASS "<<state_checks<<" state and "<<output_checks<<" readout values exactly match fixed-point reference, "<<stalls<<" input stalls.\n"
        <<"Random test: "<<saturation<<" clips, relative L2 vs FP64 recurrence on same quantized inputs "<<sqrt(sq_error/sq_target)<<".\n"
        <<"1031 cycles/tile excluding stalls. Four tiles per head.\n";
    d.final();
}
