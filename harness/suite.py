from __future__ import annotations

import subprocess
from pathlib import Path

from harness import (
    acceptance,
    dual_slot,
    frame_table,
    midclear as mc,
    policy as pol,
    synth_parse,
    wave_parse,
)

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str, timeout: int = 300) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


# 线册里给已知夹具补中文现象说明，保证首页与巡检页用同一套样本命名。
FIXTURE_TITLES = {
    "baseline_a5": "基线字节 A5 完整回路",
    "baseline_3c": "基线字节 3C 完整回路",
    "even_parity_ok": "偶校验通过样本",
    "odd_parity_ok": "奇校验策略样本",
    "parity_mismatch": "校验不符裁定样本",
    "dense_tick": "密集节拍发生器",
    "sparse_tick": "稀疏节拍发生器",
    "break_short": "短断流毛刺",
    "break_long": "长拉低断流标记",
    "mid_clear_early": "清线落在更靠前比特位（E）",
    "half_frame_cut": "同帧中途清线判别样本（M）",
    "stop_bit_glitch": "清线紧贴止位窗口（S）",
    "mid_clear_parity": "清线落在校验位窗口（P）",
    "start_bit_bounce": "起位抖动",
    "loop_multi_bytes": "全程无清线四字节完整回路",
    "rx_only_idle": "仅接收侧空闲观察",
    "tx_busy_overlap": "收发忙重叠",
    "sticky_clear": "粘滞清除标记",
    "neighbor_slot_a": "邻签槽甲（11/22/33 私有账）",
    "neighbor_slot_b": "邻签槽乙（AA/BB/CC 私有账）",
    "batch_two_good": "批线两帧良好",
    "batch_one_bad": "批线一帧损坏",
    "batch_bad_first": "批线首帧损坏",
    "batch_bad_last": "批线末帧损坏",
}


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    names = [n.strip() for n in names if n.strip()]
    mid_ids = {s["id"] for s in mc.SCENARIOS}
    return {
        "title": "线册首页",
        "summary": (
            f"已装夹具 {len(names)} 套；含中途清线四路现象样本 + 同帧判别样本，"
            "可在巡检页面按当前口径一致复现"
        ),
        "lines": [
            "本册主骨是异步成帧，不是队列满空，也不是行场像素窗。",
            "清线两面口径：mid_wipe 净空重开 / mid_hold 留位续采，切换后 M/E 账目整套对调。",
            "夹具只作现象样本；通关要仿真、综合晾单与页面对拍同时站住。",
        ],
        "table": {
            "headers": ["序号", "夹具", "现象说明"],
            "rows": [
                [str(i), n, FIXTURE_TITLES.get(n, ("中途清线批次样本" if n in mid_ids else "线册夹具"))]
                for i, n in enumerate(names, 1)
            ],
        },
        "ok": True,
    }


def _active_acct() -> dict | None:
    """当前生效口径的账目（优先 JSON，其次直接解析日志）。"""
    return mc.load_accounts(pol.active_policy())


def _mid_tables(acct: dict) -> list[dict]:
    label = acct.get("label", pol.LABELS.get(acct.get("policy"), ""))
    return [
        {
            "title": f"脉冲后收字成列（{label}）",
            "headers": ["四路现象样本", "脉冲落点", "当前口径", "收字成列", "裁决"],
            "rows": mc.rx_table_rows(acct),
        },
        {
            "title": f"起止格位·脉冲前后相位（{label}）",
            "headers": ["四路现象样本", "落点格窗", "脉冲前真实 FSM 相位", "脉冲后格位结论"],
            "rows": mc.edges_table_rows(acct),
        },
        {
            "title": f"发沿线拍·逐格沿拍（{label}）",
            "headers": ["四路现象样本", "沿拍规模", "清线落点拍", "末三拍与自洽"],
            "rows": mc.tx_table_rows(acct),
        },
    ]


