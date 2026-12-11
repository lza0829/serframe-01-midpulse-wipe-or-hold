#!/bin/sh
# 中途清线四路现象批次：按当前清线口径跑 tb_mid_clear，并落 SFACCT 账目日志。
# 口径来源优先级：SF_CLEAR_POLICY 环境变量 > data/runs/clear_policy 持久选择 > wipe(净空重开)。
# 取值兼容：wipe / mid_wipe / 净空重开 / 净线 / 0 ；hold / mid_hold / 留位续采 / 留位 / 1。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"

POL="${SF_CLEAR_POLICY:-}"
if [ -z "$POL" ] && [ -f "$OUT/clear_policy" ]; then
  POL="$(tr -d '[:space:]' < "$OUT/clear_policy")"
fi
[ -z "$POL" ] && POL="wipe"

case "$POL" in
  hold|mid_hold|HOLD|MID_HOLD|1|留位续采|留位)
    HOLD_ARG=1; TOKEN=hold; LABEL="mid_hold 留位续采" ;;
  wipe|mid_wipe|WIPE|MID_WIPE|0|净空重开|净线|"")
    HOLD_ARG=0; TOKEN=wipe; LABEL="mid_wipe 净空重开" ;;
  *)
    echo "MIDCLEAR_FATAL unknown SF_CLEAR_POLICY=$POL" >&2
    exit 2 ;;
esac

LOG="$OUT/midclear_${TOKEN}.log"
echo "MIDCLEAR_POLICY token=$TOKEN hold=$HOLD_ARG label=$LABEL"
iverilog -g2012 -I rtl -o "$OUT/midclear_${TOKEN}.vvp" \
  rtl/baud_gen.v rtl/uart_rx.v rtl/mid_pulse.v tb/tb_mid_clear.v
vvp "$OUT/midclear_${TOKEN}.vvp" +CLEAR_HOLD="$HOLD_ARG" 2>&1 | tee "$LOG"
grep -q "TB_PASS mid_clear policy_hold=${HOLD_ARG}" "$LOG"
echo "MIDCLEAR_PASS $TOKEN" | tee -a "$LOG"
