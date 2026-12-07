#!/system/bin/sh
# odji_inject.sh — run the ODJI-modded dji_glasses UI in a respawn loop.
#
# Push to /data/local/tmp/odji_inject.sh on the goggles and run:
#   setsid sh /data/local/tmp/odji_inject.sh </dev/null >/dev/null 2>&1 &
#
# Requires: SELinux permissive (tools/device/selinux_permissive.py), payload in
# /data/local/tmp/odji (libodji_loader.so + mod_display_hook.so at top level +
# mods/ WITHOUT mod_display_hook.so, so the loader does not load it twice).  This is our own equivalent
# of the natartos inject loop: the init service is stopped and the stock UI
# binary is started by us with LD_PRELOAD, so the mods run inside a normally
# initialised UI process.
MAX_CRASHES=5
WINDOW_SEC=120
DIR=/data/local/tmp/odji
LOG=$DIR/odji_inject.log
PIDFILE=$DIR/odji_inject.pid

log() { echo "$(date '+%H:%M:%S') $1" >> "$LOG"; }

if [ -f "$PIDFILE" ]; then
    OLD=$(cat "$PIDFILE" 2>/dev/null)
    [ -n "$OLD" ] && kill -9 "$OLD" 2>/dev/null
    sleep 1
fi
echo $$ > "$PIDFILE"

rm -f "$DIR/analog-on" "$DIR/overlay-on" "$DIR/sdr-view-off"
stop dji_glasses 2>/dev/null
setprop dji.glasses_service 0 2>/dev/null
sleep 1
P=$(pidof dji_glasses)
[ -n "$P" ] && kill -9 "$P" 2>/dev/null
sleep 1

PRELOAD=""
for so in "$DIR"/libodji_loader.so "$DIR"/mod_display_hook.so; do
    [ -f "$so" ] && PRELOAD="${PRELOAD:+$PRELOAD }$so"
done
[ -z "$PRELOAD" ] && { log "no payload in $DIR"; exit 1; }

crashes=0
since=$(date +%s)
while true; do
    rm -f "$DIR/fb_stop" "$DIR/restart-request"
    log "starting dji_glasses with LD_PRELOAD=$PRELOAD"
    ODJI_MODS_DIR="$DIR/mods" LD_PRELOAD="$PRELOAD" /system/bin/dji_glasses -g -f
    code=$?
    log "dji_glasses exited code=$code"
    now=$(date +%s)
    if [ $((now - since)) -ge $WINDOW_SEC ]; then
        crashes=0
        since=$now
    fi
    crashes=$((crashes + 1))
    if [ "$crashes" -ge $MAX_CRASHES ]; then
        log "giving up after $crashes crashes -> restoring stock UI"
        stop dji_glasses 2>/dev/null
        sleep 1
        setprop dji.glasses_service 1
        break
    fi
    sleep 2
done
rm -f "$PIDFILE"
