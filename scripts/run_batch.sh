#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
"$ROOT/scripts/run_sim.sh"
"$ROOT/scripts/run_parity.sh"
"$ROOT/scripts/run_baud.sh"
# 中途清线四路批次按当前持久口径跑一遍（wipe/hold 由 data/runs/clear_policy 决定）
"$ROOT/scripts/run_midclear.sh"
echo "BATCH_PASS" | tee "$ROOT/data/runs/batch.log"
