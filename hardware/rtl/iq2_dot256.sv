// One little-endian, 66-byte GGML IQ2_XXS block times 256 signed 12-bit
// activations. A finite result is exactly significand * 2**exponent.
// No FP summation across blocks. Inputs are internal buses, not package pins.
module iq2_octet(input wire clk, input wire [7:0] idx,
                  input wire [6:0] code, output wire [55:0] weights);
    reg [63:0] grid [0:255];
    initial $readmemh("rtl/grid.mem", grid);
    wire [7:0] neg = {^code, code};
    wire [63:0] v = grid[idx];
    for (genvar j=0; j<8; j=j+1) begin : entry
        wire signed [6:0] mag = {1'b0, v[8*j+:6]};
        reg signed [6:0] q;
        always @(posedge clk) q <= neg[j] ? -mag : mag;
        assign weights[7*j+:7] = q;
    end
endmodule

module iq2_dot32(input wire clk, input wire [63:0] packed32,
                 input wire [383:0] act32, output reg signed [29:0] partial);
    wire [223:0] w;
    reg [383:0] x;
    reg [3:0] scale [0:6];
    reg signed [18:0] p [0:31];
    reg signed [19:0] s2 [0:15];
    reg signed [20:0] s4 [0:7];
    reg signed [21:0] s8 [0:3];
    reg signed [22:0] s16 [0:1];
    reg signed [23:0] s32;
    for (genvar j=0; j<4; j=j+1) begin : group
        iq2_octet u(clk, packed32[8*j+:8], packed32[32+7*j+:7], w[56*j+:56]);
    end
    integer i;
    always @(posedge clk) begin
        x <= act32;
        scale[0] <= packed32[63:60];
        for (i=1;i<7;i=i+1) scale[i] <= scale[i-1];
        for (i=0;i<32;i=i+1) p[i] <= $signed(x[12*i+:12]) * $signed(w[7*i+:7]);
        for (i=0;i<16;i=i+1) s2[i] <= p[2*i]+p[2*i+1];
        for (i=0;i<8;i=i+1) s4[i] <= s2[2*i]+s2[2*i+1];
        for (i=0;i<4;i=i+1) s8[i] <= s4[2*i]+s4[2*i+1];
        for (i=0;i<2;i=i+1) s16[i] <= s8[2*i]+s8[2*i+1];
        s32 <= s16[0]+s16[1];
        partial <= s32 * $signed({1'b0,scale[6],1'b1});
    end
endmodule

module iq2_dot256(input wire clk, input wire rst, input wire in_valid,
    input wire [527:0] block_i, input wire [3071:0] act_i,
    output wire out_valid, output reg bad_scale,
    output reg signed [44:0] significand, output reg signed [6:0] exponent);
    wire signed [29:0] grp [0:7];
    for (genvar j=0;j<8;j=j+1) begin : group
        iq2_dot32 u(clk,block_i[16+j*64+:64],act_i[j*384+:384],grp[j]);
    end
    reg signed [30:0] a [0:3];
    reg signed [31:0] b [0:1];
    reg signed [32:0] c;
    reg [15:0] d [0:10];
    reg [11:0] valid;
    wire [4:0] e = d[10][14:10];
    wire signed [11:0] mag = {1'b0,|e,d[10][9:0]};
    wire signed [11:0] factor = d[10][15] ? -mag : mag;
    assign out_valid = valid[11];
    integer i;
    always @(posedge clk) begin
        valid <= rst ? 12'b0 : {valid[10:0],in_valid};
        d[0] <= block_i[15:0];
        for (i=1;i<11;i=i+1) d[i] <= d[i-1];
        for (i=0;i<4;i=i+1) a[i] <= grp[2*i]+grp[2*i+1];
        b[0] <= a[0]+a[1]; b[1] <= a[2]+a[3]; c <= b[0]+b[1];
        significand <= c * factor;
        // FP16 uses bias 15 and ten mantissa bits. The group multiplier
        // (2*scale+1) is in eighths. Subnormals use an effective exponent of 1.
        exponent <= ((e==0) ? 7'sd1 : $signed({2'b0,e})) - 7'sd28;
        bad_scale <= &e;
    end
endmodule
