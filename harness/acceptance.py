"""串帧交付总验收：两道独立绿灯门 + 钩子接入 + 邻线隔离 + 双口径矩阵对调。

用法：
    python3 -m harness.acceptance              # 全量：重跑四门 + wipe/hold 两批矩阵
    python3 -m harness.acceptance --active     # 联调用：只核当前口径账目与既有门日志/邻线探针
    python3 -m harness.acceptance --json       # 只输出 JSON 报告路径与结果

退出码：全部检查通过为 0，否则 1。报告落 data/runs/acceptance.json 与 acceptance.log。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from harness import dual_slot, midclear as mc, policy as pol, synth_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

# 门定义：key, 标题, 脚本（全量模式重跑）, 日志, 必须出现的横幅/标记, 是否做锁存检测
GATES = [
    {
        "key": "wave_gate", "title": "波形回路门（run_sim.sh，TB_PASS loopback）",
        "script": "run_sim.sh", "log": "sim.log",
        "markers": ["TB_PASS loopback", "SIM_PASS"], "latch": False,
    },
    {
        "key": "synth_gate", "title": "综合晾单门（run_synth.sh，SYNTH_PASS 且无锁存）",
        "script": "run_synth.sh", "log": "synth.log",
        "markers": ["SYNTH_PASS"], "latch": True,
    },
    {
        "key": "neighbor_gate", "title": "邻线双线钩门（run_neighbor.sh，TB_PASS neighbor）",
        "script": "run_neighbor.sh", "log": "neighbor.log",
        "markers": ["TB_PASS neighbor", "NEIGHBOR_PASS"], "latch": False,
    },
    {
        "key": "hooks_gate", "title": "中途脉冲旁路钩接入（run_hooks.sh，HOOK_CHAIN_OK）",
        "script": "run_hooks.sh", "log": "hooks.log",
        "markers": ["TB_PASS neighbor", "HOOK_CHAIN_OK", "DUAL_ISOLATION_OK", "HOOKS_PASS"],
        "latch": False,
    },
]


def _chk(cid: str, title: str, ok: bool, detail: str = "", group: str = "core") -> dict[str, Any]:
    return {"id": cid, "title": title, "ok": bool(ok), "detail": detail, "group": group}


def _mc_check(c: dict[str, Any], group: str = "midclear") -> dict[str, Any]:
    """把 midclear 的 {name,ok,detail} 检查适配成验收条目。"""
    return _chk("mc:" + c["name"], c["name"], c["ok"], c.get("detail", ""), group=group)


def _run_script(script: str, timeout: int = 360) -> tuple[int, str]:
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / script)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def _read_log(name: str) -> str:
    p = RUNS / name
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def check_gate(g: dict[str, Any], rerun: bool) -> dict[str, Any]:
    rc = None
    run_tail = ""
    if rerun:
        try:
            rc, run_tail = _run_script(g["script"])
        except subprocess.TimeoutExpired:
            return _chk(g["key"], g["title"], False, f"{g['script']} 超时", group="gate")
    log = _read_log(g["log"])
    if not log and rerun:
        log = run_tail
    missing = [m for m in g["markers"] if m not in log]
    latch_hit = synth_parse.latch_hit(log) if g["latch"] else False
    ok = (rc in (0, None)) and not missing and not latch_hit
    detail_parts = []
    if rc is not None:
        detail_parts.append(f"script_rc={rc}")
    detail_parts.append("markers=" + ("齐全" if not missing else f"缺 {missing}"))
    if g["latch"]:
        detail_parts.append(f"latch_hit={latch_hit}")
    return _chk(g["key"], g["title"], ok, "；".join(detail_parts), group="gate")


def check_dual_probe() -> tuple[dict[str, Any], dict[str, Any]]:
    probe = dual_slot.probe_parallel()
    chk = _chk(
        "dual_isolation",
        "邻线禁串：双线程私有读取两侧收字/发沿且彼此隔离、发沿回解自洽",
        probe["ok"],
        (f"甲 {probe['a']}（{probe['edge_count_a']} 沿, 回解一致={probe['consistent_a']}）；"
         f"乙 {probe['b']}（{probe['edge_count_b']} 沿, 回解一致={probe['consistent_b']}）；{probe['note']}"),
        group="neighbor",
    )
    return chk, probe


def _cold_start_policy() -> str:
    """干净环境（剥掉所有口径环境变量）起新 Python 进程读持久选择，验证冷启动可复现。"""
    env = {k: v for k, v in os.environ.items() if k not in pol.ENV_KEYS}
    proc = subprocess.run(
        [sys.executable, "-c", "from harness import policy as p; print(p.active_policy())"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60,
    )
    return (proc.stdout or "").strip()


def check_persistence() -> dict[str, Any]:
    active = pol.active_policy()
    cold = _cold_start_policy()
    pf = pol.POLICY_FILE
    persisted = pf.exists() and pol.normalize(pf.read_text(encoding="utf-8").strip()) == active or (
        not pf.exists() and active == pol.WIPE
    )
    ok = cold == active and active in (pol.WIPE, pol.HOLD) and persisted
    return _chk(
        "policy_persist",
        "清线口径持久化：冷启动新进程仍紧扣同一口径",
        ok,
        f"当前={active}（{pol.LABELS[active]}）；冷启动读数={cold}；"
        f"持久文件={'存在 ' + pf.read_text(encoding='utf-8').strip() if pf.exists() else '缺省出厂 wipe'}",
        group="policy",
    )


def collect_full() -> dict[str, Any]:
    """全量验收：重跑四门 + 双口径批次 + 矩阵对调 + 邻线 + 持久化。"""
    RUNS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    checks: list[dict[str, Any]] = []
    for g in GATES:
        checks.append(check_gate(g, rerun=True))

    dual_chk, probe = check_dual_probe()
    checks.append(dual_chk)
    checks.append(check_persistence())

    accts: dict[str, Any] = {}
    for p in (pol.WIPE, pol.HOLD):
        acct = mc.run_batch(p)
        accts[p] = acct
        checks.extend(_mc_check(c) for c in mc.check_policy_accounts(acct))
    checks.extend(_mc_check(c, group="swap") for c in mc.check_swap(accts[pol.WIPE], accts[pol.HOLD]))

    all_green = all(c["ok"] for c in checks)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "full",
        "elapsed_sec": round(time.time() - started, 1),
        "active_policy": pol.active_policy(),
        "all_green": all_green,
        "checks": checks,
        "dual_probe": {k: v for k, v in probe.items() if k != "slots"},
        "matrix": {
            p: {
                "ok": a.get("ok"), "script_ok": a.get("script_ok"),
                "policy_hold": a.get("policy_hold"),
                "rx": {sid: sc.get("rx_bytes", []) for sid, sc in a.get("scenarios", {}).items()},
            }
            for p, a in accts.items()
        },
    }
    (RUNS / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def collect_active() -> dict[str, Any]:
    """联调/run_conj：核既有门日志、邻线探针、当前口径账目（缺日志才补跑）。"""
    RUNS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    active = pol.active_policy()
    checks: list[dict[str, Any]] = []
    for g in GATES:
        checks.append(check_gate(g, rerun=False))

    dual_chk, probe = check_dual_probe()
    checks.append(dual_chk)
    checks.append(check_persistence())

    acct = mc.load_accounts(active)
    if acct is None or not acct.get("ok"):
        acct = mc.run_batch(active)
    checks.extend(_mc_check(c) for c in mc.check_policy_accounts(acct))

    # 对调不变量只要双口径日志/账目都在就一并核（交付环境两份都跑过）
    w = mc.load_accounts(pol.WIPE)
    h = mc.load_accounts(pol.HOLD)
    swap_available = bool(w and h)
    if swap_available:
        checks.extend(_mc_check(c, group="swap") for c in mc.check_swap(w, h))
    else:
        checks.append(_chk("swap_matrix", "M/E 整套对调矩阵（双口径账目齐备）", False,
                           "缺少另一面口径账目，请先跑全量验收 python3 -m harness.acceptance",
                           group="policy"))

    all_green = all(c["ok"] for c in checks)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "active",
        "elapsed_sec": round(time.time() - started, 1),
        "active_policy": active,
        "all_green": all_green,
        "checks": checks,
        "dual_probe": {k: v for k, v in probe.items() if k != "slots"},
        "matrix": {
            active: {
                "ok": acct.get("ok"), "script_ok": acct.get("script_ok"),
                "policy_hold": acct.get("policy_hold"),
                "rx": {sid: sc.get("rx_bytes", []) for sid, sc in acct.get("scenarios", {}).items()},
            }
        },
        "swap_available": swap_available,
    }
    (RUNS / "acceptance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def render_text(report: dict[str, Any]) -> str:
    out: list[str] = []
    out.append("=" * 72)
    out.append(f"串帧交付验收  mode={report['mode']}  active={report['active_policy']} "
               f"({pol.LABELS.get(report['active_policy'], '')})  "
               f"elapsed={report.get('elapsed_sec')}s")
    out.append("=" * 72)
    for c in report["checks"]:
        mark = "[PASS]" if c["ok"] else "[FAIL]"
        out.append(f"{mark} {c['title']}")
        if c["detail"]:
            out.append(f"        {c['detail']}")
    out.append("-" * 72)
    if report["all_green"]:
        out.append("ACCEPT_ALL_GREEN：波形回路门、综合晾单门双绿；钩子接入；邻线隔离；"
                   "双口径账目相反且 M/E 整套对调；多页一致。")
    else:
        n_bad = sum(1 for c in report["checks"] if not c["ok"])
        out.append(f"ACCEPT_HAS_FAILURES：{n_bad} 项未过，详见 data/runs/acceptance.json")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="串帧交付总验收")
    parser.add_argument("--active", action="store_true", help="只核当前口径与既有门日志")
    parser.add_argument("--json", action="store_true", help="仅输出 JSON 报告摘要")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

    report = collect_active() if args.active else collect_full()
    text = render_text(report)
    (RUNS / "acceptance.log").write_text(text + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({"all_green": report["all_green"],
                          "report": str(RUNS / "acceptance.json"),
                          "log": str(RUNS / "acceptance.log")}, ensure_ascii=False))
    else:
        print(text)
    return 0 if report["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
