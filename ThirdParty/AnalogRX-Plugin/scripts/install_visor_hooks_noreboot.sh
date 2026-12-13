#!/system/bin/sh
# install_visor_hooks_noreboot.sh
# Writes the five Visor /vendor boot hooks from the vendor's own staged tree.
# Requires SELinux permissive (devmem switch) -- it does NOT do the reboot.
SRC=/data/local/tmp/maxg3-hooks
LOG=/data/local/tmp/maxg3-hooks/install2.log
: > "$LOG"
exec >> "$LOG" 2>&1
echo "=== hook install start $(date) ==="

FP=$(getprop ro.build.version.incremental)
echo "incremental=$FP"
[ "$FP" = "38460" ] || { echo "ABORT: unexpected build"; exit 2; }

echo "mode=$(getenforce 2>&1)"
mount -o remount,rw /vendor; echo "remount rw rc=$?"

put() {
  SRC_F=$1; DST=$2; MODE=$3
  TMP="$DST.visor.new"
  cat "$SRC_F" > "$TMP" || { echo "FAIL write $DST"; return 1; }
  chmod "$MODE" "$TMP"
  chown root:root "$TMP"
  chcon u:object_r:vendor_file:s0 "$TMP" 2>/dev/null
  sync
  mv -f "$TMP" "$DST" || { echo "FAIL rename $DST"; return 1; }
  echo "wrote $DST"
}

FAIL=0
put "$SRC/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so" /vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so 644 || FAIL=1
put "$SRC/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so" /vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so 644 || FAIL=1
put "$SRC/lib64/visor-gui.json" /vendor/lib64/visor-gui.json 644 || FAIL=1
put "$SRC/lib64/visor-default.prop.stock" /vendor/lib64/visor-default.prop.stock 644 || FAIL=1
# default.prop last: it is the boot-critical one
put "$SRC/default.prop" /vendor/default.prop 644 || FAIL=1
sync
echo "write fail flag=$FAIL"

echo "=== verify ==="
VFAIL=0
verify_one() {
  EXP=$1; P=$2
  GOT=$(sha256sum "$P" 2>/dev/null | cut -d' ' -f1)
  if [ "$GOT" = "$EXP" ]; then echo "VERIFY OK   $P"; else echo "VERIFY FAIL $P got=$GOT"; VFAIL=1; fi
}
verify_one acfbe3724f1c4318032eb5e7da6e353b8641f4708c5c2d609e97e535cb399c41 /vendor/default.prop
verify_one 4f9f2793e3c317ef3cc9b51deb253576e29837a7b02031f54449cc9c2fb9a015 /vendor/lib64/visor-default.prop.stock
verify_one a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff /vendor/lib64/libvisor-boot-prep-a7aee21c053a0c610447994f01e41b4df26d4645d0c3813be4710c10505649ff.so
verify_one 1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739 /vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so
verify_one a5176ce913149a5a627894f32eb5d44b5217e10fa2b8a7ea827d9de44b71c0f6 /vendor/lib64/visor-gui.json
grep -q 'ro.boot.json=/vendor/lib64/visor-gui.json' /vendor/default.prop && echo "VERIFY OK   ro.boot.json" || { echo "VERIFY FAIL ro.boot.json"; VFAIL=1; }
echo "=== labels ==="
ls -Z /vendor/default.prop /vendor/lib64/visor-gui.json /vendor/lib64/libvisor-gui-boot-1c163e6984ad1b503e17bf139c79009425e6122c75db90a0ff3eff43f1466739.so 2>&1
echo "verify fail flag=$VFAIL"
sync
mount -o remount,ro /vendor; echo "remount ro rc=$?"
grep -a ' /vendor ' /proc/mounts
echo "=== done $(date) ==="
if [ "$VFAIL" = "0" ] && [ "$FAIL" = "0" ]; then echo "RESULT: OK"; else echo "RESULT: FAILED"; fi
