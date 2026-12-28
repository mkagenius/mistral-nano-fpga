// Experimental compute subsystem. No pin mapping, PHY, clock crossing or writes.
// Reset between operations with readers idle. Hold descriptors and op stable.
// CPU loads activations and drives GDP and selector streams directly. Matrix
// packets come from PL or PS, one bank per command. On fault discard the result.
// FIFO returns four sums per word. The pre-existing GDP and selector streams
// are direct and require the client to accept every output without stalling.
module nano_soc #(parameter ONLY_MATRIX=0,parameter W=12) (
    input wire clk,rst,
    input wire [2:0] op,
    input wire [8:0] chunks,load_index,
    input wire load_act,local_valid,
    input wire [511:0] local_data,
    output wire local_ready,
    input wire ps,go,
    input wire [39:0] base,
    input wire [25:0] words,
    output wire busy,read_done,fault,
    output wire [39:0] pl_araddr,output wire [7:0] pl_arlen,
    output wire [2:0] pl_arsize,output wire [1:0] pl_arburst,
    output wire pl_arvalid,input wire pl_arready,input wire [511:0] pl_rdata,
    input wire [1:0] pl_rresp,input wire pl_rlast,pl_rvalid,output wire pl_rready,
    output wire [39:0] ps_araddr,output wire [7:0] ps_arlen,
    output wire [2:0] ps_arsize,output wire [1:0] ps_arburst,
    output wire ps_arvalid,input wire ps_arready,input wire [127:0] ps_rdata,
    input wire [1:0] ps_rresp,input wire ps_rlast,ps_rvalid,output wire ps_rready,
    output wire out_valid,input wire out_ready,
    output wire [319:0] result,output wire [3:0] bad,output wire state_row,select_done
);
    wire mul=op<3;
    wire pb,pd,pf,pv,sb,sd,sf,sv;
    wire [511:0] pl_data,ps_data;
    wire core_ready,core_valid;
    wire [319:0] core_result;
    wire [3:0] core_bad;
    reg [6:0] count;
    reg [5:0] write_pointer,read_pointer;
    reg overflow;
    // Headroom covers the pipeline plus a pending IQ2 half-word.
    wire allow=count<48;
    wire consume=core_ready && allow && mul;
    burst_read #(.W(512)) pl(clk,rst,go && !ps && mul,base,words,pb,pd,pf,
        pl_araddr,pl_arlen,pl_arsize,pl_arburst,pl_arvalid,pl_arready,
        pl_rdata,pl_rresp,pl_rlast,pl_rvalid,pl_rready,pl_data,pv,consume && !ps);
    burst_read #(.W(128)) hp(clk,rst,go && ps && mul,base,words,sb,sd,sf,
        ps_araddr,ps_arlen,ps_arsize,ps_arburst,ps_arvalid,ps_arready,
        ps_rdata,ps_rresp,ps_rlast,ps_rvalid,ps_rready,ps_data,sv,consume && ps);
    assign busy=pb || sb;
    assign read_done=pd || sd;
    assign fault=pf || sf || overflow;
    assign local_ready=!mul && core_ready;
    if(ONLY_MATRIX!=0) begin : matrix_only
      assign state_row=0;
      assign select_done=0;
      matrix #(.R(4),.W(W)) engine(clk,rst,op[1:0],chunks,load_act,load_index,local_data[32*W-1:0],
          allow && (ps ? sv : pv),core_ready,ps ? ps_data : pl_data,
          core_valid,core_bad,core_result);
    end else begin : hybrid
    nano_core core(clk,rst,op,chunks,load_index,load_act,
        mul ? allow && (ps ? sv : pv) : local_valid,core_ready,
        (!mul || load_act) ? local_data : (ps ? ps_data : pl_data),
        core_valid,core_result,core_bad,state_row,select_done);
    end
    (* ram_style="distributed" *) reg [323:0] replies[0:63];
    wire push=mul && core_valid;
    wire pop=mul && out_ready && count!=0;
    always @(posedge clk) begin
        if(rst) begin count<=0;write_pointer<=0;read_pointer<=0;overflow<=0;end
        else begin
            if(push) begin
                replies[write_pointer]<={core_bad,core_result};
                write_pointer<=write_pointer+1'b1;
                if(count>=64) overflow<=1;
            end
            if(pop)read_pointer<=read_pointer+1'b1;
            case({push,pop})
                2'b10: count<=count+1'b1;
                2'b01: count<=count-1'b1;
                default: count<=count;
            endcase
        end
    end
    assign out_valid=!rst && (mul ? count!=0 : core_valid);
    assign {bad,result}=mul ? replies[read_pointer] : {core_bad,core_result};
endmodule
