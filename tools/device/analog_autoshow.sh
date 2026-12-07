#!/system/bin/sh
# analog_autoshow.sh — keep the analog picture in sync with the RF state.
#
# Runs on the goggles next to s2_sdr_daemon:
#   * when the daemon reports CVBS lock (cvbs=1, lock=1), open
#     /data/local/tmp/odji/analog-on so mod_analog_overlay paints the live
#     picture full screen;
#   * when there is no CVBS lock for a while, periodically queue
#     "source analog" (i.e. a 47-channel scan + lock) so a VTX that is switched
#     on later is found automatically;
#   * when the lock is lost for several seconds, close analog-on (stock UI
#     comes back on the next input/repaint).
#
# Log: /data/local/tmp/odji/autoshow.log
ODJI=/data/local/tmp/odji
LOG=$ODJI/autoshow.log
CMD=$ODJI/analog.cmd
ON=$ODJI/analog-on
ST=$ODJI/analog.status
RESCAN_EVERY=60     # seconds between rescans while no lock
lost=0
last_rescan=0
cvbs_streak=0
off_streak=0

log() { echo "$(date '+%H:%M:%S') $1" >> "$LOG"; }

log "autoshow start"
while true; do
    sleep 1
    [ -f "$ST" ] || continue
    cvbs=$(grep '^cvbs=' "$ST" 2>/dev/null | head -1 | cut -d= -f2)
    lock=$(grep '^lock=' "$ST" 2>/dev/null | head -1 | cut -d= -f2)
    mode=$(grep '^mode=' "$ST" 2>/dev/null | head -1 | cut -d= -f2)
    now=$(date +%s)
    if [ "$cvbs" = "1" ] && [ "$lock" = "1" ]; then
        cvbs_streak=$((cvbs_streak + 1))
        off_streak=0
        lost=0
        # the demod flag can flicker on noise: require a sustained lock
        if [ $cvbs_streak -ge 3 ] && [ ! -f "$ON" ]; then
            : > "$ON"
            log "cvbs locked (${cvbs_streak}s) -> analog-on"
        fi
    else
        cvbs_streak=0
        off_streak=$((off_streak + 1))
        if [ -f "$ON" ] && [ $off_streak -ge 6 ]; then
            rm -f "$ON"
            log "cvbs lost (${off_streak}s) -> analog-off"
        fi
        lost=$((lost + 1))
        if [ $lost -ge 6 ] && [ $((now - last_rescan)) -ge $RESCAN_EVERY ]; then
            echo "source analog" >> "$CMD"
            last_rescan=$now
            lost=0
            log "no lock for 6s -> queued rescan"
        fi
    fi
done
