#!/system/bin/sh
# rollback_visor_hooks.sh — undo the Visor /vendor hooks (SELinux permissive switch + restore).
# Use only if a boot goes wrong. Stock default.prop is kept at /data/local/tmp/default.prop.stock
LOG=/data/local/tmp/rollback_visor_hooks.log
: > "$LOG"
exec >> "$LOG" 2>&1
echo "=== rollback start $(date) ==="
busybox devmem 0x17b6649 8 0x00
sleep 1
echo "mode=$(getenforce 2>&1)"
mount -o remount,rw /vendor; echo "remount rc=$?"
cp -f /data/local/tmp/default.prop.stock /vendor/default.prop.new && chmod 644 /vendor/default.prop.new && chcon u:object_r:vendor_file:s0 /vendor/default.prop.new && sync && mv -f /vendor/default.prop.new /vendor/default.prop && echo "restored default.prop"
rm -f /vendor/lib64/visor-gui.json /vendor/lib64/libvisor-boot-prep-*.so /vendor/lib64/libvisor-gui-boot-*.so /vendor/lib64/visor-default.prop.stock /vendor/lib64/*.visor.new
sync
sha256sum /vendor/default.prop
ls -la /vendor/lib64 | grep -i visor
mount -o remount,ro /vendor; echo "ro rc=$?"
busybox devmem 0x17b6649 8 0x01
sleep 1
echo "mode_after=$(getenforce 2>&1)"
echo "=== done $(date) ==="
