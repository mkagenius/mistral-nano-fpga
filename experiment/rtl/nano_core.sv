// One clock, one time-shared internal bus. Set op and pulse rst before each
// operation. Keep op and chunks stable through the last result. No output stalls.
// 0=Q4 matrix, 1=Q8 matrix, 2=IQ2 matrix, 3=GDP tile, 4=expert, 5=sparse.
// Load activations before a matrix operation via load_act, with in_valid low.
module nano_core #(parameter R=4)(
    input wire clk,rst,
    input wire [2:0] op,
    input wire [8:0] chunks,load_index,
    input wire load_act,in_valid,
    output wire in_ready,
    input wire [511:0] data_i,
    output wire out_valid,
    output wire [319:0] data_o,
    output wire [3:0] bad_o,
    output wire state_row,
    output wire select_done
);
    wire mat_ready,mat_valid,gv,gr,gs,sr,sv,sd;
    wire [R*80-1:0] m;
    wire [R-1:0] errors;
    wire [255:0] state_value,readout;
    wire [11:0] idx;
    wire [6:0] row;
    wire mul=op<3;
    wire rec=op==3;
    wire sel=op==4 || op==5;
    matrix #(.R(R)) engine(clk,rst || !mul,op[1:0],chunks,load_act && !rst && mul,
        load_index,data_i[383:0],in_valid && mul,mat_ready,data_i[128*R-1:0],mat_valid,errors,m);
    // First two words hold decay, gains and three value vectors. Next 128
    // contain state rows, three keys and the query. Re-arm after one tile.
    reg [1:0] hdr;
    reg [15:0] decay;
    reg [47:0] beta;
    reg [767:0] values;
    wire primed=hdr==2;
    always @(posedge clk) begin
        if(rst || !rec || gv) hdr<=0;
        else if(in_valid && rec && !primed) begin
            hdr<=hdr+1'b1;
            if(hdr==0) begin
                decay<=data_i[15:0]; beta<=data_i[63:16]; values[255:0]<=data_i[319:64];
            end else values[767:256]<=data_i;
        end
    end
    gdp_tile tile(clk,rst || !rec,in_valid && rec && primed,gr,
        data_i[255:0],data_i[303:256],data_i[319:304],decay,beta,values,row,
        gs,state_value,gv,readout);
    sparse_topk selection(clk,rst || !sel,op==4,in_valid && sel,sr,
        data_i[15:0],sv,idx,sd);
    assign in_ready= !rst && (mul ? mat_ready : rec ? (!primed || gr) : (sel && sr));
    assign data_o=mul ? {{(320-R*80){1'b0}},m} :
                  rec ? {57'b0,row,gs ? state_value : readout} : {308'b0,idx};
    assign bad_o=mul ? {{(4-R){1'b0}},errors} : 4'b0;
    assign out_valid=!rst && (mul ? mat_valid : rec ? (gv || gs) : (sel && sv));
    assign state_row=rec && gs;
    assign select_done=sel && sd;
endmodule
