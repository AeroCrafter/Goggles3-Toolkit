#!/system/bin/sh
# odji_rf_stop.sh — stop the SDR daemon *gracefully*, without killing the
# Sparrow2 AP hook (a hard kill leaves usb0bulk10 in EPROTO and needs a full
# bringup again).
#
#  1. ask the daemon to hand RF back to the stock digital link ("source digital"),
#  2. wait for it to flush,
#  3. stop the autoshow watcher, close analog mode,
#  4. only then TERM the daemon.
ODJI=/data/local/tmp/odji
CMD=$ODJI/analog.cmd
LOG=$ODJI/rf-stop.log

log() { echo "$(date '+%H:%M:%S') $1" >> "$LOG"; }

log "stop requested"
pkill -f analog_autoshow.sh 2>/dev/null
rm -f $ODJI/analog-on
echo "source digital" >> "$CMD"
log "queued source digital"
sleep 2
DPID=$(pidof s2_sdr_daemon)
if [ -n "$DPID" ]; then
    kill -TERM "$DPID" 2>/dev/null
    sleep 1
    DPID=$(pidof s2_sdr_daemon)
    [ -n "$DPID" ] && { kill -9 "$DPID" 2>/dev/null; log "force-killed daemon"; }
    log "daemon stopped"
else
    log "daemon was not running"
fi
# If the bulk channel is left in EPROTO anyway, a bringup is needed; tell the caller.
/data/local/tmp/s2_usb3_ctl ping >/dev/null 2>&1 && log "die hook still alive" || log "die hook needs re-bringup"
