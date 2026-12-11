`timescale 1ns/1ps
`include "uart_params.vh"
// 中途清线口径批次台（四路现象样本 + 同帧中途判别样本）
//
// 一次仿真只跑一种口径，由 plusarg 选择：
//   +CLEAR_HOLD=0  -> mid_wipe 净空重开（默认）
//   +CLEAR_HOLD=1  -> mid_hold 留位续采
//
// 所有收字都来自真实 uart_rx 的 done/data；本台只负责按夹具节拍驱动线路、
// 经真实 mid_pulse 钩分发清线事件，并把三页账目打成 SFACCT 行：
//   SCEN    场景头（id / 落点 / 旧帧字节 / 重启帧字节）
//   BEAT    发沿线拍（逐格 beat/code/level/edge）
//   PULSE   清线脉冲落点与脉冲前真实 FSM 位相位（层次引用 u_rx.state/bit_idx）
//   STATE   脉冲过后 FSM 状态（净空->IDLE；留位->继续）
//   RX      收字成列（真实解码事件）
//   SCEN_DONE 单场景对账结果
module tb_mid_clear;
    reg clk = 0;
    always #1 clk = ~clk;

    reg rst_n;
    wire tick;
    baud_gen #(.DIV(4)) u_baud (
        .clk(clk), .rst_n(rst_n), .enable(1'b1), .tick(tick)
    );

    // 线路电平（节拍序列器驱动）与清线脉冲事件
    reg line_drv;
    reg clear_evt;
    reg pol_hold;
    wire clear_req;
    wire hook_out;
    wire hook_seen;
    wire hold_mark;

    mid_pulse u_hook (
        .clk(clk), .rst_n(rst_n), .pulse_in(clear_evt), .policy_hold(pol_hold),
        .clear_req(clear_req), .pulse_out(hook_out),
        .pulse_seen(hook_seen), .hold_marker(hold_mark)
    );

    wire rx_busy, rx_done, rx_ferr, rx_perr;
    wire [7:0] rx_data;
    uart_rx u_rx (
        .clk(clk), .rst_n(rst_n), .tick(tick), .line_in(line_to_rx),
        .use_parity(1'b1), .expect_odd(1'b0), .clr(clear_req),
        .busy(rx_busy), .data(rx_data), .frame_err(rx_ferr),
        .parity_err(rx_perr), .done(rx_done)
    );

    // 窄清线毛刺：只在窗口格开始后的两个 clk 内把线拉低，早于下一个采样拍，
    // 因此留位口径下不会污染任何被采样比特。
    reg [2:0] glitch_cnt;
    wire line_to_rx = (glitch_cnt != 3'd0) ? 1'b0 : line_drv;

    // ---------------- 节拍序列器（每 tick 推进一格，与 uart_rx 同拍对齐） ----------------
    integer step_code [0:95];
    integer step_lvl  [0:95];
    reg     step_pulse [0:95];
    integer step_len;
    integer sp;
    reg     seq_run;
    integer seq_idx;
    reg     pulse_trig;
    integer beat_no;
    reg [127:0] cur_id;
    integer pulse_beat_cur;
    integer fail_count;

    function [63:0] code_name;
        input integer code;
        begin
            case (code)
                0:  code_name = "start";
                10: code_name = "d0";
                11: code_name = "d1";
                12: code_name = "d2";
                13: code_name = "d3";
                14: code_name = "d4";
                15: code_name = "d5";
                16: code_name = "d6";
                17: code_name = "d7";
                20: code_name = "parity";
                30: code_name = "stop";
                40: code_name = "idle";
                50: code_name = "clearwin";
                default: code_name = "?";
            endcase
        end
    endfunction

    function [47:0] edge_name;
        input integer p;
        input integer c;
        begin
            if (c < p) edge_name = "fall";
            else if (c > p) edge_name = "rise";
            else edge_name = "none";
        end
    endfunction

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            seq_run    <= 1'b0;
            seq_idx    <= 0;
            beat_no    <= 0;
            pulse_trig <= 1'b0;
            line_drv   <= 1'b1;
            glitch_cnt <= 3'd0;
            clear_evt  <= 1'b0;
        end else begin
            pulse_trig <= 1'b0;
            clear_evt  <= pulse_trig;
            if (pulse_trig) glitch_cnt <= 3'd2;
            else if (glitch_cnt != 3'd0) glitch_cnt <= glitch_cnt - 1'b1;

            if (seq_run && tick) begin
                // 当前步电平正是 uart_rx 本拍采样到的电平（NBA 推进在采样之后）
                $display("SFACCT BEAT id=%0s beat=%0d code=%0d cell=%s level=%0d edge=%s",
                         cur_id, beat_no, step_code[seq_idx],
                         code_name(step_code[seq_idx]), step_lvl[seq_idx][0],
                         edge_name((seq_idx == 0) ? 1 : step_lvl[seq_idx-1],
                                   step_lvl[seq_idx]));
                beat_no <= beat_no + 1;

                if (seq_idx >= step_len - 1) begin
                    seq_run <= 1'b0;
                end else begin
                    // 进入下一窗格前发起清线脉冲：落在该比特/校验/止位窗口的格首
                    if (step_pulse[seq_idx + 1]) begin
                        pulse_trig <= 1'b1;
                        $display("SFACCT PULSE id=%0s beat=%0d window_code=%0d state_before=%0d bit_before=%0d policy_hold=%0d",
                                 cur_id, pulse_beat_cur, step_code[seq_idx+1],
                                 u_rx.state, u_rx.bit_idx, pol_hold);
                    end
                    seq_idx  <= seq_idx + 1;
                    line_drv <= step_lvl[seq_idx + 1][0];
                end
            end
        end
    end

    // 脉冲过后的真实 FSM 相位留痕
    integer state_log_cnt;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) state_log_cnt <= 0;
        else if (clear_evt) state_log_cnt <= 4;
        else if (state_log_cnt > 0) begin
            state_log_cnt <= state_log_cnt - 1;
            if (state_log_cnt == 1)
                $display("SFACCT STATE id=%0s when=after_pulse state=%0d bit_idx=%0d clear_req=%0d hold_marker=%0d",
                         cur_id, u_rx.state, u_rx.bit_idx, clear_req, hold_mark);
        end
    end

    // ---------------- 收字成列采集（只认真实 rx_done/data） ----------------
    integer rx_count;
    reg [7:0] rx_list [0:15];
    always @(posedge clk) begin
        if (!rst_n) rx_count <= 0;
        else if (rx_done) begin
            rx_list[rx_count] <= rx_data;
            $display("SFACCT RX id=%0s seq=%0d byte=%02h fe=%0d pe=%0d",
                     cur_id, rx_count, rx_data, rx_ferr, rx_perr);
            rx_count <= rx_count + 1;
        end
    end

    // ---------------- 步骤表构造任务 ----------------
    task add_step;
        input integer code;
        input integer lvl;
        begin
            step_code[sp]  = code;
            step_lvl[sp]   = lvl;
            step_pulse[sp] = 1'b0;
            sp = sp + 1;
        end
    endtask

    task add_pulse_step;
        input integer code;
        input integer lvl;
        begin
            step_code[sp]  = code;
            step_lvl[sp]   = lvl;
            step_pulse[sp] = 1'b1;
            sp = sp + 1;
        end
    endtask

    task add_frame;
        input [7:0] b;
        integer i; reg p;
        begin
            add_step(0, 1'b0);                 // 起位
            for (i = 0; i < 8; i = i + 1)
                add_step(10 + i, b[i]);        // 数据位低位先出
            p = ^b;
            add_step(20, p);                   // 偶校验
            add_step(30, 1'b1);                // 止位
        end
    endtask

    task run_table;
        begin
            @(negedge clk);
            seq_idx   = 0;
            beat_no   = 0;
            line_drv  = step_lvl[0][0];
            seq_run   = 1'b1;
            wait (seq_run === 1'b0);
            repeat (4) @(posedge clk);
        end
    endtask

    task check_count;
        input [127:0] sid;
        input integer want;
        begin
            if (rx_count !== want) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=count want=%0d got=%0d",
                         sid, want, rx_count);
                fail_count = fail_count + 1;
            end
        end
    endtask

    task check_byte;
        input [127:0] sid;
        input integer pos;
        input [7:0]   want;
        begin
            if (rx_count <= pos || rx_list[pos] !== want) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=byte pos=%0d want=%02h got=%02h",
                         sid, pos, want, (rx_count > pos) ? rx_list[pos] : 8'hxx);
                fail_count = fail_count + 1;
            end else begin
                $display("SFACCT SCEN_DONE id=%0s result=PASS pos=%0d byte=%02h", sid, pos, want);
            end
        end
    endtask

    // place: 0=全程无清线 1=靠前比特 2=同帧中途 3=紧贴止位 4=校验位窗口
    task run_scenario;
        input [127:0] sid;
        input integer place;
        input integer pbeat;
        input [7:0]   oldb;
        input [7:0]   newb;
        integer i;
        begin
            cur_id = sid;
            pulse_beat_cur = pbeat;
            rx_count = 0;
            sp = 0;
            $display("SFACCT SCEN id=%0s place=%0d pulse_beat=%0d old=%02h new=%02h policy_hold=%0d",
                     sid, place, pbeat, oldb, newb, pol_hold);

            if (place == 0) begin
                // 路线一：全程无清线的完整回路（四字节），两口径账目相同
                add_frame(8'hA5);
                add_frame(8'h3C);
                add_frame(8'h00);
                add_frame(8'hFF);
            end else if (pol_hold === 1'b1) begin
                // 留位续采：脉冲窗就是旧帧自身的对应格，窗后接完旧帧剩余格
                case (place)
                    1: begin // 更靠前比特位：窗口 d1
                        add_step(0, 1'b0);
                        add_step(10, oldb[0]);
                        add_pulse_step(11, oldb[1]);
                        for (i = 2; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_step(20, ^oldb);
                        add_step(30, 1'b1);
                    end
                    2: begin // 同帧中途：窗口 d4
                        add_step(0, 1'b0);
                        for (i = 0; i < 4; i = i + 1) add_step(10 + i, oldb[i]);
                        add_pulse_step(14, oldb[4]);
                        for (i = 5; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_step(20, ^oldb);
                        add_step(30, 1'b1);
                    end
                    3: begin // 紧贴止位窗口：窗口即止位格
                        add_step(0, 1'b0);
                        for (i = 0; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_step(20, ^oldb);
                        add_pulse_step(30, 1'b1);
                    end
                    4: begin // 校验位窗口：窗口即偶校验格，随后止位收束
                        add_step(0, 1'b0);
                        for (i = 0; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_pulse_step(20, ^oldb);
                        add_step(30, 1'b1);
                    end
                    default: begin
                        $display("MID_CLEAR_FATAL bad place=%0d", place);
                        fail_count = fail_count + 1;
                    end
                endcase
            end else begin
                // 净空重开：前缀只到窗口前一格；清线窗为高电平脉冲槽，
                // 钩在窗首把 uart_rx 打回 IDLE，随后空闲等待并播新起位帧。
                case (place)
                    1: begin
                        add_step(0, 1'b0);
                        add_step(10, oldb[0]);
                        add_pulse_step(50, 1'b1);
                    end
                    2: begin
                        add_step(0, 1'b0);
                        for (i = 0; i < 4; i = i + 1) add_step(10 + i, oldb[i]);
                        add_pulse_step(50, 1'b1);
                    end
                    3: begin
                        add_step(0, 1'b0);
                        for (i = 0; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_step(20, ^oldb);
                        add_pulse_step(50, 1'b1);
                    end
                    4: begin
                        add_step(0, 1'b0);
                        for (i = 0; i < 8; i = i + 1) add_step(10 + i, oldb[i]);
                        add_pulse_step(50, 1'b1);
                    end
                    default: begin
                        $display("MID_CLEAR_FATAL bad place=%0d", place);
                        fail_count = fail_count + 1;
                    end
                endcase
                add_step(40, 1'b1);
                add_step(40, 1'b1);
                add_frame(newb);
            end

            step_len = sp;
            run_table();

            // 账目对账：口径决定每场景收字集合
            if (place == 0) begin
                check_count(sid, 4);
                check_byte(sid, 0, 8'hA5);
                check_byte(sid, 1, 8'h3C);
                check_byte(sid, 2, 8'h00);
                check_byte(sid, 3, 8'hFF);
            end else if (pol_hold === 1'b1) begin
                check_count(sid, 1);
                check_byte(sid, 0, oldb);
            end else begin
                check_count(sid, 1);
                check_byte(sid, 0, newb);
            end
        end
    endtask

    integer hold_arg;
    initial begin
        pol_hold = 1'b0;
        if ($value$plusargs("CLEAR_HOLD=%d", hold_arg))
            pol_hold = hold_arg[0];
        fail_count = 0;
        rst_n = 1'b0;
        line_drv = 1'b1;
        clear_evt = 1'b0;
        cur_id = "boot";
        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);
        $display("SFACCT RUN policy_hold=%0d (0=mid_wipe net-clear restart, 1=mid_hold continue)", pol_hold);

        // 四路现象样本 + 同帧中途判别样本；顺序：完整回路 / 靠前比特 / 同帧中途 / 止位窗 / 校验窗
        run_scenario("loop_multi_bytes", 0, -1, 8'h00, 8'h00);
        run_scenario("mid_clear_early",   1,  2, 8'h3C, 8'hA5);
        run_scenario("half_frame_cut",    2,  5, 8'hA5, 8'h3C);
        run_scenario("stop_bit_glitch",   3, 10, 8'h55, 8'hAA);
        run_scenario("mid_clear_parity",  4,  9, 8'h0F, 8'hF0);

        $display("SFACCT_ALL_PASS policy_hold=%0d failures=%0d", pol_hold, fail_count);
        if (fail_count == 0)
            $display("TB_PASS mid_clear policy_hold=%0d scen=5", pol_hold);
        else
            $display("MID_CLEAR_FAIL failures=%0d", fail_count);
        $finish;
    end

    initial begin
        #2_000_000;
        $display("MID_CLEAR_TIMEOUT");
        $finish;
    end
endmodule