def run_tx_wave() -> dict:
    ok, log = _run("run_sim.sh")
    lines = [ln for ln in log.splitlines() if ln.strip()][-12:]
    acct = _active_acct()
    tables: list[dict] = []
    mid_ok = True
    if acct:
        tables.append(_mid_tables(acct)[2])  # 发沿线拍三页之三
        mid_checks = mc.check_policy_accounts(acct)
        mid_ok = all(c["ok"] for c in mid_checks)
        lines = mc.summary_lines(acct) + ["—"] + lines
    return {
        "title": "发沿线拍",
        "summary": (
            f"发送沿与回路字节已对齐；清线批次发沿线拍紧扣 {pol.policy_label()} "
            if ok and mid_ok else "发沿线拍或清线沿拍账目未过"
        ),
        "lines": lines or ["（无输出）"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [["回路激励", "通过" if ok else "失败"], ["标记", wave_parse.sim_banner()]],
        },
        "tables": tables,
        "ok": ok and mid_ok,
        "policy": pol.active_policy(),
    }


def rx_view() -> dict:
    rows = frame_table.byte_rows()
    sim_log = RUNS / "sim.log"
    sim_ok = sim_log.exists() and "TB_PASS" in sim_log.read_text(
        encoding="utf-8", errors="replace"
    )
    acct = _active_acct()
    tables: list[dict] = []
    mid_ok = True
    lines = ["成列只展示可读字节与过否，不甩原始结构包。"]
    if acct:
        tables.append(_mid_tables(acct)[0])  # 收字成列三页之一
        mid_checks = mc.check_policy_accounts(acct)
        mid_ok = all(c["ok"] for c in mid_checks)
        lines = lines + mc.summary_lines(acct)
    return {
        "title": "收字成列",
        "summary": (
            f"接收字节列与期望对齐；中途清线收字紧扣 {pol.policy_label()}"
            if sim_ok and mid_ok else "请先跑发沿线拍或巡检复现清线批次"
        ),
        "lines": lines,
        "table": {"headers": ["基线字节", "期望"], "rows": rows},
        "tables": tables,
        "ok": sim_ok and mid_ok,
        "policy": pol.active_policy(),
    }


def edges_view() -> dict:
    acct = _active_acct()
    tables: list[dict] = []
    mid_ok = True
    if acct:
        tables.append(_mid_tables(acct)[1])  # 起止格位三页之二
        mid_checks = mc.check_policy_accounts(acct)
        mid_ok = all(c["ok"] for c in mid_checks)
    return {
        "title": "起止格位",
        "summary": (
            f"起位拉低、止位拉高是成帧边界；清线后格位行为对齐 {pol.policy_label()}"
            if mid_ok else "起止格位与当前口径冲突"
        ),
        "lines": [
            "起位必须能在线上看到一段低电平。",
            "wipe：脉冲当拍钩出 clear_req，FSM 全量清零回 S_IDLE，经两个空闲格重等起位。",
            "hold：不发清线请求，位相位与 bit_idx 紧接脉冲前继续，旧半帧不被抹掉。",
        ],
        "table": {
            "headers": ["格位", "对外观感"],
            "rows": [["起位", "拉低开帧"], ["数据位", "低位先出"], ["止位", "拉高收束"]],
        },
        "tables": tables,
        "ok": mid_ok,
        "policy": pol.active_policy(),
    }


def parity_view() -> dict:
    ok, log = _run("run_parity.sh")
    return {
        "title": "奇偶裁定",
        "summary": "奇偶夹具已跑通" if ok else "奇偶裁定未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or ["（无输出）"],
        "table": {
            "headers": ["用例", "数据", "期望"],
            "rows": frame_table.parity_rows(),
        },
        "ok": ok,
    }


