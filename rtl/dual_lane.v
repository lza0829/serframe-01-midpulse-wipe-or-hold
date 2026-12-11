// 邻线双线钩（已接入、非直通）：并排邻签槽位上的两路独立成帧。
//
// 甲槽(a)与乙槽(b)各有一套私有接收寄存器与锁定标志，时钟/复位虽共用，
// 但数据通路与清线通路完全分开：
//   - clear_a 只清甲槽，clear_b 只清乙槽；本路（甲）的中途清线脉冲
//     经 mid_pulse 接到 clear_a，绝不可能改写乙槽私有字节；
//   - a_valid/b_valid 分别在各自成帧完成拍锁存收字/发沿数据；
//   - 两槽字节不同即天然隔离，双线程私有读取拿到的是两份独立账目。
module dual_lane (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear_a,   // 甲槽清线（本路清线脉冲，仅影响甲）
    input  wire       clear_b,   // 乙槽清线（邻路自己的清线，测试中通常为 0）
    input  wire [7:0] a_in,      // 甲槽收字/发沿侧字节
    input  wire [7:0] b_in,      // 乙槽收字/发沿侧字节
    input  wire       a_valid,   // 甲槽字节有效拍（rx_done/tx_done）
    input  wire       b_valid,   // 乙槽字节有效拍
    output reg  [7:0] a_out,     // 甲槽私有读出字节
    output reg  [7:0] b_out,     // 乙槽私有读出字节
    output reg        a_lock,   // 甲槽已锁存
    output reg        b_lock    // 乙槽已锁存
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a_out  <= 8'h00;
            b_out  <= 8'h00;
            a_lock <= 1'b0;
            b_lock <= 1'b0;
        end else begin
            // 甲槽私有通路
            if (clear_a) begin
                a_out  <= 8'h00;
                a_lock <= 1'b0;
            end else if (a_valid) begin
                a_out  <= a_in;
                a_lock <= 1'b1;
            end
            // 乙槽私有通路：与甲槽无任何共享寄存器
            if (clear_b) begin
                b_out  <= 8'h00;
                b_lock <= 1'b0;
            end else if (b_valid) begin
                b_out  <= b_in;
                b_lock <= 1'b1;
            end
        end
    end
endmodule
