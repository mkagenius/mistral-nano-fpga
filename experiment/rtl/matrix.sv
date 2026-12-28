// Interleave R rows of a matrix on an R*128 bit stream. Feed eight half scales
// per row in one header, followed by the codes of the eight blocks in order.
// Headers can span a boundary between row groups. They never span two matrices.
// Q4 has 1 beat per block, Q8 has 2. IQ2 has 4 beats spending 2 cycles per beat.
module matrix #(parameter R=4,parameter W=12)(
    input wire clk,rst,
    input wire [1:0] fmt,
    input wire [8:0] chunks, // 32-element chunks per row, 1..384
    input wire load_act,
    input wire [8:0] load_index,
    input wire [32*W-1:0] load_data,
    input wire in_valid,
    output wire in_ready,
    input wire [R*128-1:0] word_i,
    output wire out_valid, output wire [R-1:0] bad,
    output wire [R*80-1:0] result
);
    reg [R*128-1:0] scales, saved;
    reg [8:0] index;
    reg [2:0] block_in_header, sub;
    reg header, pending;
    wire iq=(fmt==2);
    wire q8=(fmt==1);
    assign in_ready= !rst && !load_act && !(iq && pending);
    wire accept=in_ready && in_valid;
    wire issue= !rst && !load_act && !header &&
        ((iq && pending) || (accept && (!q8 || pending)));
    wire last=index==chunks-1'b1;
    wire end_block=!iq || &sub;
    always @(posedge clk) begin
        if(rst) begin
            index<=0; block_in_header<=0; sub<=0; header<=1; pending<=0;
        end else begin
            if(accept && header) begin
                scales<=word_i;
                header<=0;
            end
            if(accept && !header && !pending && (iq || q8)) begin
                saved<=word_i;
                pending<=1;
            end
            if(issue) begin
                index<=last ? 0 : index+1'b1;
                if(pending) pending<=0;
                if(iq) sub<=sub+1'b1;
                if(end_block) begin
                    header<=&block_in_header;
                    block_in_header<=block_in_header+1'b1;
                end
            end
        end
    end
    // 512 x (32*W) bits shared by the row lanes. Maximum Nano input is 12,288 elements.
    (* ram_style="block" *) reg [32*W-1:0] act_ram[0:511];
    reg [32*W-1:0] act;
    always @(posedge clk) begin
        if(load_act) act_ram[load_index]<=load_data;
        act<=act_ram[index];
    end
    wire [R-1:0] done;
    for(genvar r=0;r<R;r=r+1) begin : rows
        wire [127:0] curr=word_i[128*r+:128];
        wire [127:0] held=saved[128*r+:128];
        wire [255:0] codes=iq ? {192'b0,pending ? held[127:64] : curr[63:0]} :
                           q8 ? {curr,held} : {128'b0,curr};
        wire [127:0] factors=scales[128*r+:128];
        group32 #(.W(W)) lane(clk,rst,issue,index==0,last,fmt,factors[16*block_in_header+:16],
                     codes,act,result[80*r+:80],done[r],bad[r]);
    end
    assign out_valid=&done;
endmodule
