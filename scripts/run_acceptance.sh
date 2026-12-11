#!/bin/sh
# 串帧交付总验收：双门 + 钩子 + 邻线 + 双口径矩阵对调。
# 全量（重跑所有仿真与综合）：bash scripts/run_acceptance.sh
# 联调快验（核既有日志 + 当前口径）：ACCEPT_ACTIVE=1 bash scripts/run_acceptance.sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"

if [ "${ACCEPT_ACTIVE:-0}" = "1" ]; then
  python3 -m harness.acceptance --active
else
  python3 -m harness.acceptance
fi
echo "ACCEPTANCE_PASS"
