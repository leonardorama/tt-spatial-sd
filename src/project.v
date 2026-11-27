/*
 * Copyright (c) 2026 Leonardo Rama
 * SPDX-License-Identifier: Apache-2.0
 *
 * 6-element space-time sigma-delta modulator (1st order in time and in space).
 *
 *   ui_in[7:0]  : input sample x (0..255, offset binary; 128 = zero)
 *   uio_in[0]   : mode  0 = N independent temporal sigma-deltas (conventional)
 *                       1 = space-time sigma-delta (error also passed to the
 *                           next element -> noise is pushed away from broadside)
 *   uo_out[n]   : 1-bit output of element n
 *
 * Algorithm (u = x - 128, q = +-128, e = q - v):
 *   v_n = u - E_n + mode * (E_{n-1} - e_{n-1}),   y_n = (v_n >= 0)
 * Implemented in an equivalent, smaller form that gives exactly the same bits:
 *   each element stores its previous v (V_n) and previous bit (Y_n), and
 *   u - q = {y, x} (9-bit signed) needs no adder:
 *   s_0 = 0,  s_n = s_{n-1} + mode * {y_{n-1}, x}
 *   v_n = V_n + {Y_n, x} + s_n
 */

`default_nettype none

module tt_um_lrama_spatial_sd (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  localparam N = 6;
  localparam W = 13;    // width of internal signed numbers

  reg  [7:0]     x_reg;
  reg            mode_reg;
  reg  [W*N-1:0] V_all;    // previous v of each element: V_n = V_all[W*n +: W]
  reg  [N-1:0]   y_reg;    // previous bit of each element (also the outputs)

  wire [W*N-1:0] v_all;    // v of this cycle
  wire [W*(N+1)-1:0] s_all /* verilator split_var */;  // spatial sums s_0..s_N
  wire [N-1:0]   y;        // bits of this cycle

  assign s_all[W-1:0] = {W{1'b0}};

  genvar n;
  generate
    for (n = 0; n < N; n = n + 1) begin : elem
      wire signed [W-1:0] V_n  = V_all[W*n +: W];
      wire signed [W-1:0] s_n  = s_all[W*n +: W];
      wire signed [W-1:0] t_old = {{(W-9){y_reg[n]}}, y_reg[n], x_reg};  // u - q_n[k-1]
      wire signed [W-1:0] v    = V_n + t_old + s_n;
      wire yn = ~v[W-1];                                                  // v >= 0 -> 1
      assign y[n] = yn;
      assign v_all[W*n +: W] = v;
      wire signed [W-1:0] t_new = {{(W-9){yn}}, yn, x_reg};               // u - q_n[k]
      assign s_all[W*(n+1) +: W] = s_n + (mode_reg ? t_new : {W{1'b0}});
    end
  endgenerate

  always @(posedge clk) begin
    if (!rst_n) begin
      x_reg    <= 8'd128;
      mode_reg <= 1'b0;
      V_all    <= {N{{{(W-8){1'b1}}, 8'h80}}};   // V_n = -128, i.e. stored error E_n = 0
      y_reg    <= {N{1'b0}};
    end else begin
      x_reg    <= ui_in;
      mode_reg <= uio_in[0];
      V_all    <= v_all;
      y_reg    <= y;
    end
  end

  assign uo_out  = {2'b0, y_reg};
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;     // all uio pins are inputs

  wire _unused = &{ena, uio_in[7:1], s_all[W*(N+1)-1:W*N], 1'b0};

endmodule
