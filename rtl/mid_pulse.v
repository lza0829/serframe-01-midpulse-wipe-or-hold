// 中途脉冲旁路钩（已接入成帧数据路径）
//
// 清线脉冲进入本钩后，按当前清线口径分叉：
//   policy_hold = 0（mid_wipe 净空重开）：
//       clear_req 拉高一个时钟拍，通知 uart_rx 清空半帧移位/位序并退回 S_IDLE，
//       收字成列不得残留脉冲之前的字节；pulse_out 仍把旁路事件送观测账目。
//   policy_hold = 1（mid_hold 留位续采）：
//       不产生清线请求，clear_req 保持 0；位相位 bit_idx 与未完成帧进度原样续推，
//       pulse_out/hold_marker 只记录这一记脉冲落在哪个位窗，供三页对账。
//
// 口径在冷启动时由测试台/顶层经 policy_hold 给定，同一份批次内不得中途改换。
module mid_pulse (
    input  wire clk,
    input  wire rst_n,
    input  wire pulse_in,      // 线路上闯入的清线脉冲事件（单拍）
    input  wire policy_hold,   // 0=净空重开(mid_wipe) 1=留位续采(mid_hold)
    output wire clear_req,     // 给 uart_rx 的同步清线请求（仅净空口径有效）
    output wire pulse_out,     // 旁路事件输出（两口径都透传事件，不替代清帧）
    output reg  pulse_seen,    // 本次冷启动内是否已见过清线脉冲
    output reg  hold_marker    // 留位口径下脉冲当拍的续采标记
);
    reg clear_r;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            clear_r     <= 1'b0;
            pulse_seen  <= 1'b0;
            hold_marker <= 1'b0;
        end else begin
            // 清线请求是寄存一拍的单拍脉冲，与 uart_rx 的 posedge 采样对齐。
            clear_r     <= pulse_in && !policy_hold;
            hold_marker <= pulse_in && policy_hold;
            if (pulse_in) pulse_seen <= 1'b1;
        end
    end

    assign clear_req = clear_r;
    assign pulse_out = pulse_in;
endmodule
