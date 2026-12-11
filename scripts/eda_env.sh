#!/bin/sh
# EDA 工具链环境引导（被各 run_*.sh 在 ROOT 解析后 source）。
# 两种来源自动适配：
#   1) Docker/系统安装：iverilog/yosys 已在 PATH，本片段什么都不改；
#   2) 本沙箱免 root 解包的 Debian 工具链 /tmp/eda/root（若存在）：
#      把其 bin 与多架构库目录前置，使 iverilog/vvp/yosys 及其 tcl 等依赖可被找到。
# 用 EDA_ROOT 可覆盖解包位置。目录不存在时严格跳过，不留副作用。

EDA_ROOT="${EDA_ROOT:-/tmp/eda/root}"

if [ -x "$EDA_ROOT/usr/bin/iverilog" ]; then
  PATH="$EDA_ROOT/usr/bin:$PATH"
  export PATH
fi

if [ -d "$EDA_ROOT/usr/lib/x86_64-linux-gnu" ]; then
  LD_LIBRARY_PATH="$EDA_ROOT/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export LD_LIBRARY_PATH
fi
