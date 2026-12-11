"""中途清线四路夹具的运行、账目解析与多页一致性裁决。

数据来源只有真实仿真日志 data/runs/midclear_<policy>.log 中的 SFACCT 行
（由 tb/tb_mid_clear.v 产生，收字来自真实 uart_rx）。本模块不杜撰账目，
只做解析、跨口径对调校验和页面表格装配。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from harness import policy as pol

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"

# 四路现象样本 + 同帧中途判别样本。old/new 是夹具配对字节：
#   wipe 口径收脉冲后重启帧 new；hold 口径接续旧帧 old。
# 刻意令 E(early) 与 M(mid) 的 old/new 交叉，保证换面后两份样本收字集合整套对调。
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "loop_multi_bytes",
        "route": "route_clean",
        "role": "clean",
        "title": "全程无清线的完整回路",
        "place": 0,
        "pulse_beat": None,
        "old": None,
        "new": None,
        "expect_both": ["A5", "3C", "00", "FF"],
    },
    {
        "id": "mid_clear_early",
        "route": "route_early",
        "role": "early",
        "title": "清线脉冲落在更靠前的比特位",
        "place": 1,
        "pulse_beat": 2,
        "window": "d1 数据位窗",
        "old": "3C",
        "new": "A5",
    },
    {
        "id": "half_frame_cut",
        "route": "discriminator_mid",
        "role": "mid",
        "title": "同一份帧内中途清线（空列重开/半帧接续判别样本）",
        "place": 2,
        "pulse_beat": 5,
        "window": "d4 数据位窗",
        "old": "A5",
        "new": "3C",
    },
    {
        "id": "stop_bit_glitch",
        "route": "route_stop",
        "role": "stop",
        "title": "清线脉冲紧贴止位窗口",
        "place": 3,
        "pulse_beat": 10,
        "window": "止位格窗口",
        "old": "55",
        "new": "AA",
    },
    {
        "id": "mid_clear_parity",
        "route": "route_parity",
        "role": "parity",
        "title": "清线脉冲落在校验位窗口",
        "place": 4,
        "pulse_beat": 9,
        "window": "偶校验格窗口",
        "old": "0F",
        "new": "F0",
    },
]
BY_ID = {s["id"]: s for s in SCENARIOS}
ROUTE_IDS = ["loop_multi_bytes", "mid_clear_early", "stop_bit_glitch", "mid_clear_parity"]

_RE_RUN = re.compile(r"SFACCT RUN policy_hold=(\d)")
_RE_SCEN = re.compile(
    r"SFACCT SCEN id=(?P<id>\S+) place=(?P<place>\d+) pulse_beat=(?P<pb>-?\d+) "
    r"old=(?P<old>[0-9a-fA-F]{2}) new=(?P<new>[0-9a-fA-F]{2}) policy_hold=(?P<ph>\d)"
)
_RE_BEAT = re.compile(
    r"SFACCT BEAT id=(?P<id>\S+) beat=(?P<beat>\d+) code=(?P<code>\d+) "
    r"cell=\s*(?P<cell>[A-Za-z_][A-Za-z0-9_]*)\s+level=(?P<lvl>[01])\s+edge=\s*(?P<edge>fall|rise|none)"
)
_RE_PULSE = re.compile(
    r"SFACCT PULSE id=(?P<id>\S+) beat=(?P<beat>\d+) window_code=(?P<wc>\d+) "
    r"state_before=(?P<sb>\d+) bit_before=(?P<bb>\d+) policy_hold=(?P<ph>\d)"
)
_RE_STATE = re.compile(
    r"SFACCT STATE id=(?P<id>\S+) when=(?P<when>\w+) state=(?P<st>\d+) "
    r"bit_idx=(?P<bi>\d+) clear_req=(?P<cr>[01]) hold_marker=(?P<hm>[01])"
)
_RE_RX = re.compile(
    r"SFACCT RX id=(?P<id>\S+) seq=(?P<seq>\d+) byte=(?P<byte>[0-9a-fA-F]{2}) "
    r"fe=(?P<fe>[01]) pe=(?P<pe>[01])"
)
_RE_DONE = re.compile(r"SFACCT SCEN_DONE id=(?P<id>\S+) result=(?P<res>PASS|FAIL)(?P<rest>.*)")
_RE_ALL = re.compile(r"SFACCT_ALL_PASS policy_hold=(\d) failures=(\d+)")
_RE_BANNER = re.compile(r"TB_PASS mid_clear policy_hold=(\d) scen=(\d+)")

STATE_NAMES = {0: "S_IDLE 空闲等待起位", 1: "S_START 起位校验", 2: "S_DATA 数据采样",
               3: "S_PAR 校验采样", 4: "S_STOP 止位收束"}
CODE_NAMES = {0: "起位", 10: "d0", 11: "d1", 12: "d2", 13: "d3", 14: "d4",
              15: "d5", 16: "d6", 17: "d7", 20: "校验位", 30: "止位",
              40: "空闲", 50: "清线窗"}


def _empty_scen(sid: str) -> dict[str, Any]:
    return {"id": sid, "header": None, "beats": [], "pulses": [], "states": [],
            "rx": [], "done": [], "ok": False}


def parse_log(log_text: str, policy: str | None = None) -> dict[str, Any]:
    m_run = _RE_RUN.search(log_text)
    policy_hold = int(m_run.group(1)) if m_run else (1 if policy == pol.HOLD else 0)
    resolved = policy or (pol.HOLD if policy_hold else pol.WIPE)

    acct: dict[str, Any] = {
        "policy": resolved,
        "policy_hold": policy_hold,
        "label": pol.LABELS.get(resolved, resolved),
        "all_pass_line": None,
        "failures": None,
        "banner": False,
        "scenarios": {},
    }
    for line in log_text.splitlines():
        if not line.startswith("SFACCT"):
            if "TB_PASS mid_clear" in line:
                mb = _RE_BANNER.search(line)
                acct["banner"] = bool(mb and int(mb.group(1)) == policy_hold)
            continue
        if m := _RE_SCEN.search(line):
            sid = m.group("id")
            acct["scenarios"][sid] = _empty_scen(sid)
            acct["scenarios"][sid]["header"] = {
                "place": int(m.group("place")), "pulse_beat": int(m.group("pb")),
                "old": m.group("old").upper(), "new": m.group("new").upper(),
                "policy_hold": int(m.group("ph")),
            }
        elif m := _RE_BEAT.search(line):
            sid = m.group("id")
            sc = acct["scenarios"].setdefault(sid, _empty_scen(sid))
            sc["beats"].append({"beat": int(m.group("beat")), "code": int(m.group("code")),
                                "cell": m.group("cell").strip(), "level": int(m.group("lvl")),
                                "edge": m.group("edge")})
        elif m := _RE_PULSE.search(line):
            sid = m.group("id")
            sc = acct["scenarios"].setdefault(sid, _empty_scen(sid))
            sc["pulses"].append({"beat": int(m.group("beat")), "window_code": int(m.group("wc")),
                                 "state_before": int(m.group("sb")),
                                 "bit_before": int(m.group("bb")),
                                 "policy_hold": int(m.group("ph"))})
        elif m := _RE_STATE.search(line):
            sid = m.group("id")
            sc = acct["scenarios"].setdefault(sid, _empty_scen(sid))
            sc["states"].append({"when": m.group("when"), "state": int(m.group("st")),
                                 "bit_idx": int(m.group("bi")),
                                 "clear_req": int(m.group("cr")),
                                 "hold_marker": int(m.group("hm"))})
        elif m := _RE_RX.search(line):
            sid = m.group("id")
            sc = acct["scenarios"].setdefault(sid, _empty_scen(sid))
            sc["rx"].append({"seq": int(m.group("seq")), "byte": m.group("byte").upper(),
                             "fe": int(m.group("fe")), "pe": int(m.group("pe"))})
        elif m := _RE_DONE.search(line):
            sid = m.group("id")
            sc = acct["scenarios"].setdefault(sid, _empty_scen(sid))
            sc["done"].append({"result": m.group("res"), "rest": m.group("rest").strip()})
        if m_all := _RE_ALL.search(line):
            acct["all_pass_line"] = int(m_all.group(1))
            acct["failures"] = int(m_all.group(2))

    for sid, sc in acct["scenarios"].items():
        done_pass = bool(sc["done"]) and all(d["result"] == "PASS" for d in sc["done"])
        acct["scenarios"][sid]["ok"] = done_pass
        acct["scenarios"][sid]["rx_bytes"] = [r["byte"] for r in sc["rx"]]
    acct["ok"] = acct["banner"] and acct["failures"] == 0 and all(
        sc["ok"] for sc in acct["scenarios"].values()
    ) and len(acct["scenarios"]) == len(SCENARIOS)
    return acct


def run_batch(policy: str | None = None, timeout: int = 240) -> dict[str, Any]:
    """跑一种口径的四路批次并解析落账。"""
    p = pol.normalize(policy) or pol.active_policy()
    env = os.environ.copy()
    env["SF_CLEAR_POLICY"] = p
    proc = subprocess.run(
        ["sh", str(ROOT / "scripts" / "run_midclear.sh")],
        cwd=str(ROOT), capture_output=True, text=True, timeout=timeout, env=env,
    )
    log_path = RUNS / f"midclear_{p}.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else (
        proc.stdout + "\n" + proc.stderr
    )
    acct = parse_log(log, p)
    acct["script_rc"] = proc.returncode
    acct["script_ok"] = proc.returncode == 0 and acct["ok"]
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"accounts_{p}.json").write_text(
        json.dumps(acct, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return acct


def load_accounts(policy: str | None = None) -> dict[str, Any] | None:
    p = pol.normalize(policy) or pol.active_policy()
    jp = RUNS / f"accounts_{p}.json"
    if jp.exists():
        return json.loads(jp.read_text(encoding="utf-8"))
    lp = RUNS / f"midclear_{p}.log"
    if lp.exists():
        return parse_log(lp.read_text(encoding="utf-8", errors="replace"), p)
    return None


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail}


def check_policy_accounts(acct: dict[str, Any]) -> list[dict[str, Any]]:
    """单口径内部的三页一致性与口径语义校验。"""
    p = acct.get("policy")
    checks: list[dict[str, Any]] = []
    checks.append(_check(
        f"{p} 批次仿真门禁 TB_PASS",
        acct.get("script_ok", acct.get("banner", False)),
        f"banner={acct.get('banner')} failures={acct.get('failures')} scenarios={len(acct.get('scenarios', {}))}",
    ))
    for meta in SCENARIOS:
        sid = meta["id"]
        sc = acct["scenarios"].get(sid)
        if sc is None:
            checks.append(_check(f"{sid} 夹具账目存在", False, "日志中缺少该场景"))
            continue
        rx = sc["rx_bytes"]
        if meta["role"] == "clean":
            want = meta["expect_both"]
            checks.append(_check(f"{sid} 全程无清线回路收字", rx == want,
                                 f"收字={rx} 期望={want}"))
        else:
            want = [meta["new"]] if p == pol.WIPE else [meta["old"]]
            checks.append(_check(
                f"{sid} 收字符合{p}口径", rx == want,
                f"收字={rx} 期望={want}（old={meta['old']} new={meta['new']}）",
            ))
            # 三页证据：脉冲/状态/沿拍齐全
            checks.append(_check(
                f"{sid} 起止格位留痕",
                len(sc["pulses"]) == 1 and len(sc["states"]) >= 1 and len(sc["beats"]) >= 11,
                f"pulses={len(sc['pulses'])} states={len(sc['states'])} beats={len(sc['beats'])}",
            ))
            after = sc["states"][-1] if sc["states"] else None
            if p == pol.WIPE:
                ok_state = after is not None and after["state"] == 0 and after["bit_idx"] == 0
                checks.append(_check(
                    f"{sid} 净空后退回空闲等起位", ok_state,
                    f"after_pulse={after}（应 state=0 bit_idx=0）",
                ))
            else:
                # 留位：除“止位窗内恰好收束”外，脉冲后 FSM 必须仍在成帧态且位序已推进
                pulse = sc["pulses"][0] if sc["pulses"] else None
                completed_at_stop = pulse and pulse["window_code"] == 30 and rx == [meta["old"]]
                ok_phase = completed_at_stop or (
                    after is not None and after["state"] in (2, 3, 4)
                )
                checks.append(_check(
                    f"{sid} 留位后位相位接续", ok_phase,
                    f"after_pulse={after} window={pulse['window_code'] if pulse else None}"
                    f"（止位窗收束属正常完成）",
                ))
    return checks


def check_swap(wipe: dict[str, Any], hold: dict[str, Any]) -> list[dict[str, Any]]:
    """换面后 M(half_frame_cut) 与 E(mid_clear_early) 收字集合整套对调。"""
    checks: list[dict[str, Any]] = []
    wm = wipe["scenarios"].get("half_frame_cut", {}).get("rx_bytes", [])
    we = wipe["scenarios"].get("mid_clear_early", {}).get("rx_bytes", [])
    hm = hold["scenarios"].get("half_frame_cut", {}).get("rx_bytes", [])
    he = hold["scenarios"].get("mid_clear_early", {}).get("rx_bytes", [])
    checks.append(_check("净空口径 M=半帧样本收新帧 3C", wm == ["3C"], f"wipe M={wm}"))
    checks.append(_check("净空口径 E=靠前样本收新帧 A5", we == ["A5"], f"wipe E={we}"))
    checks.append(_check("留位口径 M=半帧样本续旧帧 A5", hm == ["A5"], f"hold M={hm}"))
    checks.append(_check("留位口径 E=靠前样本续旧帧 3C", he == ["3C"], f"hold E={he}"))
    checks.append(_check(
        "换面后 M/E 收字集合整套对调",
        set(wm) == set(he) and set(we) == set(hm) and wm != hm,
        f"wipe: M={wm} E={we} ; hold: M={hm} E={he} -> M_wipe==E_hold 且 E_wipe==M_hold",
    ))
    wb = wipe["scenarios"].get("loop_multi_bytes", {}).get("rx_bytes")
    hb = hold["scenarios"].get("loop_multi_bytes", {}).get("rx_bytes")
    checks.append(_check("无清线完整回路两口径账目一致",
                         wb == ["A5", "3C", "00", "FF"] and hb == wb,
                         f"wipe clean={wb} hold clean={hb}"))
    return checks


def matrix() -> dict[str, Any]:
    """读取（不触发仿真）双口径账目矩阵；缺失则对应为 None。"""
    return {"wipe": load_accounts(pol.WIPE), "hold": load_accounts(pol.HOLD),
            "active": pol.active_policy()}


# ---------------- 页面表格装配（三页同口径） ----------------

def rx_table_rows(acct: dict[str, Any]) -> list[list[str]]:
    p = acct.get("policy", pol.active_policy())
    rows: list[list[str]] = []
    for meta in SCENARIOS:
        sc = acct["scenarios"].get(meta["id"])
        rx = " ".join(sc["rx_bytes"]) if sc else "（未跑）"
        if meta["role"] == "clean":
            verdict = "完整回路全收" if sc and sc["ok"] else "未过"
        else:
            want = meta["new"] if p == pol.WIPE else meta["old"]
            verdict = "口径对齐" if sc and sc["rx_bytes"] == [want] else "冲突"
        rows.append([meta["title"], meta.get("window") or "无脉冲",
                     pol.LABELS[p], rx, verdict])
    return rows


def edges_table_rows(acct: dict[str, Any]) -> list[list[str]]:
    p = acct.get("policy", pol.active_policy())
    rows: list[list[str]] = []
    for meta in SCENARIOS:
        sid = meta["id"]
        sc = acct["scenarios"].get(sid)
        if not sc:
            rows.append([meta["title"], "—", "—", "（未跑）"])
            continue
        if meta["role"] == "clean":
            first = sc["beats"][0] if sc["beats"] else None
            last = sc["beats"][-1] if sc["beats"] else None
            rows.append([meta["title"], "无清线脉冲",
                         f"起位@{first['beat'] if first else '?'} 拉低",
                         f"止位@{last['beat'] if last else '?'} 拉高收束，四字节完整"])
            continue
        pulse = sc["pulses"][0] if sc["pulses"] else None
        before = STATE_NAMES.get(pulse["state_before"], str(pulse["state_before"])) if pulse else "—"
        after = sc["states"][-1] if sc["states"] else None
        if p == pol.WIPE:
            flow = "清线即退回 S_IDLE(0)/位序0，空闲高后重新检测起位"
        else:
            if pulse and pulse["window_code"] == 30:
                flow = "相位不停，沿止位格正常收束旧帧后回空闲"
            else:
                flow = f"相位紧接脉冲前续推：{STATE_NAMES.get(after['state'], after['state'] if after else '?')}，bit_idx={after['bit_idx'] if after else '?'}"
        rows.append([meta["title"],
                     f"beat={meta['pulse_beat']}（{meta['window']}）",
                     f"脉冲前 {before} bit={pulse['bit_before'] if pulse else '?'}",
                     flow])
    return rows


def tx_table_rows(acct: dict[str, Any]) -> list[list[str]]:
    p = acct.get("policy", pol.active_policy())
    rows: list[list[str]] = []
    for meta in SCENARIOS:
        sc = acct["scenarios"].get(meta["id"])
        if not sc:
            rows.append([meta["title"], "（未跑）", "—", "—"])
            continue
        beats = sc["beats"]
        falls = sum(1 for b in beats if b["edge"] == "fall")
        rises = sum(1 for b in beats if b["edge"] == "rise")
        pulse_beats = [b["beat"] for b in beats if b["code"] in (50,) or (
            meta["role"] != "clean" and b["beat"] == meta["pulse_beat"])]
        tail = "；".join(f"{b['cell']}@{b['beat']}:{b['edge']}" for b in beats[-3:])
        align = "与口径一致" if sc["ok"] else "账目冲突"
        rows.append([meta["title"], f"{len(beats)} 拍（下降沿{falls}/上升沿{rises}）",
                      f"清线落点拍 {pulse_beats}" if pulse_beats else "无清线落点",
                      f"末三拍 {tail}｜{align}"])
    return rows


def summary_lines(acct: dict[str, Any]) -> list[str]:
    p = acct.get("policy", pol.active_policy())
    lines = [f"当前清线口径：{acct.get('label', pol.LABELS[p])}（冷启动默认从空闲等起位不变）"]
    for meta in SCENARIOS:
        sc = acct["scenarios"].get(meta["id"])
        rx = " ".join(sc["rx_bytes"]) if sc else "未跑"
        lines.append(f"· {meta['title']}：收字成列 [{rx}]")
    return lines
