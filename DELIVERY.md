# 串帧（serframe · 仓号 45）中途清线口径交付说明

异步串口成帧观测底座。本次交付选定并实现了清线脉冲的**两面可切换口径**，
并用同一批四路现象样本 + 同帧判别样本守住多页一致与双门全绿。

## 1. 两种口径（同一运行内不中途换面）

| token | 轴标签 | RTL 行为 | 收字账目（判别样本 M/E） |
|---|---|---|---|
| `wipe`（出厂默认） | `policies/mid_wipe/axes.txt` 中途脉冲净线 · **净空重开** | `mid_pulse` 寄存出 `clear_req`，`uart_rx.clr` 把 FSM/位序/移位/校验全量清零回 `S_IDLE`；经两个空闲格后重新检测起位、播新帧 | M(`half_frame_cut`)→`3C`；E(`mid_clear_early`)→`A5` |
| `hold` | `policies/mid_hold/axes.txt` 中途脉冲留位 · **留位续采** | `mid_pulse` 不拉 `clear_req`，仅置 `hold_marker`；FSM 的 state/bit_idx 紧接脉冲前继续采样旧帧 | M→`A5`；E→`3C` |

换面后硬性对调不变量（`harness/midclear.py:check_swap` 自动裁决）：

```
wipe M={3C} == hold E={3C}
wipe E={A5} == hold M={A5}
```

冷启动开场两口径都从空闲等起位起步（TB 复位后先 4 个 negedge 再发 SFACCT RUN），此规矩未改。

## 2. 四路现象样本（`tb/tb_mid_clear.v`，五场景含判别样本）

| 场景 id | 现象 | 落点 | old→new | wipe 收字 | hold 收字 |
|---|---|---|---|---|---|
| `loop_multi_bytes` | 全程无清线完整回路 | — | — | `A5 3C 00 FF` | `A5 3C 00 FF` |
| `mid_clear_early` (E) | 清线落在更靠前比特位 | d1 窗 beat=2 | `3C→A5` | `A5` | `3C` |
| `half_frame_cut` (M) | 同一份帧内中途清线（判别） | d4 窗 beat=5 | `A5→3C` | `3C` | `A5` |
| `stop_bit_glitch` (S) | 紧贴止位窗口 | stop 窗 beat=10 | `55→AA` | `AA` | `55`（止位格正常收束） |
| `mid_clear_parity` (P) | 落在校验位窗口 | parity 窗 beat=9 | `0F→F0` | `F0` | `0F` |

所有收字均来自真实 `uart_rx` 的 `rx_done/data`；日志 `data/runs/midclear_<policy>.log`
中的 `SFACCT BEAT/PULSE/STATE/RX/SCEN_DONE` 行是三页数据与 Python 账目解析的唯一来源，
机器账目落 `data/runs/accounts_<policy>.json`、总验收落 `data/runs/acceptance.json`。

## 3. 钩子真实接入（非直通空桩）

- `rtl/mid_pulse.v`：按 `policy_hold` 分发——wipe 产生寄存一拍的 `clear_req`，
  hold 产生 `hold_marker`；`pulse_seen` 粘住冷启动内见过脉冲；`pulse_out` 仍透传事件。
- `rtl/uart_rx.v`：新增 `clr` 端口，clr 当拍全量复位成帧状态（净空口径的因果落点）。
- `rtl/dual_lane.v`：A/B 两槽各自独立 always 与寄存器；`clear_a` 只清甲槽锁存，
  `clear_b` 恒 0，无共享可变状态。
- `rtl/uart_top.v`：把 `mid_pulse → uart_rx.clr` 与 `mid_pulse → dual_lane.clear_a`、
  以及 A 路发沿(`tx_done/tx_data`)、B 路收字(`rx_done/rx_data`)分别锁入 `lane_a/b_byte/lock`。
- `tb/tb_neighbor_dual.v`：真实例化两钩，断言清线后甲槽 `11/22/33` 被清、
  乙槽 `AA/BB/CC` 不变，hold 下两侧保持，打印 `HOOK_CHAIN_OK` / `DUAL_ISOLATION_OK`。

邻线私有读数由 `harness/dual_slot.py` 用 `ThreadPoolExecutor(max_workers=2)`
在两个线程里分别读 `data/fixtures/slot_a_line|slot_b_line/bytes.txt` 与 `tx_edges.txt`，
并把发沿线拍按 start 分帧、LSB 重组、校验止位与偶校验回解；两槽字节/沿 token 必须不同且自洽。

