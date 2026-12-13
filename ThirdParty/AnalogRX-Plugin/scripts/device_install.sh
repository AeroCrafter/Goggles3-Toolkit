#!/system/bin/sh
# device_install.sh — runs ON the goggles (pushed by the G3 Analog Installer).
#
# 事实核对过的正确装法（第二台实测）：
#   1. 用 opkg 装官方 ipk 包（core → standard 组 → analog-video），不要直接拷文件树，
#      否则 visor 的安装记录（var/opkg/status、var/install/receipts）会不一致，
#      开机会卡在 gui-worker runtime-prepare。
#   2. opkg 装第一个包之前，必须先建好目录骨架（含 var/opkg/tmp），否则 opkg 直接失败。
#   3. /blackbox/system/visor/run 可能是挂载点，先 umount 再清。
#   4. 装完补两件事（ipk 里没有）：
#        - etc/boot-entry 与 etc/boot-permissive-pa（缺了报 no allowed boot-state candidate）
#        - var/state/enabled 标记必须 mode 000（shim 检查 st_mode==0）+ run/preload 计划
#   5. 写 /vendor 五个钩子（需要 permissive，由安装器在调用本脚本前切好）。
#
# 用法：sh device_install.sh [install|restore]   （默认 install = 只补缺失，restore = 清空重装）
set -u
PKG=/data/local/tmp/g3ai
R=/blackbox/system/visor
LOG=$PKG/install.log
: > "$LOG"
exec >> "$LOG" 2>&1
MODE=${1:-install}
echo "=== G3 analog installer mode=$MODE $(date) ==="

FP=$(getprop ro.build.version.incremental)
echo "incremental=$FP"
if [ "$FP" != "38460" ]; then
  echo "ABORT: build $FP is not 38460"
  echo "RESULT: FAILED"
  exit 2
fi

pkill -9 pluginloaderd 2>/dev/null
pkill -9 pluginloader-bulk 2>/dev/null
pkill -9 pluginloader-log-tcp 2>/dev/null
sleep 1

# ---- 1. skeleton / wipe ----------------------------------------------------
if [ "$MODE" = "restore" ]; then
  for i in 1 2 3; do
    umount "$R/run" 2>/dev/null
    umount -l "$R/run" 2>/dev/null
    [ -d "$R/run" ] || break
    rm -rf "$R/run" 2>/dev/null || break
    sleep 1
  done
  rm -rf "$R"
  echo "runtime wiped"
fi
mkdir -p "$R"/bin "$R"/sbin "$R"/libexec "$R"/lib "$R"/etc "$R"/etc/keys "$R"/share "$R"/include \
         "$R"/run \
         "$R"/var/log "$R"/var/state/enabled "$R"/var/recovery \
         "$R"/var/opkg/info "$R"/var/opkg/lists "$R"/var/opkg/cache "$R"/var/opkg/tmp \
         "$R"/var/install/inbox "$R"/var/install/processing "$R"/var/install/archive \
         "$R"/var/install/quarantine "$R"/var/install/receipts "$R"/var/security "$R"/var/originals
chmod 0755 "$R" "$R"/bin "$R"/sbin "$R"/libexec "$R"/lib "$R"/etc
chmod 0700 "$R"/etc/keys "$R"/var/install "$R"/var/install/inbox "$R"/var/install/processing \
           "$R"/var/install/archive "$R"/var/install/quarantine "$R"/run
echo "skeleton ready"

# ---- 2. opkg packages ------------------------------------------------------
OPKG="$PKG/opkg"
CONF="$PKG/opkg.conf"
chmod 755 "$OPKG"

echo "--- core"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite "$PKG/ipk/pluginloader-core_0.3.239_aarch64.ipk"
echo "core rc=$?"

echo "--- standard set"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite \
  "$PKG/ipk/pluginloader-bulk_0.2.22_aarch64.ipk" \
  "$PKG/ipk/pluginloader-goggles-ui_0.3.192_aarch64.ipk" \
  "$PKG/ipk/pluginloader-log-tcp_0.1.11_aarch64.ipk" \
  "$PKG/ipk/pluginloader-standard_0.3.239_aarch64.ipk"
echo "standard rc=$?"

echo "--- analog-video"
"$OPKG" -f "$CONF" install --force-reinstall --force-overwrite "$PKG/ipk/pluginloader-analog-video_0.3.119_aarch64.ipk"
echo "analog rc=$?"

