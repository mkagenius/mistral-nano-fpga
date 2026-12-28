// Recurrent core only. 16 columns of one head use 16 time-shared multipliers.
// All input operands and results are signed 16-bit integers scaled by 2^-12.
// One decay, three sequential delta updates, then q^T S before output scaling.
// Lanes are independent in this recurrence. Four tiles cover a 128 x 64 state.
module gdp_lane(input wire clk, input wire [2:0] op, input wire [6:0] row,
    input wire accept, input wire signed [15:0] prior_i, value_i, coeff_i,
    output wire signed [15:0] state_o, output wire signed [15:0] query_dot_o);
    localparam LOAD=3'd0, DOT=3'd1, RESIDUAL=3'd2, GAIN=3'd3,
               UPDATE=3'd4, QUERY=3'd5, DONE=3'd6;
    (* ram_style="distributed" *) reg signed [15:0] state_ram [0:127];
    reg signed [39:0] acc;
    reg signed [15:0] tmp;
    assign state_o = state_ram[row];
    wire signed [15:0] lhs = (op==LOAD) ? prior_i :
                             ((op==GAIN || op==UPDATE) ? tmp : state_o);
    wire signed [31:0] product = lhs * coeff_i;
    wire signed [39:0] wide = {{8{product[31]}},product};
    wire signed [39:0] shifted = {{12{state_o[15]}},state_o,12'b0};
    wire signed [39:0] inp = (op==RESIDUAL || op==DONE) ? acc :
                             (op==UPDATE ? shifted+wide : wide);
    // Nearest with ties toward positive infinity, then signed saturation.
    wire signed [39:0] rounded = (inp+40'sd2048) >>> 12;
    wire signed [39:0] val = {{24{value_i[15]}},value_i};
    wire signed [39:0] result = (op==RESIDUAL) ? val-rounded : rounded;
    wire signed [15:0] clipped = (result>40'sd32767) ? 16'sh7fff :
                                 (result< -40'sd32768 ? 16'sh8000 : result[15:0]);
    assign query_dot_o = clipped;
    always @(posedge clk) begin
        if (accept || op==UPDATE) state_ram[row] <= clipped;
        if (op==DOT || op==QUERY) acc <= (row==0) ? wide : acc+wide;
        if (op==RESIDUAL || op==GAIN) tmp <= clipped;
    end
endmodule

module gdp_tile(input wire clk, input wire rst,
    input wire in_valid, output wire in_ready,
    input wire [255:0] state_i, input wire [47:0] keys_i, input wire [15:0] query_i,
    input wire [15:0] decay_i, input wire [47:0] beta_i,
    input wire [767:0] values_i, output wire [6:0] row_o,
    output wire state_valid, output wire [255:0] state_o,
    output wire out_valid, output wire [255:0] query_dot_o);
    localparam LOAD=3'd0, DOT=3'd1, RESIDUAL=3'd2, GAIN=3'd3,
               UPDATE=3'd4, QUERY=3'd5, DONE=3'd6;
    reg [2:0] op;
    reg [1:0] step;
    reg [6:0] row;
    assign row_o = row;
    assign in_ready = !rst && op==LOAD;
    assign state_valid = !rst && op==QUERY;
    assign out_valid = !rst && op==DONE;
    wire accept = in_valid && in_ready;
    (* ram_style="distributed" *) reg [63:0] keys_q [0:127];
    always @(posedge clk) if (accept) keys_q[row] <= {query_i,keys_i};
    wire [63:0] kr = keys_q[row];
    wire [15:0] key = kr[16*step+:16];
    wire [15:0] beta = beta_i[16*step+:16];
    wire [15:0] coeff = (op==LOAD) ? decay_i : (op==GAIN) ? beta :
                         (op==QUERY) ? kr[63:48] : key;
    wire [255:0] v = values_i[256*step+:256];
    for(genvar j=0;j<16;j=j+1) begin : col
        gdp_lane lane(clk,op,row,accept,state_i[j*16+:16],v[j*16+:16],coeff,
                      state_o[j*16+:16],query_dot_o[j*16+:16]);
    end
    always @(posedge clk) begin
        if (rst) begin op<=LOAD; step<=0; row<=0; end
        else case(op)
            LOAD: if (accept) begin
                row <= row+1'b1;
                if (&row) begin op<=DOT; step<=0; end
            end
            DOT: begin row<=row+1'b1; if (&row) op<=RESIDUAL; end
            RESIDUAL: op<=GAIN;
            GAIN: op<=UPDATE;
            UPDATE: begin
                row <= row+1'b1;
                if (&row) begin
                    if(step==2) op<=QUERY;
                    else begin step<=step+1'b1; op<=DOT; end
                end
            end
            QUERY: begin row<=row+1'b1; if (&row) op<=DONE; end
            default: begin op<=LOAD; row<=0; step<=0; end
        endcase
    end
endmodule
