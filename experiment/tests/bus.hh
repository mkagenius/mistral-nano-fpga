// Included only in the nano_soc build. This is an in-order, single-ID AXI
// slave model. It does not simulate physical DRAM or controller training.
#include <deque>
#include <array>
static uint64_t base_addr=0;
static bool use_ps=false;
static int profile=1;
static int error_test=0;
static uint64_t rngstate=519882;
static uint64_t random_u32(){
    rngstate^=rngstate<<13;
    rngstate^=rngstate>>7;
    rngstate^=rngstate<<17;
    return uint32_t(rngstate);
}
using Packet=array<uint32_t,16>;
static uint64_t totals[10]{};
struct Burst {int count;uint64_t at;};
extern "C" void configure(int which,uint64_t base,int experiment){
    use_ps=which;base_addr=base;profile=experiment;
}
extern "C" void statistics(uint64_t *dest){
    memcpy(dest,totals,sizeof(totals));
}
extern "C" int invalid_descriptor(uint64_t base,int words){
    auto &d=*top;
    setup(0);
    d.base=base;d.words=words;d.go=1;edge();
    d.go=0;
    return d.fault && d.read_done && !d.busy && !d.pl_arvalid && !d.ps_arvalid;
}
extern "C" void inject(int e){error_test=e;}
static void local_reset(){
    auto &d=*top; d.go=0; d.out_ready=1;
    d.pl_arready=0;d.ps_arready=0;d.pl_rvalid=0;d.ps_rvalid=0;
    d.pl_rlast=0;d.ps_rlast=0;d.pl_rresp=0;d.ps_rresp=0;
}
template<typename Receive>
static void bus_transfer(const vector<Packet>& packets, int rows,int &emitted,Receive take){
    auto &d=*top;
    uint64_t t=0,issued=0,replied=0;
    const uint64_t size=packets.size()*64;
    const unsigned bw=use_ps?16:64;
    d.ps=use_ps;d.words=packets.size();d.base=base_addr;
    d.go=1;edge();d.go=0;
    require(d.busy && !d.fault,"descriptor rejected");
    deque<Burst> q;
    bool held=false,waiting=false,read_done=false,reply_stall=false;
    uint64_t held_address=0;
    unsigned held_length=0;
    array<uint32_t,10> saved{};
    unsigned bad_saved=0;
    const unsigned latency=profile==0 ? 1 : profile==1 ? 32 : 64;
    const unsigned threshold=profile==0 ? 1000 : profile==1 ? 700 : 500;
    auto &arready=use_ps?d.ps_arready:d.pl_arready;
    auto &rvalid=use_ps?d.ps_rvalid:d.pl_rvalid;
    auto &rlast=use_ps?d.ps_rlast:d.pl_rlast;
    auto &rresp=use_ps?d.ps_rresp:d.pl_rresp;
    auto *data=use_ps?&d.ps_rdata[0]:&d.pl_rdata[0];
    while(!read_done || emitted<rows){
        require(t<(size/bw)*80+100000,"bus timeout");
        // Profile 2 stresses the output FIFO with a long stopped consumer.
        d.out_ready=profile==0 || (profile==1 ? (random_u32()%100>=5) :
              (t%20000>=8200 && random_u32()%4!=0));
        arready=profile==0 || random_u32()%5!=0;
        if(!held){
            rvalid=!q.empty() && q.front().at<=t && (profile==0 || random_u32()%1000<threshold);
            if(rvalid){
                require(replied+bw<=size,"excess read");
                memcpy(data,((const uint8_t *)packets.data())+replied,bw);
                rlast=q.front().count==1;
                rresp=(error_test==1 && replied==0)?2:0;
                if(error_test==2 && replied==0)rlast=!rlast;
            }
        }
        d.clk=0;d.eval();
        require(!(use_ps?d.pl_arvalid:d.ps_arvalid),"wrong bank");
        bool arvalid=use_ps?d.ps_arvalid:d.pl_arvalid;
        uint64_t a=use_ps?d.ps_araddr:d.pl_araddr;
        unsigned count=unsigned(use_ps?d.ps_arlen:d.pl_arlen)+1;
        if(waiting)require(arvalid && a==held_address && count==held_length,"AR changed during stall");
        waiting=arvalid && !arready; held_address=a; held_length=count;
        if(arvalid && arready){
            unsigned burst=use_ps?d.ps_arburst:d.pl_arburst;
            unsigned beat=use_ps?d.ps_arsize:d.pl_arsize;
            require(a==base_addr+issued && (a&63)==0,"address sequence");
            require(burst==1 && (1u<<beat)==bw,"AR size or burst");
            auto length=min(size-issued,uint64_t(4096-(a&4095)));
            require(count*bw==length && length>0 && count<=256,"4 KiB boundary");
            q.push_back({int(count),t+latency});
            issued+=length;
            totals[use_ps?3:2]++;
            totals[4]=max(totals[4],uint64_t(q.size()));
            require(q.size()<=8,"outstanding limit");
        }
        bool rready=use_ps?d.ps_rready:d.pl_rready;
        if(rvalid && rready){
            require(!q.empty(),"read without AR");
            if(--q.front().count==0)q.pop_front();
            replied+=bw;
        }
        held=rvalid && !rready;
        if(held)totals[5]++;
        if(reply_stall)require(d.out_valid && memcmp(saved.data(),&d.result[0],40)==0 && bad_saved==d.bad,"result changed under backpressure");
        reply_stall=d.out_valid && !d.out_ready;
        if(reply_stall){
            memcpy(saved.data(),&d.result[0],40);bad_saved=d.bad;totals[6]++;
        }
        if(d.out_valid && d.out_ready)take();
        d.clk=1;d.eval();clkcount++;t++;
        if(d.read_done)read_done=true;
        require(!d.fault || error_test,"unanticipated reader fault");
    }
    require(issued==size && replied==size && q.empty() && !d.busy,"incomplete read");
    require(bool(d.fault)==bool(error_test),"reader error flag");
    error_test=0;
    totals[use_ps?1:0]+=size;
    totals[use_ps?8:7]+=t;
    totals[9]++;
}