# ---- 3. originals + boot config (ipk 不提供) --------------------------------
mkdir -p "$R/var/originals"
cp -a "$PKG/originals/dji_glasses" "$PKG/originals/dji_upgrade" "$R/var/originals/" 2>/dev/null
echo "originals restored"

printf 'gui-v1\n' > "$R/etc/boot-entry"
printf 'scan:0x17B0000:65536\nallow:29020,35808,38460\n' > "$R/etc/boot-permissive-pa"
chmod 600 "$R/etc/boot-entry" "$R/etc/boot-permissive-pa"
echo "boot config written"

# ---- 4. enable markers (mode 000) + preload plans ---------------------------
mkdir -p "$R/var/state/enabled"
for p in goggles-ui analog-video bulk log-tcp; do : > "$R/var/state/enabled/$p"; done
chmod 000 "$R"/var/state/enabled/goggles-ui "$R"/var/state/enabled/analog-video \
          "$R"/var/state/enabled/bulk "$R"/var/state/enabled/log-tcp
mkdir -p "$R/run/preload"
printf '%s\n%s\n' \
  "$R/lib/core/components/goggles-ui/libgoggles_ui.so" \
  "$R/lib/plugins/analog-video/libanalog_video.so" > "$R/run/preload/dji-glasses.list"
printf 'bulk\nlog-tcp\n' > "$R/run/preload/modules.list"
chmod 600 "$R/run/preload/dji-glasses.list" "$R/run/preload/modules.list"
echo "markers + plans written"

# ---- 5. /vendor hooks ------------------------------------------------------
B=/data/local/tmp/g3ai/default.prop.stock
[ -f /vendor/default.prop ] && cp -f /vendor/default.prop "$B" 2>/dev/null && echo "backed up /vendor/default.prop"

mount -o remount,rw /vendor; echo "remount rw rc=$?"
put() {
  SRC_F=$1; DST=$2; TMP="$DST.g3new"
  cat "$SRC_F" > "$TMP" || { echo "FAIL write $DST"; return 1; }
  chmod 644 "$TMP"; chown root:root "$TMP"
  chcon u:object_r:vendor_file:s0 "$TMP" 2>/dev/null
  sync
  mv -f "$TMP" "$DST" || { echo "FAIL rename $DST"; return 1; }
  echo "wrote $DST"
}
FAIL=0
put "$PKG/vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so" \
    "/vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so" || FAIL=1
put "$PKG/vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so" \
    "/vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so" || FAIL=1
put "$PKG/vendor/lib64/visor-gui.json" "/vendor/lib64/visor-gui.json" || FAIL=1
put "$PKG/vendor/lib64/visor-default.prop.stock" "/vendor/lib64/visor-default.prop.stock" || FAIL=1
put "$PKG/vendor/default.prop" "/vendor/default.prop" || FAIL=1
sync
echo "write fail flag=$FAIL"

VFAIL=0
verify() {
  EXP=$1; P=$2
  GOT=$(sha256sum "$P" 2>/dev/null | cut -d' ' -f1)
  if [ "$GOT" = "$EXP" ]; then echo "VERIFY OK   $P"; else echo "VERIFY FAIL $P"; VFAIL=1; fi
}
verify acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41 /vendor/default.prop
verify 4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015 /vendor/lib64/visor-default.prop.stock
verify a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff /vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so
verify 1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739 /vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so
verify a5176ce913149a5a627894f32eb5d44b5217e10fa2b8a7ea827d9de44b71c0f6 /vendor/lib64/visor-gui.json
grep -q 'ro.boot.json=/vendor/lib64/visor-gui.json' /vendor/default.prop \
  && echo "VERIFY OK   ro.boot.json" || { echo "VERIFY FAIL ro.boot.json"; VFAIL=1; }

sync
mount -o remount,ro /vendor 2>/dev/null; echo "remount ro rc=$?"

echo "--- inventory"
ls -la "$R/var/state/enabled"
ls -l "$R/lib/plugins/analog-video" 2>/dev/null
echo "=== done $(date) ==="
if [ "$VFAIL" = "0" ] && [ "$FAIL" = "0" ]; then echo "RESULT: OK"; else echo "RESULT: FAILED"; fi
