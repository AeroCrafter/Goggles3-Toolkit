#!/system/bin/sh
# analog_autoshow.sh — keep the analog channel search alive while no VTX is found.
#
#  * while the daemon reports no CVBS lock, queue "source analog" (47-channel
#    scan + lock) every RESCAN_EVERY seconds, so a VTX switched on later is
#    found automatically;
#  * it never opens/closes analog mode itself: entering analog view is the
#    user's choice (ANALOG row in the stock list, or long BACK) and leaving it
#    (BACK) queues "source digital" on the overlay side.
#
# Log: /data/local/tmp/odji/autoshow.log
ODJI=/data/local/tmp/odji
LOG=$ODJI/autoshow.log
CMD=$ODJI/analog.cmd
ST=$ODJI/analog.status
RESCAN_EVERY=60
last_rescan=0
last_state=

log() { echo "$(date '+%H:%M:%S') $1" >> "$LOG"; }
log "autoshow start"
while true; do
    sleep 1
    now=$(date +%s)
    cvbs=$(grep '^cvbs=' "$ST" 2>/dev/null | head -1 | cut -d= -f2)
    if [ "$cvbs" = "1" ]; then
        [ "$last_state" != "1" ] && { log "cvbs locked (VTX present)"; last_state=1; }
        last_rescan=$now       # don't rescan while a VTX is locked
        continue
    fi
    [ "$last_state" != "0" ] && { log "no cvbs lock -> keep searching"; last_state=0; }
    if [ $((now - last_rescan)) -ge $RESCAN_EVERY ]; then
        echo "source analog" >> "$CMD"
        last_rescan=$now
        log "queued rescan"
    fi
done
