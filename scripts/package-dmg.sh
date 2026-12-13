#!/bin/bash
# package-dmg.sh — wrap "Analog RX Installer.app" into a DMG for the website download.
#
# Output: dist/AnalogRX-Installer-macOS-arm64.dmg
# The file is meant to be copied into the personal site's assets/downloads/ and must
# stay under Cloudflare Workers' per-asset limit (25 MiB) for direct hosting.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

app="$root/dist/Analog RX Installer.app"
if [[ ! -d "$app" ]]; then
    echo "building installer app first…"
    bash scripts/build-installer-app.sh >/dev/null
fi

version="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$app/Contents/Info.plist")"
dmg="$root/dist/AnalogRX-Installer-macOS-arm64.dmg"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

cp -R "$app" "$stage/"
cat > "$stage/安装说明.txt" <<'TXT'
Analog RX Installer (macOS)
===========================

用途
  在 Mac 上给 DJI Goggles 3 安装 / 控制 / 恢复 Analog RX 插件（5.8G 模拟图传）。

系统要求
  - macOS 14 或更新版本（Apple Silicon）
  - DJI Goggles 3，固件 01.00.1600（build 38460）
  - 一根能传数据的 USB 线；安装前把 DJI Assistant 2 完全退出

第一次打开
  ad-hoc 签名（未做 Apple 公证）。如果系统提示"无法打开"，请：
    1) 在 Finder 里右键 App → 打开 → 再点"打开"；或
    2) 终端执行：xattr -dr com.apple.quarantine "/Applications/Analog RX Installer.app"

使用
  1. 眼镜开机，USB 连接 Mac
  2. 打开 App → 点"安装插件"（会临时切 SELinux permissive、写 /blackbox 与 /vendor，
     并重启眼镜一次；电量建议 > 20%）
  3. 装好后用"切到模拟 / 切回原生"切换画面；频点默认 5865 MHz
  4. 想回退：先试"恢复原厂（卸钩子）"；要彻底卸载用"彻底恢复原厂"

注意
  这是持久安装（写 /vendor 开机钩子）。只支持 fw 01.00.1600；其他固件会拒绝安装。
  与 Goggles3 Toolkit 里的自研易失注入互斥——装插件前确保没有在跑自研模拟接收。
  使用风险自负：请先在空地上测试，不要在人群上方飞行。

by Derek · https://aerocrafter.me/projects/analogrx.html
TXT

if ! hdiutil create -volname "Analog RX Installer" -srcfolder "$stage" -ov -format UDZO "$dmg" >/dev/null; then
    echo "error: hdiutil failed" >&2
    exit 1
fi

size="$(stat -f%z "$dmg")"
printf 'dmg: %s\nversion: %s\nsize: %.1f MiB\n' "$dmg" "$version" "$(echo "$size / 1048576" | bc -l)"
if (( size > 26214400 )); then
    echo "warning: larger than Cloudflare Workers' 25 MiB per-asset limit; host elsewhere." >&2
fi
