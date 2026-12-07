#!/bin/bash
# 一键刷模拟图传（G3 内嵌 Sparrow2 接收 + 原厂界面显示）
# 双击运行：自动等待眼镜、开 ADB、permissive、Sparrow2 bringup、SDR daemon、
# 注入显示/静音/ANALOG 行插件，并启动看门狗（UI 重启后自动恢复插件）。
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
echo "=============================================="
echo "   DJI Goggles 3 - 模拟图传一键安装（自研版）"
echo "=============================================="
python3 tools/analog/post_reboot_recover.py "$@"
rc=$?
if [ $rc -eq 0 ] || [ $rc -eq 3 ]; then
  # keep mods alive across stock-UI restarts
  if ! pgrep -f odji_ui_watchdog.py >/dev/null 2>&1; then
    nohup python3 tools/device/odji_ui_watchdog.py >/tmp/odji_watchdog.out 2>&1 &
    echo "看门狗已启动（UI 重启后 20 秒内自动恢复插件）"
  fi
fi
echo
if [ $rc -eq 0 ]; then
  echo "✅ 完成！眼镜操作："
  echo "   长按 BACK 1.2 秒 = 进入模拟（无信号=搜索页/雪花）"
  echo "   ENTER 短按 = 搜索页 <-> 雪花"
  echo "   UP / DOWN  = 换 Raceband 频道"
  echo "   短按 BACK  = 退出，并自动恢复 DJI 数字射频"
  echo "   按键提示音已静音；UI 重启后看门狗会自动恢复。"
elif [ $rc -eq 3 ]; then
  echo "⚠️  眼镜 adb 处于 offline：请长按电源键关机再开机，然后重新双击本文件。"
else
  echo "❌ 安装未完成（错误码 $rc），把上面的日志发给我。"
fi
echo
read -n 1 -r -s -p "按任意键关闭窗口…"
echo
