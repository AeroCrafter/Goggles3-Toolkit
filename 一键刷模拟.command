#!/bin/bash
# 一键刷模拟图传（G3 内嵌 Sparrow2 接收 + 原厂界面显示）
# 双击运行：自动等待眼镜、开 ADB、permissive、Sparrow2 bringup、SDR daemon、
# 注入显示 mod，并做一次显示验证。全程不需要操作眼镜（除非它处于 adb offline）。
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
echo "=============================================="
echo "   DJI Goggles 3 - 模拟图传一键安装"
echo "=============================================="
python3 tools/analog/post_reboot_recover.py "$@"
rc=$?
echo
if [ $rc -eq 0 ]; then
  echo "✅ 完成：在眼镜上 状态 → 切换 → 选择机型 → ANALOG 进入模拟画面；"
  echo "   没有 VTX 时是雪花屏；按 BACK 退出并回到 DJI 数字模式。"
elif [ $rc -eq 3 ]; then
  echo "⚠️  眼镜 adb 处于 offline 状态：请长按电源键关机再开机，然后重新双击本文件。"
else
  echo "❌ 安装未完成（错误码 $rc），把上面的日志发给我。"
fi
echo
read -n 1 -r -s -p "按任意键关闭窗口…"
echo
