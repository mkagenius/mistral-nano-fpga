// Read path for a single-ID, INCR-only AXI4 subset. Starts one 64-byte-aligned
// command, 1..2^26-1 words. Up to eight bursts in flight. Split at every
// 4 KiB boundary. Client must hold the selected source until done. No timeout.
// A malformed RLAST or non-OKAY marks the transfer invalid. Consume and
// discard all results on error. A hung or corrupt slave needs a system reset.
module burst_read #(parameter W=512) (
    input wire clk,rst,go,
    input wire [39:0] base,
    input wire [25:0] words,
    output reg busy,done,fault,
    output wire [39:0] araddr, output wire [7:0] arlen,
    output wire [2:0] arsize, output wire [1:0] arburst,
    output wire arvalid, input wire arready,
    input wire [W-1:0] rdata, input wire [1:0] rresp,
    input wire rlast, rvalid, output wire rready,
    output reg [511:0] data, output reg valid, input wire ready
);
    localparam K=$clog2(W/8);
    localparam M=512/W;
    reg [39:0] nextaddr;
    reg [25:0] unissued;
    reg [3:0] flying;
    reg [11:0] position;
    reg [1:0] piece;
    reg [27:0] remaining;
    reg last_word;
    wire [6:0] room=7'd64-{1'b0,nextaddr[11:6]};
    wire [6:0] count=(unissued<{19'b0,room}) ? unissued[6:0] : room;
    wire [8:0] nbeats={2'b0,count} << (6-K);
    assign araddr=nextaddr;
    assign arlen=nbeats[7:0]-1'b1;
    assign arsize=K[2:0];
    assign arburst=2'b01;
    assign arvalid=busy && !rst && unissued!=0 && flying<8;
    wire sent=arvalid && arready;
    // The output register ensures backpressure cannot lose a beat.
    assign rready=busy && !rst && flying!=0 && remaining!=0 && (!valid || ready);
    wire receive=rvalid && rready;
    wire boundary=(&position[11:K]) || remaining==1;
    wire finished_burst=receive && boundary;
    wire [40:0] limit={1'b0,base}+{9'b0,words,6'b0};
    always @(posedge clk) begin
        if(rst) begin
            busy<=0;done<=0;fault<=0;valid<=0;last_word<=0;
            unissued<=0;flying<=0;piece<=0;remaining<=0;nextaddr<=0;position<=0;
        end else if(!busy) begin
            done<=0;
            if(go) begin
                if(words==0 || |base[5:0] || (limit[40] && |limit[39:0])) begin
                    fault<=1;done<=1;
                end else begin
                    fault<=0;busy<=1;nextaddr<=base;unissued<=words;
                    position<=base[11:0];remaining<={2'b0,words} << (6-K);
                    flying<=0;last_word<=0;piece<=0;
                end
            end
        end else begin
            if(sent) begin
                unissued<=unissued-{19'b0,count};
                nextaddr<=nextaddr+{27'b0,count,6'b0};
            end
            case({sent,finished_burst})
                2'b10: flying<=flying+1'b1;
                2'b01: flying<=flying-1'b1;
                default: flying<=flying;
            endcase
            if(valid && ready) begin
                valid<=0;
                if(last_word) begin done<=1;busy<=0;end
            end
            if(receive) begin
                if(rresp!=0 || rlast!=boundary) fault<=1;
                position<=position+12'(W/8);
                remaining<=remaining-1'b1;
                if(W==512) data<=512'(rdata);
                else data[128*piece+:128]<=rdata[127:0];
                if(piece==2'(M-1)) begin
                    valid<=1;last_word<=remaining==1;piece<=0;
                end else piece<=piece+1'b1;
            end
        end
    end
endmodule