def baud_view() -> dict:
    ok, log = _run("run_baud.sh")
    return {
        "title": "节拍疏密",
        "summary": "节拍发生器吐沿正常" if ok else "节拍疏密未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def break_view() -> dict:
    ok, log = _run("run_break.sh")
    return {
        "title": "断流标记",
        "summary": "长拉低可记一记断流" if ok else "断流标记未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-8:] or ["（无输出）"],
        "ok": ok,
    }


def loop_view() -> dict:
    return {
        "title": "回路对读",
        "summary": wave_parse.sim_banner(),
        "lines": [
            "发送线折回接收后，字节列必须对得上。",
            "对拍与发沿线拍、收字成列同边，缺一未完成。",
        ],
        "table": {"headers": ["序号", "夹具", "状态"], "rows": wave_parse.scenario_rows()},
        "ok": "已绿" in wave_parse.sim_banner(),
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    ok = ok_n and probe["ok"]
    slots = probe["slots"]
    tables = [
        {
            "title": "邻签槽甲 slot_a_line：双线程私有收字 + 发沿回解",
            "headers": ["私有收字 bytes.txt", "发沿拍数", "发沿回解", "收字/发沿自洽"],
            "rows": [[
                " ".join(probe["a"]), str(probe["edge_count_a"]),
                " ".join(slots["a"]["decoded"]), "是" if probe["consistent_a"] else "否",
            ]],
        },
        {
            "title": "邻签槽乙 slot_b_line：双线程私有收字 + 发沿回解",
            "headers": ["私有收字 bytes.txt", "发沿拍数", "发沿回解", "收字/发沿自洽"],
            "rows": [[
                " ".join(probe["b"]), str(probe["edge_count_b"]),
                " ".join(slots["b"]["decoded"]), "是" if probe["consistent_b"] else "否",
            ]],
        },
    ]
    return {
        "title": "邻线禁串",
        "summary": probe["note"] if ok else "邻线禁串未过",
        "lines": [
            f"甲槽：{' '.join(probe['a'])}（{probe['edge_count_a']} 发沿，回解一致={probe['consistent_a']}）",
            f"乙槽：{' '.join(probe['b'])}（{probe['edge_count_b']} 发沿，回解一致={probe['consistent_b']}）",
            "RTL 层：甲槽 clear_a 只清 lane_a 锁存，乙槽 clear_b 恒 0，两路无共享可变状态。",
            *[ln for ln in log.splitlines() if ln.strip()][-6:],
        ],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["双线旁路激励（tb_neighbor_dual）", "通过" if ok_n else "失败"],
                ["双线程私有读隔离", "分开" if probe["ok"] else "串改"],
                ["甲槽发沿回解==收字", "是" if probe["consistent_a"] else "否"],
                ["乙槽发沿回解==收字", "是" if probe["consistent_b"] else "否"],
            ],
        },
        "tables": tables,
        "ok": ok,
        "policy": pol.active_policy(),
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    status = synth_parse.synth_status()
    latch_hit = synth_parse.latch_hit(log) if log else status["latch_hit"]
    ok = ok and (not latch_hit) and ("SYNTH_PASS" in log)
    return {
        "title": "综合晾单",
        "summary": "未发现锁存器痕迹，yosys 综合通过" if ok else "综合晾单未过",
        "lines": [ln for ln in log.splitlines() if ln.strip()][-10:] or status["lines"],
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["综合脚本", "通过" if ok else "失败"],
                ["锁存器痕迹", "有" if latch_hit else "无"],
                ["顶层", "uart_top（含 mid_pulse / dual_lane / uart_rx.clr）"],
            ],
        },
        "ok": ok,
    }


# ---------------- 清线口径：选择 / 巡检矩阵 / 总验收 ----------------


def policy_view() -> dict:
    active = pol.active_policy()
    return {
        "title": "清线口径裁决",
        "summary": f"当前生效：{pol.LABELS[active]}；同一运行内不中途换面，冷启动开场仍从空闲等起位。",
        "lines": [
            "wipe=mid_wipe 净空重开：清线脉冲经 mid_pulse 寄存出 clear_req，uart_rx 全量清零回 S_IDLE，"
            "收字列不残留脉冲前字节，发沿线拍呈现空闲→新起位。",
            "hold=mid_hold 留位续采：mid_pulse 不拉 clear_req，位相位与未完成帧采样进度紧接脉冲前继续。",
            "选择持久化于 data/runs/clear_policy；脚本（SF_CLEAR_POLICY 优先）、页面、通关并卷同走 harness.policy。",
        ],
        "table": {
            "headers": ["口径 token", "轴标签", "脉冲后行为", "M 样本账目", "E 样本账目"],
            "rows": [
                ["wipe", "policies/mid_wipe：中途脉冲净线", "清空半帧、退回空闲重等起位", "M→3C（新帧）", "E→A5（新帧）"],
                ["hold", "policies/mid_hold：中途脉冲留位", "沿原相位续采旧半帧", "M→A5（旧帧）", "E→3C（旧帧）"],
            ],
        },
        "policy": active,
        "options": [
            {"token": pol.WIPE, "label": pol.LABELS[pol.WIPE],
             "short": "净空重开", "desc": "脉冲后收字列清空、退回空闲重新等待起位"},
            {"token": pol.HOLD, "label": pol.LABELS[pol.HOLD],
             "short": "留位续采", "desc": "位相位与采样进度紧接脉冲前继续，不抹旧半帧"},
        ],
        "persisted": pol.POLICY_FILE.exists(),
        "ok": True,
    }


