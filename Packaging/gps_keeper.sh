#!/system/bin/sh
# Keep the Unisoc GNSS power gate closed so dji_sys cannot obtain a fix.
# Reversible: kill this process and write 1 to gnss_power_enable.
S=/sys/devices/virtual/misc/gnss_common_ctl
while [ -e "$S/gnss_power_enable" ]; do
  echo 0 > "$S/gnss_power_enable" 2>/dev/null
  sleep 0.2
done
