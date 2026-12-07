#!/bin/bash
# 早上恢复：等待设备 → 必要时 DUML 开 ADB → 稳定版安装 → 准备"模拟图传"行测试
set -u
cd "$(dirname "$0")/../.." || exit 1
echo "== 1) 等待眼镜恢复（请先长按电源键关机再开机） =="
python3 tools/analog/post_reboot_recover.py --no-verify || exit 1
echo
echo "== 2) 准备原厂列表里的『模拟图传』行测试 =="
python3 tools/analog/prepare_row_test.py || exit 1
echo
echo "完成。现在戴上眼镜：状态 -> 上 -> 切换 -> 选择机型，看第 11 行『模拟图传』。"
