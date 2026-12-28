// One physical 32-multiplier row lane. A shared pipeline supports IQ2_XXS,
// Q4_0 and Q8_0. Acts are signed 12- or 16-bit integers. Finite scales are IEEE half.
// An 80-bit superaccumulator has 27 fractional bits. No inter-block rounding.
module group32 #(parameter W=12) (
    input wire clk, rst, valid, first, last,
    input wire [1:0] fmt,   // 0 Q4_0, 1 Q8_0, 2 IQ2_XXS
    input wire [15:0] half_scale,
    input wire [255:0] codes,
    input wire [32*W-1:0] act,
    output reg signed [79:0] sum_o,
    output reg valid_o, bad_o
);
    // 256 entries of eight unsigned GGML magnitudes. Each octet has its own read port.
    wire [255:0] iq;
    for(genvar g=0;g<4;g=g+1) begin : grids
        reg [63:0] rom[0:255];
        initial $readmemh("rtl/grid.mem",rom);
        wire [63:0] group = rom[codes[8*g+:8]];
        wire [6:0] sign7=codes[32+7*g+:7];
        wire [7:0] signs={^sign7,sign7};
        for(genvar k=0;k<8;k=k+1) begin : element
            wire [7:0] mag=group[8*k+:8];
            assign iq[64*g+8*k+:8] = signs[k] ? -mag : mag;
        end
    end
    reg signed [7:0] wt[0:31];
    for(genvar j=0;j<32;j=j+1) begin : decode
        wire [3:0] nib=codes[8*(j%16)+4*(j/16)+:4];
        wire [7:0] q4={{4{~nib[3]}},~nib[3],nib[2:0]};
        always @(posedge clk)
            wt[j] <= fmt==2 ? iq[8*j+:8] : fmt==1 ? codes[8*j+:8] : q4;
    end
    wire [4:0] e=half_scale[14:10];
    wire signed [11:0] mag={1'b0,|e,half_scale[9:0]};
    wire signed [11:0] signed_mag=half_scale[15] ? -mag : mag;
    // IQ2 dequantizes with (2*s + 1)/8. Q4 and Q8 share the same exponent convention.
    wire signed [5:0] unit_scale=fmt==2 ? $signed({1'b0,codes[63:60],1'b1}) : 6'sd8;
    reg signed [16:0] factor[0:6];
    reg [4:0] shift[0:7];
    reg [9:0] v, head, tail, bad;
    reg signed [W+7:0] p[0:31];
    reg signed [W+8:0] l2[0:15];
    reg signed [W+9:0] l4[0:7];
    reg signed [W+10:0] l8[0:3];
    reg signed [W+11:0] l16[0:1];
    reg signed [W+12:0] l32;
    reg signed [W+29:0] scaled;
    reg signed [W+44:0] lowshift;
    reg high;
    reg signed [79:0] contribution;
    integer i;
    always @(posedge clk) begin
        v<=rst ? 10'b0 : {v[8:0],valid};
        head<={head[8:0],first};
        tail<={tail[8:0],last};
        bad<={bad[8:0],&e};
        factor[0]<=signed_mag*unit_scale;
        for (i=1;i<7;i=i+1) factor[i]<=factor[i-1];
        shift[0]<=(e==0) ? 0 : e-1'b1;
        for (i=1;i<8;i=i+1) shift[i]<=shift[i-1];
        // Activation RAM is synchronous. Its read and wt[] arrive together.
        for(i=0;i<32;i=i+1) p[i]<=$signed(act[W*i+:W])*wt[i];
        for(i=0;i<16;i=i+1) l2[i]<=p[i*2]+p[i*2+1];
        for(i=0;i<8;i=i+1) l4[i]<=l2[i*2]+l2[i*2+1];
        for(i=0;i<4;i=i+1) l8[i]<=l4[i*2]+l4[i*2+1];
        for(i=0;i<2;i=i+1) l16[i]<=l8[i*2]+l8[i*2+1];
        l32<=l16[0]+l16[1];
        scaled<=l32*factor[6];
        lowshift<=$signed({{15{scaled[W+29]}},scaled}) <<< shift[7][3:0];
        high<=shift[7][4];
        contribution<=high ? $signed({{(19-W){lowshift[W+44]}},lowshift,16'b0}) :
                             $signed({{(35-W){lowshift[W+44]}},lowshift});
        valid_o<=!rst && v[9] && tail[9];
        if(rst) begin sum_o<=0;bad_o<=0;end
        else if(v[9]) begin
            sum_o<=head[9] ? contribution : sum_o+contribution;
            bad_o<=bad[9] || (!head[9] && bad_o);
        end
    end
endmodule
