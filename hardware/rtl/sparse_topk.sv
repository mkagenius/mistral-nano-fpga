// Scan a single score vector. Sign-bit bias makes comparison unsigned.
// 16 decisions find the kth value, one pass counts strictly higher entries,
// and a final pass emits indices. Ties choose the lowest input indices.
// This block consumes externally computed scores and outputs a set in
// source order, not a sorted list. Output must be accepted without stalls.
module sparse_topk(input wire clk, input wire rst,
    input wire expert_i, input wire in_valid, output wire in_ready,
    input wire signed [15:0] score_i,
    output wire index_valid, output wire [11:0] index_o, output wire done);
    localparam LOAD=3'd0, PRIME=3'd1, SEARCH=3'd2, ABOVE=3'd3, EMIT=3'd4, FINISH=3'd5;
    reg [2:0] op, next_scan;
    reg [11:0] row;
    reg [12:0] count,ties;
    reg [15:0] threshold,mask;
    reg [15:0] scores [0:4095];
    reg [15:0] q;
    reg expert;
    assign in_ready=(!rst && op==LOAD);
    assign done=(!rst && op==FINISH);
    wire [11:0] last = expert ? 12'd511 : 12'd4095;
    wire [12:0] k = expert ? 13'd10 : 13'd2048;
    wire [11:0] read_addr = (op==PRIME) ? 12'b0 : row+1'b1;
    always @(posedge clk) begin
        if(in_valid && in_ready) scores[row] <= score_i ^ 16'h8000;
        q <= scores[read_addr];
    end
    wire [15:0] candidate = threshold | mask;
    wire hit = (op==SEARCH) ? q>=candidate : q>threshold;
    wire [12:0] total = count+{12'b0,hit};
    wire take_equal = q==threshold && ties!=0;
    assign index_valid = !rst && op==EMIT && (q>threshold || take_equal);
    assign index_o=row;
    always @(posedge clk) begin
        if(rst) begin op<=LOAD;row<=0;expert<=0;next_scan<=SEARCH; end
        else case(op)
            LOAD: if (in_valid) begin
                if(row==0) expert<=expert_i;
                if(row==last) begin
                    op<=PRIME;next_scan<=SEARCH;threshold<=0;mask<=16'h8000;
                end else row<=row+1'b1;
            end
            PRIME: begin row<=0;count<=0;op<=next_scan;end
            SEARCH,ABOVE: if(row==last) begin
                op<=PRIME;
                if(op==SEARCH) begin
                    if(total>=k) threshold<=candidate;
                    mask<=mask>>1;
                    if(mask==1) next_scan<=ABOVE;
                end else begin
                    ties<=k-total;
                    next_scan<=EMIT;
                end
            end else begin
                count<=total;row<=row+1'b1;
            end
            EMIT: begin
                if (take_equal) ties<=ties-1'b1;
                if(row==last)op<=FINISH;else row<=row+1'b1;
            end
            default: begin op<=LOAD;row<=0; end
        endcase
    end
endmodule
