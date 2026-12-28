// Processor-facing option. A matrix coprocessor, using two 128-bit AXI
// streams (all byte lanes in use), plus the two existing AXI read clients.
// One valid command at a time from a trusted driver. External DMA excluded.
// Header bits 39:0 = address, 40 = PS, 42:41 = format, 51:43 = width/32,
// 62:52 = rows/4. All other bits zero. Then width*W bits of signed samples.
// Per 4 rows return 3 beats, packed low first. Bits 319:0 hold four sums,
// 323:320 are bad-scale flags, 324 is sticky bus error. TLAST ends a job.
// On any error reject the entire reply. A framing fault stops until reset.
module nano_link #(parameter W=12) (
    input wire clk,rst,
    input wire [127:0] s_tdata,input wire s_tvalid,s_tlast,output wire s_tready,
    output wire [127:0] m_tdata,output wire m_tvalid,m_tlast,input wire m_tready,
    output wire halted,
    output wire [39:0] pl_araddr,output wire [7:0] pl_arlen,
    output wire [2:0] pl_arsize,output wire [1:0] pl_arburst,
    output wire pl_arvalid,input wire pl_arready,input wire [511:0] pl_rdata,
    input wire [1:0] pl_rresp,input wire pl_rlast,pl_rvalid,output wire pl_rready,
    output wire [39:0] ps_araddr,output wire [7:0] ps_arlen,
    output wire [2:0] ps_arsize,output wire [1:0] ps_arburst,
    output wire ps_arvalid,input wire ps_arready,input wire [127:0] ps_rdata,
    input wire [1:0] ps_rresp,input wire ps_rlast,ps_rvalid,output wire ps_rready
);
    localparam HEADER=0,PRODUCT=1,VALIDATE=2,LOAD=3,START=4,RUN=5,STOP=6;
    reg [2:0] mode;
    reg [39:0] addr;
    reg ps;
    reg [1:0] fmt;
    reg [8:0] chunks,index;
    reg [10:0] groups;
    reg [19:0] work;
    reg [25:0] words;
    reg [1:0] piece;
    localparam [1:0] END_ACT=W==16 ? 3 : 2;
    reg [32*W-129:0] partial;
    wire [511:0] local_data={{(512-32*W){1'b0}},s_tdata,partial};
    reg [324:0] reply;
    reg pending,read_complete;
    wire [25:0] x={6'b0,work};
    wire [25:0] length=fmt==2 ? (x>>1)+(x>>6) :
                        fmt==1 ? (x<<1)+(x>>3) : x+(x>>3);
    wire [40:0] endpoint={1'b0,addr}+{9'b0,length,6'b0};
    wire fatal=(|addr[5:0]) || (endpoint[40] && |endpoint[39:0]) ||
          (fmt==2 ? (|chunks[2:0] || |work[5:0]) : |work[2:0]);
    wire busy,done,fault,out_valid;
    wire [319:0] result;
    wire [3:0] bad;
    wire take=mode==RUN && !pending && (groups!=1 || read_complete);
    assign halted=(mode==STOP);
    assign s_tready=!rst && (mode==HEADER || mode==LOAD);
    assign m_tvalid=!rst && pending;
    assign m_tdata=piece==0 ? reply[127:0] : piece==1 ? reply[255:128] :
                                     {59'b0,reply[324:256]};
    assign m_tlast=m_tvalid && groups==1 && piece==2;
    wire load=mode==LOAD && s_tvalid && s_tready && piece==END_ACT;
    wire local_ready,state_row,sel_done;
    nano_soc #(.ONLY_MATRIX(1),.W(W)) matrix_sys(clk,rst || mode==HEADER,{1'b0,fmt},chunks,index,
        load,1'b0,local_data,local_ready,
        ps,mode==START,addr,words,busy,done,fault,
        pl_araddr,pl_arlen,pl_arsize,pl_arburst,pl_arvalid,pl_arready,pl_rdata,
        pl_rresp,pl_rlast,pl_rvalid,pl_rready,
        ps_araddr,ps_arlen,ps_arsize,ps_arburst,ps_arvalid,ps_arready,ps_rdata,
        ps_rresp,ps_rlast,ps_rvalid,ps_rready,
        out_valid,take,result,bad,state_row,sel_done);
    always @(posedge clk) begin
        if(rst) begin mode<=HEADER;pending<=0;piece<=0;read_complete<=0; end
        else case(mode)
            HEADER: if(s_tvalid) begin
                addr<=s_tdata[39:0];ps<=s_tdata[40];fmt<=s_tdata[42:41];
                chunks<=s_tdata[51:43];groups<=s_tdata[62:52];
                piece<=0;index<=0;read_complete<=0;
                if(s_tlast || |s_tdata[127:63] || s_tdata[42:41]==3 ||
                      s_tdata[51:43]==0 || s_tdata[51:43]>384 ||
                      s_tdata[62:52]==0 || s_tdata[62:52]>1024) mode<=STOP;
                else mode<=PRODUCT;
            end
            PRODUCT: begin work<=chunks*groups;mode<=VALIDATE;end
            VALIDATE: begin words<=length;mode<=fatal ? STOP : LOAD;end
            LOAD: if(s_tvalid) begin
                if(s_tlast!=(piece==END_ACT && index+1'b1==chunks))mode<=STOP;
                else if(piece==END_ACT) begin
                    if(s_tlast)mode<=START;
                    index<=index+1'b1;piece<=0;
                end else begin
                    partial[128*piece+:128]<=s_tdata;
                    piece<=piece+1'b1;
                end
            end
            START: mode<=RUN;
            RUN: begin
                if(done)read_complete<=1;
                if(take && out_valid) begin
                    reply<={fault,bad,result};pending<=1;
                end else if(m_tvalid && m_tready) begin
                    if(piece==2)begin
                        pending<=0;piece<=0;groups<=groups-1'b1;
                        if(groups==1)mode<=HEADER;
                    end else piece<=piece+1'b1;
                end
            end
            default:mode<=STOP;
        endcase
    end
endmodule
