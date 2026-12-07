/* mod_keylog2 — log raw evdev events from the goggles' physical buttons.
 * Read-only; exists so the host can learn the real key codes of the 5D
 * joystick / BACK / touchpad.  Log: /data/local/tmp/odji/keylog2.log */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include "../../api.h"

#define KL_LOG "/data/local/tmp/odji/keylog2.log"

static void kl_log(const char *fmt, ...)
{
    FILE *f = fopen(KL_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int kl_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

struct kl_ev { long sec, usec; unsigned short type, code; int value; };

static void *kl_thread(void *arg)
{
    (void)arg;
    int fds[4] = {-1, -1, -1, -1};
    const char *paths[4] = {"/dev/input/event0", "/dev/input/event1", "/dev/input/event2", "/dev/input/event3"};
    kl_log("thread start pid=%d", (int)getpid());
    for (;;) {
        usleep(30000);
        for (int i = 0; i < 4; i++) {
            if (fds[i] < 0) { fds[i] = open(paths[i], O_RDONLY | O_NONBLOCK); if (fds[i] < 0) continue; }
            struct kl_ev ev;
            while (read(fds[i], &ev, sizeof ev) == (ssize_t)sizeof ev) {
                if (ev.type == 1u)                     /* EV_KEY */
                    kl_log("event%d KEY %d %d", i, ev.code, ev.value);
                else if (ev.type == 3u)                /* EV_ABS (touch) */
                    kl_log("event%d ABS %d %d", i, ev.code, ev.value);
            }
        }
    }
    return NULL;
}

static pthread_t g_thr;
static int kl_init(void)
{
    if (!kl_is_ui()) return 0;
    kl_log("init");
    if (pthread_create(&g_thr, NULL, kl_thread, NULL) != 0) return -1;
    return 0;
}
static void kl_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "keylog2", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = kl_init, .exit = kl_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
