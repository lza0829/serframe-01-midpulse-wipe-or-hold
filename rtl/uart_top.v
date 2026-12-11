`include "uart_params.vh"
// 合装顶层：节拍 + 发送 + 接收 + 奇偶 + 断流 + 清线口径钩 + 邻线双线钩 + 合装钩
module uart_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tx_start,
    input  wire [7:0] tx_data,
    input  wire       use_parity,
    input  wire       odd_mode,
    input  wire       loopback,
    input  wire       ext_line_in,
    // 中途清线脉冲事件与口径选择：clear_policy=0 净空重开(mid_wipe)，=1 留位续采(mid_hold)
    input  wire       clear_pulse,
    input  wire       clear_policy,
    output wire       line_out,
    output wire       tx_busy,
    output wire       tx_done,
    output wire [7:0] rx_data,
    output wire       rx_busy,
    output wire       rx_done,
    output wire       frame_err,
    output wire       parity_err,
    output wire       break_seen,
    output wire       sticky,
    // 清线钩与邻线双线钩的对外观测口（供线册/巡检账目对拍）
    output wire       mid_clear_req,
    output wire       mid_pulse_seen,
    output wire [7:0] lane_a_byte,
    output wire [7:0] lane_b_byte,
    output wire       lane_a_lock,
    output wire       lane_b_lock
);
    wire tick;
    wire parity_bit;
    wire line_rx;
    wire mid_clear;
    wire mid_pulse_event;
    wire mid_seen;
    wire mid_hold_mark;
    wire [7:0] lane_a, lane_b;
    wire       lane_a_lk, lane_b_lk;

    baud_gen u_baud (
        .clk(clk), .rst_n(rst_n), .enable(1'b1), .tick(tick)
    );

    parity_unit u_par (
        .data(tx_data), .odd_mode(odd_mode), .parity_bit(parity_bit)
    );

    uart_tx u_tx (
        .clk(clk), .rst_n(rst_n), .tick(tick), .start(tx_start),
        .data(tx_data), .parity_bit(parity_bit), .use_parity(use_parity),
        .busy(tx_busy), .line_out(line_out), .done(tx_done)
    );

    assign line_rx = loopback ? line_out : ext_line_in;

    // 中途脉冲旁路钩：按口径把清线脉冲分叉为“清帧请求”或“续采标记”。
    mid_pulse u_mid (
        .clk(clk), .rst_n(rst_n),
        .pulse_in(clear_pulse), .policy_hold(clear_policy),
        .clear_req(mid_clear), .pulse_out(mid_pulse_event),
        .pulse_seen(mid_seen), .hold_marker(mid_hold_mark)
    );

    // 接收成帧：clr 仅在净空重开口径下有效，真正退回空闲并清空半帧。
    uart_rx u_rx (
        .clk(clk), .rst_n(rst_n), .tick(tick), .line_in(line_rx),
        .use_parity(use_parity), .expect_odd(odd_mode), .clr(mid_clear),
        .busy(rx_busy), .data(rx_data), .frame_err(frame_err),
        .parity_err(parity_err), .done(rx_done)
    );

    wire [7:0] hold_count;
    wire [3:0] accepted_id;
    wire       batch_reject;

    break_watch u_brk (
        .clk(clk), .rst_n(rst_n), .line_in(line_rx), .break_seen(break_seen),
        .hold_count(hold_count)
    );

    sticky_err u_sticky (
        .clk(clk), .rst_n(rst_n),
        .err_pulse(frame_err | parity_err), .clear(1'b0), .sticky(sticky)
    );

    // 邻线双线钩：甲槽挂本路发沿/收字，清线只接甲槽；乙槽私有，不受牵连。
    dual_lane u_dual (
        .clk(clk), .rst_n(rst_n),
        .clear_a(mid_clear), .clear_b(1'b0),
        .a_in(tx_data), .b_in(rx_data),
        .a_valid(tx_done), .b_valid(rx_done),
        .a_out(lane_a), .b_out(lane_b),
        .a_lock(lane_a_lk), .b_lock(lane_b_lk)
    );

    batch_lane u_batch (
        .clk(clk), .rst_n(rst_n), .pack_id(4'd1), .pack_bad(1'b0),
        .accepted_id(accepted_id), .reject(batch_reject)
    );

    assign mid_clear_req = mid_clear;
    assign mid_pulse_seen = mid_seen;
    assign lane_a_byte   = lane_a;
    assign lane_b_byte   = lane_b;
    assign lane_a_lock   = lane_a_lk;
    assign lane_b_lock   = lane_b_lk;
endmodule