## 4. 多页一致与两道独立绿灯

- 收字成列 `/api/rxbytes`、起止格位 `/api/edges`、发沿线拍 `/api/txwave`
  与 `/api/suite` 都由当前口径同一批 SFACCT 账目装配 `tables`（三张同口径表），
  通关并卷六行合取全部为过才 `ok=true`，不会给出相悖清线结论。
- 波形回路门：`scripts/run_sim.sh` → `TB_PASS loopback` + `SIM_PASS`。
- 综合晾单门：`scripts/run_synth.sh` → yosys `SYNTH_PASS no_latch_markers`
  且无 `$_DLATCH`/inferred latch（新 RTL 已实跑确认）。
- 邻线门 `scripts/run_neighbor.sh`、钩子门 `scripts/run_hooks.sh` 同样独立可跑。
- `harness/acceptance.py` 把 4 个门 + 邻线探针 + 口径持久化冷启动复核 +
  双口径 28 项单口径检查 + 6 项对调检查合为 40 项，全绿打印 `ACCEPT_ALL_GREEN`，
  失败 exit 1。

## 5. 切换口径与复现入口

持久裁决唯一入口 `harness/policy.py`，优先级：
环境变量 `SF_CLEAR_POLICY`（兼容 `CLEAR_POLICY/SF_POLICY/POLICY` 与中文别名）
> `data/runs/clear_policy` 持久文件 > 出厂 `wipe`。

```sh
# 全量验收：重跑四门 + wipe/hold 两批矩阵（约数秒~数十秒，视机器）
bash scripts/run_acceptance.sh            # = python3 -m harness.acceptance

# 联调链：sim -> synth -> neighbor -> hooks -> midclear(当前口径) -> acceptance --active
bash scripts/run_conj.sh                 # 末尾 CONJ_PASS / ACCEPTANCE_PASS

# 只核当前口径与既有门日志（供快速联调）
ACCEPT_ACTIVE=1 bash scripts/run_acceptance.sh

# 直接切口径（写持久文件）后重跑当前面批次
python3 -m harness.policy wipe           # 或 hold（模块亦可被 import 调 set_policy）
SF_CLEAR_POLICY=hold bash scripts/run_midclear.sh
```

页面：`docker compose up --build` 后打开 http://localhost:8000 ，
导航新增 **巡检页面**（`/inspect`）：两个口径按钮即时切换并持久化、
双口径 M/E 矩阵、四門与邻线状态、逐项裁决明细、
“复现四路夹具（当前口径）”(POST `/api/inspect`) 与
“跑全量验收”(POST `/api/acceptance`)。API 在 13000，nginx 反代 `/api/`。

新增/改动的后端路由：`GET/POST /api/policy`、`GET/POST /api/inspect`、
`POST /api/acceptance`；`ui_only` 已透传 `tables`。

## 6. 本地沙箱工具链说明

本工作区默认 PATH 不含 iverilog/yosys；免 root 解包的 Debian 工具链位于 `/tmp/eda/root`。
所有 `scripts/run_*.sh` 在解析 ROOT 后 source `scripts/eda_env.sh`：
检测到 `/tmp/eda/root/usr/bin/iverilog` 就前置 PATH 并设置
`LD_LIBRARY_PATH=/tmp/eda/root/usr/lib/x86_64-linux-gnu`（可用 `EDA_ROOT` 覆盖）；
在 Docker（apt 安装 iverilog/yosys）或系统已装环境中该目录不存在，脚本无副作用。
Python harness 仅用标准库，系统 `python3` 即可运行；后端本地联调可用
`/tmp/pyvenv`（fastapi 0.115.5 + uvicorn 0.32.1），
`PYTHONPATH=/workspace /tmp/pyvenv/bin/uvicorn app.main:app`（cwd=`backend`）。

最近一次干净环境（`env -i PATH=/usr/local/bin:/usr/bin:/bin`）实跑结果：
`run_conj.sh` rc=0（CONJ_PASS + ACCEPTANCE_PASS），
`run_acceptance.sh` 全量 40/40 通过（`data/runs/acceptance.json` all_green=true），
前端 `npm run build` 通过（Vite 5，含巡检页）。