def set_policy_view(token: str) -> dict:
    saved = pol.set_policy(token)
    view = policy_view()
    view["summary"] = f"口径已切换并持久化为 {pol.LABELS[saved]}；刷新巡检/三页即按新口径复现。"
    view["changed_to"] = saved
    return view


def inspect_view(rerun: bool = False) -> dict:
    """巡检页面数据：双口径矩阵 + M/E 对调 + 三门状态 + 邻线探针 + 当前口径三页表。"""
    active = pol.active_policy()
    acct = mc.run_batch(active) if rerun else _active_acct()
    w = mc.load_accounts(pol.WIPE)
    h = mc.load_accounts(pol.HOLD)

    checks: list[dict] = []
    if acct:
        checks.extend(mc.check_policy_accounts(acct))
    if w and h:
        checks.extend(mc.check_swap(w, h))
    gate_checks = [acceptance.check_gate(g, rerun=False) for g in acceptance.GATES]
    dual_chk, probe = acceptance.check_dual_probe()
    all_ok = (
        bool(acct and acct.get("ok"))
        and all(c["ok"] for c in checks)
        and all(g["ok"] for g in gate_checks)
        and dual_chk["ok"]
    )

    matrix_rows: list[list[str]] = []
    for meta in mc.SCENARIOS:
        sid = meta["id"]
        wrx = " ".join(w["scenarios"].get(sid, {}).get("rx_bytes", [])) if w else "—"
        hrx = " ".join(h["scenarios"].get(sid, {}).get("rx_bytes", [])) if h else "—"
        if meta["role"] == "clean":
            swap_note = "两口径相同"
        elif meta["role"] == "mid":
            swap_note = "wipe M == hold E == 3C"
        elif meta["role"] == "early":
            swap_note = "wipe E == hold M == A5"
        else:
            swap_note = "落点不同，各自对齐本口径"
        matrix_rows.append([
            meta["title"], meta.get("window") or "无脉冲",
            f"old={meta['old']} / new={meta['new']}" if meta["old"] else "四字节序列",
            wrx or "（未跑）", hrx or "（未跑）", swap_note,
        ])

    tables = _mid_tables(acct) if acct else []
    lines: list[str] = []
    if acct:
        lines = mc.summary_lines(acct)
    lines += [
        f"门状态：" + "；".join(f"{g['title'].split('（')[0]}={'绿' if g['ok'] else '红'}" for g in gate_checks),
        f"邻线探针：{'隔离自洽' if probe['ok'] else '异常'}（甲 {probe['a']} / 乙 {probe['b']}）",
        "切换口径后本页与收字成列、起止格位、发沿线拍三页同时换面，M/E 整套对调。",
    ]
    return {
        "title": "巡检页面",
        "summary": (
            f"当前口径 {pol.LABELS[active]}；双口径矩阵与对调检查全部一致"
            if all_ok else "巡检发现冲突或缺账，请点“复现四路夹具”或跑全量验收"
        ),
        "lines": lines,
        "table": {
            "headers": ["四路样本", "落点", "旧/新配对", "wipe 净空收字", "hold 留位收字", "对调判别"],
            "rows": matrix_rows,
        },
        "tables": tables,
        "checks": [{"name": c["name"], "ok": c["ok"], "detail": c.get("detail", "")} for c in checks],
        "gates": [{"key": g["id"], "title": g["title"], "ok": g["ok"], "detail": g["detail"]}
                  for g in gate_checks],
        "dual": {"a": probe["a"], "b": probe["b"], "edge_count_a": probe["edge_count_a"],
                 "edge_count_b": probe["edge_count_b"], "consistent_a": probe["consistent_a"],
                 "consistent_b": probe["consistent_b"], "ok": probe["ok"], "note": probe["note"]},
        "policy": active,
        "options": policy_view()["options"],
        "ok": all_ok,
    }


