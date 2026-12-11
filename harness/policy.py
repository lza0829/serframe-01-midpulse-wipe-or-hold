"""清线口径的唯一裁决入口。

口径两面：
  wipe = mid_wipe 净空重开（脉冲后退回空闲、清空半帧、重等新起位）
  hold = mid_hold 留位续采（位相位与半帧进度紧接脉冲前继续）

选择优先级：环境变量 SF_CLEAR_POLICY（兼容 CLEAR_POLICY/POLICY）
> data/runs/clear_policy 持久选择（页面切换或 scripts/set_clear_policy.sh 写入）
> 出厂默认 wipe。

冷启动重跑时所有脚本与页面都经本模块取同一口径，不会因进程重启而改换。
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_FILE = ROOT / "data" / "runs" / "clear_policy"

WIPE = "wipe"
HOLD = "hold"

ALIASES = {
    "wipe": WIPE,
    "mid_wipe": WIPE,
    "netclear": WIPE,
    "clear": WIPE,
    "reset": WIPE,
    "0": WIPE,
    "净空重开": WIPE,
    "净线": WIPE,
    "中途脉冲净线": WIPE,
    "空列重开": WIPE,
    "hold": HOLD,
    "mid_hold": HOLD,
    "continue": HOLD,
    "keep": HOLD,
    "1": HOLD,
    "留位续采": HOLD,
    "留位": HOLD,
    "中途脉冲留位": HOLD,
    "半帧接续": HOLD,
}

LABELS = {
    WIPE: "mid_wipe 净空重开",
    HOLD: "mid_hold 留位续采",
}

ENV_KEYS = ("SF_CLEAR_POLICY", "CLEAR_POLICY", "SF_POLICY", "POLICY")


def normalize(token: str | None) -> str | None:
    if token is None:
        return None
    key = str(token).strip().lower()
    if not key:
        return None
    if key in ALIASES:
        return ALIASES[key]
    # 中文别名不走 lower 后的表（lower 对中文无影响，但保留原串再查一次）
    return ALIASES.get(str(token).strip())


def active_policy() -> str:
    """返回当前生效口径 wipe/hold。"""
    for key in ENV_KEYS:
        val = os.environ.get(key)
        pol = normalize(val)
        if pol:
            return pol
    if POLICY_FILE.exists():
        pol = normalize(POLICY_FILE.read_text(encoding="utf-8").strip())
        if pol:
            return pol
    return WIPE


def set_policy(policy: str) -> str:
    """持久化口径选择（页面切换/脚本调用），返回规范化后的 token。"""
    pol = normalize(policy)
    if pol not in (WIPE, HOLD):
        raise ValueError(f"unknown clear policy: {policy!r}")
    POLICY_FILE.parent.mkdir(parents=True, exist_ok=True)
    POLICY_FILE.write_text(pol + "\n", encoding="utf-8")
    return pol


def policy_label(policy: str | None = None) -> str:
    return LABELS.get(policy or active_policy(), LABELS[WIPE])


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        print(set_policy(sys.argv[1]))
    else:
        print(active_policy())
