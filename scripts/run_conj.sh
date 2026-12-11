#!/bin/sh
# 通关并卷联调链：波形回路门 -> 综合晾单门 -> 邻线禁串 -> 旁路钩接入
# -> 当前清线口径四路批次 -> 总验收（当前口径账目 + 双口径对调矩阵 + 邻线探针）。
# 口径由 data/runs/clear_policy 或 SF_CLEAR_POLICY 决定，整条链不得中途换面。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

"$ROOT/scripts/run_sim.sh"
"$ROOT/scripts/run_synth.sh"
"$ROOT/scripts/run_neighbor.sh"
"$ROOT/scripts/run_hooks.sh"
"$ROOT/scripts/run_midclear.sh"

SF_CLEAR_POLICY="${SF_CLEAR_POLICY:-}" ACCEPT_ACTIVE=1 "$ROOT/scripts/run_acceptance.sh"

{
  echo "CONJ_PASS"
  echo "conj finished at $(date '+%Y-%m-%d %H:%M:%S')"
} | tee "$OUT/conj.log"