def acceptance_view() -> dict:
    report = acceptance.collect_full()
    return {
        "title": "全量验收（双门 + 双口径矩阵）",
        "summary": (
            "ACCEPT_ALL_GREEN：双门全绿、钩子接入、邻线隔离、M/E 对调成立"
            if report["all_green"] else "ACCEPT_HAS_FAILURES：存在未过项，见下表与 acceptance.json"
        ),
        "lines": acceptance.render_text(report).splitlines(),
        "table": {
            "headers": ["检查项", "结果", "明细"],
            "rows": [[c["title"], "通过" if c["ok"] else "未过", c["detail"]] for c in report["checks"]],
        },
        "ok": report["all_green"],
        "report_path": str(RUNS / "acceptance.json"),
    }


def run_suite() -> dict:
    """通关并卷：所有页与门合取，且清线结论必须与当前口径一致、不得相悖。"""
    a = run_tx_wave()
    b = run_synth()
    c = neighbor_view()

    hook_ok, hook_log = _run("run_hooks.sh")
    hook_markers = ["TB_PASS neighbor", "HOOK_CHAIN_OK", "DUAL_ISOLATION_OK", "HOOKS_PASS"]
    hook_text = hook_log or _read_log_text("hooks.log")
    hook_ok = hook_ok and all(m in hook_text for m in hook_markers)

    active = pol.active_policy()
    acct = mc.run_batch(active)  # 通关并卷自身复现当前口径四路，杜绝旧日志与口径不符
    mid_checks = mc.check_policy_accounts(acct)
    mid_ok = acct.get("script_ok") and all(c["ok"] for c in mid_checks)

    w = mc.load_accounts(pol.WIPE)
    h = mc.load_accounts(pol.HOLD)
    swap_checks = mc.check_swap(w, h) if (w and h) else []
    swap_ok = bool(swap_checks) and all(c["ok"] for c in swap_checks)

    ok = bool(a.get("ok") and b.get("ok") and c.get("ok") and hook_ok and mid_ok and swap_ok)
    tables = _mid_tables(acct) if acct else []
    swap_line = next((c["detail"] for c in swap_checks if "整套对调" in c["name"]), "双口径账目缺失")
    return {
        "title": "通关并卷",
        "summary": (
            f"通关并卷紧扣 {pol.LABELS[active]}：双门全绿、三页同口径、M/E 整套对调成立"
            if ok else "通关并卷未齐或清线结论冲突，不得判过"
        ),
        "lines": [
            f"当前清线口径：{pol.LABELS[active]}（选择持久化，冷启动重跑不变）",
            f"波形回路门/发沿线拍页：{'过' if a.get('ok') else '未过'}",
            f"综合晾单门（无锁存）：{'过' if b.get('ok') else '未过'}",
            f"邻线禁串（双线程私有读）：{'过' if c.get('ok') else '未过'}",
            f"中途脉冲旁路钩接入：{'过' if hook_ok else '未过'}",
            f"当前口径四路账目：{'过' if mid_ok else '未过'}",
            f"换面 M/E 整套对调：{'过' if swap_ok else '未过'}（{swap_line}）",
            "收字成列、起止格位、发沿线拍三页均由本口径同一批 SFACCT 账目装配。",
        ],
        "table": {
            "headers": ["合取项", "结果"],
            "rows": [
                ["波形回路门 + 发沿线拍页", "过" if a.get("ok") else "未过"],
                ["综合晾单门（SYNTH_PASS 无锁存）", "过" if b.get("ok") else "未过"],
                ["邻线禁串 + 邻线双线钩", "过" if c.get("ok") else "未过"],
                ["中途脉冲旁路钩真实接入", "过" if hook_ok else "未过"],
                [f"当前口径四路一致（{active}）", "过" if mid_ok else "未过"],
                ["换面 M/E 收字整套对调", "过" if swap_ok else "未过"],
            ],
        },
        "tables": tables,
        "ok": ok,
        "policy": active,
    }


def _read_log_text(name: str) -> str:
    p = RUNS / name
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def guide_view() -> dict:
    return {
        "title": "入门说明",
        "summary": "串帧观测面使用约定",
        "lines": [
            "页面只展示中文摘要、表格与短备忘，不会弹出原始结构包。",
            "先看线册首页与巡检页面；巡检页可切换清线口径并一键复现四路夹具。",
            "清线两面：净空重开（wipe/mid_wipe）与留位续采（hold/mid_hold），切换后 M/E 账目整套对调。",
            "通关并卷要求多页同时过关；波形回路门与综合晾单门是两道独立绿灯，缺一不可。",
        ],
        "ok": True,
    }
