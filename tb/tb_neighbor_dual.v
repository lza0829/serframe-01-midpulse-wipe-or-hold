`timescale 1ns/1ps
// 邻线禁串 + 中途脉冲旁路钩 联测：
// 甲槽挂本路清线链（mid_pulse -> dual_lane.clear_a），乙槽为并排独立成帧槽。
// 验证：甲槽清线只清甲；乙槽私有字节全程不改写；留位口径下清线不拉清槽。
module tb_neighbor_dual;
    reg clk, rst_n;
    reg [7:0] a, b;
    reg a_valid, b_valid;
    reg pol_hold;
    reg mid_pulse;
    wire [7:0] ao, bo;
    wire a_lock, b_lock;
    wire clr_req, pulse_out, hook_seen, hold_mark;

    initial clk = 0;
    always #1 clk = ~clk;

    mid_pulse u_hook (
        .clk(clk), .rst_n(rst_n), .pulse_in(mid_pulse), .policy_hold(pol_hold),
        .clear_req(clr_req), .pulse_out(pulse_out),
        .pulse_seen(hook_seen), .hold_marker(hold_mark)
    );

    dual_lane dut (
        .clk(clk), .rst_n(rst_n),
        .clear_a(clr_req), .clear_b(1'b0),
        .a_in(a), .b_in(b), .a_valid(a_valid), .b_valid(b_valid),
        .a_out(ao), .b_out(bo), .a_lock(a_lock), .b_lock(b_lock)
    );

    task feed_a;
        input [7:0] v;
        begin
            @(negedge clk); a = v; a_valid = 1'b1;
            @(negedge clk); a_valid = 1'b0;
            @(negedge clk);
        end
    endtask

    task feed_b;
        input [7:0] v;
        begin
            @(negedge clk); b = v; b_valid = 1'b1;
            @(negedge clk); b_valid = 1'b0;
            @(negedge clk);
        end
    endtask

    task fire_clear;
        begin
            @(negedge clk); mid_pulse = 1'b1;
            @(negedge clk); mid_pulse = 1'b0;
            repeat (3) @(negedge clk);
        end
    endtask

    initial begin
        rst_n = 0; a = 8'h00; b = 8'h00;
        a_valid = 0; b_valid = 0; pol_hold = 0; mid_pulse = 0;
        repeat (3) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);

        // 两侧各自锁存一串私有字节（模拟双线程读到的收字/发沿账目）
        feed_a(8'h11);
        feed_b(8'hAA);
        feed_a(8'h22);
        feed_b(8'hBB);
        feed_a(8'h33);
        feed_b(8'hCC);

        $display("NEIGHBOR_SLOT_A bytes=11,22,33 latch=%0d out=%02h", a_lock, ao);
        $display("NEIGHBOR_SLOT_B bytes=AA,BB,CC latch=%0d out=%02h", b_lock, bo);
        if (ao !== 8'h33 || a_lock !== 1'b1) begin
            $display("DUAL_FAIL a_latch ao=%02h lock=%0d", ao, a_lock); $finish;
        end
        if (bo !== 8'hCC || b_lock !== 1'b1) begin
            $display("DUAL_FAIL b_latch bo=%02h lock=%0d", bo, b_lock); $finish;
        end
        $display("DUAL_ISOLATION_OK before_clear a=%02h b=%02h", ao, bo);

        // 本路（甲）一记净空口径清线脉冲：钩必须拉清线，且只清甲槽
        fire_clear();
        $display("NEIGHBOR_CLEAR wipe clr_req_seen hook_seen=%0d", hook_seen);
        if (ao !== 8'h00 || a_lock !== 1'b0) begin
            $display("DUAL_FAIL clear_a did not wipe slot A ao=%02h lock=%0d", ao, a_lock);
            $finish;
        end
        if (bo !== 8'hCC || b_lock !== 1'b1) begin
            $display("DUAL_FAIL slot B leaked by lane-A clear bo=%02h lock=%0d", bo, b_lock);
            $finish;
        end
        $display("DUAL_ISOLATION_OK lane_a_wiped lane_b_untouched b=%02h", bo);

        // 甲槽重新成帧锁存；乙槽依旧不受影响
        feed_a(8'h33);
        if (ao !== 8'h33 || bo !== 8'hCC) begin
            $display("DUAL_FAIL refeed a=%02h b=%02h", ao, bo); $finish;
        end

        // 切到留位续采口径：清线脉冲不得清槽，两侧字节保持
        pol_hold = 1'b1;
        fire_clear();
        if (ao !== 8'h33 || a_lock !== 1'b1 || bo !== 8'hCC || b_lock !== 1'b1) begin
            $display("DUAL_FAIL hold_policy cleared slots a=%02h/%0d b=%02h/%0d",
                     ao, a_lock, bo, b_lock); $finish;
        end
        $display("DUAL_ISOLATION_OK hold_policy_keeps_both a=%02h b=%02h hold_mark=%0d",
                 ao, bo, hold_mark);
        $display("HOOK_CHAIN_OK mid_pulse->dual_lane connected");
        $display("TB_PASS neighbor");
        $finish;
    end

    initial begin
        #20000; $display("DUAL_FAIL timeout"); $finish;
    end
endmodule
