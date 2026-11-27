/*
 * Copyright (c) 2026 Leonardo Rama
 * SPDX-License-Identifier: Apache-2.0
 *
 * 8-element space-time sigma-delta modulator (1st order in time and in space).
 *
 *   ui_in[7:0]  : input sample x (0..255, offset binary; 128 = zero)
 *   uio_in[0]   : mode  0 = 8 independent temporal sigma-deltas (conventional)
 *                       1 = space-time sigma-delta (error also passed to the
 *                           next element -> noise is pushed away from broadside)
 *   uo_out[n]   : 1-bit output of element n (n = 0..7)
 *
 * Element n, every clock cycle:
 *   v_n = u - E_n                      (temporal error feedback, own previous error)
 *       + mode * (E_{n-1} - e_{n-1})   (spatial error feedback, from neighbour n-1)
 *   y_n = (v_n >= 0)
 *   e_n = (y_n ? +128 : -128) - v_n    (new quantisation error, stored as E_n)
 * Noise transfer function: (1 - z^-1)(1 - w^-1), z = time, w = space.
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

  localparam N = 8;    // number of elements
  localparam W = 13;   // width of internal signed numbers

  // ---- input register: x (offset binary) -> u (signed, -128..127) ----
  reg  [7:0] x_reg;
  reg        mode_reg;
  wire signed [W-1:0] u = {{(W-7){~x_reg[7]}}, x_reg[6:0]};

  // ---- stored errors from the previous cycle, one per element ----
  reg  [W*N-1:0] E_all;    // E_n = E_all[W*n +: W]
  wire [W*N-1:0] e_all /* verilator split_var */;  // errors computed in this cycle
  wire [N-1:0]   y;        // 1-bit decisions in this cycle

  genvar n;
  generate
    for (n = 0; n < N; n = n + 1) begin : elem
      wire signed [W-1:0] E_own = E_all[W*n +: W];
      wire signed [W-1:0] spatial;
      if (n == 0) begin : edge0
        assign spatial = {W{1'b0}};                 // first element has no neighbour
      end else begin : inner
        wire signed [W-1:0] E_prev = E_all[W*(n-1) +: W];
        wire signed [W-1:0] e_prev = e_all[W*(n-1) +: W];
        assign spatial = mode_reg ? (E_prev - e_prev) : {W{1'b0}};
      end
      wire signed [W-1:0] v = u - E_own + spatial;
      wire yn = ~v[W-1];                             // v >= 0  -> 1
      assign y[n] = yn;
      wire signed [W-1:0] q = yn ? 13'sd128 : -13'sd128;
      assign e_all[W*n +: W] = q - v;
    end
  endgenerate

  // ---- registers: everything updates on the rising clock edge ----
  reg [N-1:0] y_reg;
  always @(posedge clk) begin
    if (!rst_n) begin
      x_reg    <= 8'd128;
      mode_reg <= 1'b0;
      E_all    <= {W*N{1'b0}};
      y_reg    <= {N{1'b0}};
    end else begin
      x_reg    <= ui_in;
      mode_reg <= uio_in[0];
      E_all    <= e_all;
      y_reg    <= y;
    end
  end

  assign uo_out  = y_reg;
  assign uio_out = 8'b0;
  assign uio_oe  = 8'b0;     // all uio pins are inputs

  wire _unused = &{ena, uio_in[7:1], 1'b0};

endmodule
