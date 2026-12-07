/*
 * mod_analog_ui — physical-button controls for the analog mode.
 *
 * Works together with the already-loaded overlay mod and the SDR daemon:
 *   long BACK (>=1.2 s), not in analog  -> enter analog: analog-on + analog-search,
 *                                          queue "source analog"/"lock"
 *   BACK, in analog                     -> leave analog: clear flags, queue
 *                                          "source digital" (DJI link restored)
 *   ENTER, in analog                    -> toggle search page: with
 *                                          /data/local/tmp/odji/analog-search present
 *                                          the daemon reports cvbs=1 while in analog
 *                                          mode, so the overlay shows the live
 *                                          spectrum/waterfall/channel page
 *   UP / DOWN, search page              -> step Raceband R1..R8 manually
 *                                          (set-mode analog band R ch N freq F)
 *
 * Log: /data/local/tmp/odji/analog-ui.log
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>

#include "../../api.h"

#define AU_DIR "/data/local/tmp/odji"
#define AU_LOG AU_DIR "/analog-ui.log"
#define AU_ON  AU_DIR "/analog-on"
#define AU_SEARCH AU_DIR "/analog-search"
#define AU_CMD AU_DIR "/analog.cmd"
#define AU_ST  AU_DIR "/analog.status"

static void au_log(const char *fmt, ...)
{
    FILE *f = fopen(AU_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int au_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static long au_now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int au_exists(const char *p) { return access(p, F_OK) == 0; }
static void au_touch(const char *p) { int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0666); if (fd >= 0) close(fd); }
static void au_rm(const char *p) { unlink(p); }

static void au_cmd(const char *s)
{
    int fd = open(AU_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, s, strlen(s)); close(fd); }
    au_log("cmd: %s", s);
}

static void au_enter_analog(void)
{
    au_touch(AU_ON);
    au_touch(AU_SEARCH);
    au_cmd("source analog\nlock\n");
    au_log("enter analog mode");
}

static void au_exit_analog(void)
{
    au_rm(AU_ON);
    au_rm(AU_SEARCH);
    au_cmd("source digital\n");
    au_log("exit analog mode (digital restored)");
}

static int au_read_freq(void)
{
    char b[512];
    int fd = open(AU_ST, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n <= 0) return 0;
    b[n] = 0;
    char *p = strstr(b, "freq_mhz=");
    return p ? atoi(p + 9) : 0;
}

static const int RACE[8] = {5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917};

static void au_step_channel(int dir)
{
    int cur = au_read_freq();
    int idx = 0, best = 1 << 30;
    for (int i = 0; i < 8; i++) {
        int d = cur > RACE[i] ? cur - RACE[i] : RACE[i] - cur;
        if (d < best) { best = d; idx = i; }
    }
    idx = (idx + dir + 8) % 8;
    char buf[96];
    snprintf(buf, sizeof buf, "set-mode analog band R ch %d freq %d\n", idx + 1, RACE[idx]);
    au_touch(AU_SEARCH);
    au_cmd(buf);
    au_log("channel step -> R%d %dMHz", idx + 1, RACE[idx]);
}

/* minimal evdev event */
struct au_ev { long sec, usec; unsigned short type, code; int value; };

static void *au_thread(void *arg)
{
    (void)arg;
    au_log("thread start pid=%d", (int)getpid());
    int fds[2] = { -1, -1 };
    const char *paths[2] = { "/dev/input/event0", "/dev/input/event3" };
    long back_down = 0;
    int back_used = 0;
    for (;;) {
        usleep(40000);
        for (int i = 0; i < 2; i++) {
            if (fds[i] < 0) { fds[i] = open(paths[i], O_RDONLY | O_NONBLOCK); if (fds[i] < 0) continue; }
            struct au_ev ev;
            while (read(fds[i], &ev, sizeof ev) == (ssize_t)sizeof ev) {
                if (ev.type != 1u) continue;
                int active = au_exists(AU_ON);
                if (ev.code == 158u || ev.code == 1u) {           /* BACK */
                    if (ev.value == 1) { back_down = au_now_ms(); back_used = 0; }
                    else {
                        long held = back_down ? au_now_ms() - back_down : 0;
                        back_down = 0;
                        if (active) {
                            au_exit_analog();
                            back_used = 1;
                        } else if (held >= 1200) {
                            au_enter_analog();
                        }
                    }
                } else if (active && ev.value == 1 && ev.code == 28u) {   /* ENTER */
                    if (au_exists(AU_SEARCH)) { au_rm(AU_SEARCH); au_log("search page OFF (snow)"); }
                    else { au_touch(AU_SEARCH); au_log("search page ON"); }
                } else if (active && ev.value == 1 && (ev.code == 103u || ev.code == 108u)) { /* UP/DOWN */
                    au_step_channel(ev.code == 108u ? +1 : -1);
                }
            }
        }
    }
    return NULL;
}

static pthread_t g_thr;
static int au_init(void)
{
    if (!au_is_ui()) return 0;
    au_log("init");
    if (pthread_create(&g_thr, NULL, au_thread, NULL) != 0) return -1;
    return 0;
}
static void au_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "analog-ui", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = au_init, .exit = au_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
