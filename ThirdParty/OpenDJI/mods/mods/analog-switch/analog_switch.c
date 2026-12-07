/*
 * mod_analog_switch — add an "ANALOG" row to the goggles' stock video-source
 * (player / UAV switch) list, so the user keeps the original DJI operation:
 *
 *   Settings/status menu -> switch drone (O4 Pro / O4 list) -> ANALOG
 *
 * Selected -> writes "source analog" to /data/local/tmp/odji/analog.cmd, which
 * makes s2_sdr_daemon scan, verify and lock an analog channel; the decoded
 * picture is shown by mod_sdr_view (same overlay mechanism that already
 * displays the analog UI).
 *
 * Technique: class-vtable patch of __vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu
 *   [11] Size   -> orig + 1
 *   [12] At     -> index 0..orig-1 = original item, index orig = cloned
 *                  "ANALOG" item with our own activation action.
 * Same pattern as mod_menu-inject (MIT).
 *
 * Opt-in via /data/local/tmp/odji/analog-switch-on; fully read-only otherwise
 * (only vtable slots are patched, no /system writes, no frame suppression).
 * Logs to /data/local/tmp/odji/analog-switch.log.
 *
 * MIT licensed, part of Goggles3-Toolkit (no vendor code copied).
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/mman.h>

#include "../../api.h"

#define AS_DIR   "/data/local/tmp/odji"
#define AS_LOG   AS_DIR "/analog-switch.log"
#define AS_FLAG  AS_DIR "/analog-switch-on"
#define AS_CMD   AS_DIR "/analog.cmd"

#define SLOT_SIZE 11
#define SLOT_AT   12

typedef int   (*fn_size)(void *);
typedef void *(*fn_at)(void *, int);
typedef void  (*fn_voidp)(void *);

static volatile int g_run;
static int g_patched;
static void **g_vmt;
static fn_size g_orig_size;
static fn_at   g_orig_at;
static void   *g_ds;                 /* the data source instance we extend */
static unsigned char g_item[256] __attribute__((aligned(8)));
static unsigned char g_act[64] __attribute__((aligned(8)));
static int g_item_ready;
static int g_action_id;
static volatile unsigned long g_size_calls, g_at_calls;

/* ---------- tiny logger ---------- */
static void as_log(const char *fmt, ...)
{
    FILE *f = fopen(AS_LOG, "a");
    if (!f) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}

static int as_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

/* ---------- activation action ---------- */
static void as_action(void *obj)
{
    (void)obj;
    int fd = open(AS_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) {
        write(fd, "source analog\n", 14);
        close(fd);
    }
    as_log("ANALOG row activated -> queued 'source analog'");
}

/* ---------- item construction (same layout as menu-inject) ---------- */
static int as_build_item(void *ds)
{
    if (g_item_ready || !g_orig_at || !g_orig_size) return g_item_ready;
    int n = g_orig_size(ds);
    if (n < 1) { as_log("build_item: data source empty"); return 0; }
    void *tmpl = g_orig_at(ds, 0);
    if (!tmpl) { as_log("build_item: template item null"); return 0; }
    unsigned long *tp = (unsigned long *)tmpl;

    if (tp[4]) memcpy(g_act, (void *)tp[4], sizeof g_act);
    else memset(g_act, 0, sizeof g_act);
    ((unsigned long *)g_act)[4] = (unsigned long)&g_action_id;
    ((unsigned long *)g_act)[5] = (unsigned long)as_action;

    memcpy(g_item, tmpl, sizeof g_item);
    unsigned long *d = (unsigned long *)g_item;
    d[4] = (unsigned long)g_act;
    if (tp[5]) d[5] = tp[5];

    void *title = dlsym((void *)0, "EwNewStringAnsi");
    void *sub   = NULL;
    if (title) {
        title = ((void *(*)(const char *))title)("ANALOG");
        sub = ((void *(*)(const char *))dlsym((void *)0, "EwNewStringAnsi"))("FPV");
    }
    if (!title) { as_log("build_item: EwNewStringAnsi missing"); return 0; }
    d[16] = (unsigned long)title;
    d[17] = sub ? (unsigned long)sub : 0;
    g_item_ready = 1;
    as_log("item ready (template size=%d)", n);
    return 1;
}

/* ---------- wrappers ---------- */
static int wrap_size(void *ds)
{
    if (!g_orig_size) return 0;
    g_size_calls++;
    if (!g_ds) {
        g_ds = ds;
        as_log("wrap_size: first ds=%p size=%d", ds, g_orig_size(ds));
        as_build_item(ds);
    }
    int n = g_orig_size(ds);
    return (ds == g_ds) ? n + 1 : n;
}

static void *wrap_at(void *ds, int index)
{
    if (!g_orig_at) return NULL;
    g_at_calls++;
    if (ds == g_ds) {
        int n = g_orig_size ? g_orig_size(ds) : 0;
        if (index == n) {
            if (!g_item_ready) as_build_item(ds);
            if (g_item_ready) {
                as_log("wrap_at: returning ANALOG item at %d (size=%d calls=%lu/%lu)",
                       index, n, g_size_calls, g_at_calls);
                return g_item;
            }
        }
        if (index >= 0 && index < n) return g_orig_at(ds, index);
        return NULL;
    }
    return g_orig_at(ds, index);
}

/* ---------- patch ---------- */
static int as_patch(void)
{
    void *vmt = dlsym((void *)0, "__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu");
    if (!vmt) { as_log("vtable not found"); return 0; }
    g_vmt = (void **)vmt;
    void *s = g_vmt[SLOT_SIZE];
    void *a = g_vmt[SLOT_AT];
    if (!s || !a) { as_log("Size/At slots null (%p/%p)", s, a); return 0; }
    g_orig_size = (fn_size)s;
    g_orig_at = (fn_at)a;
    unsigned long page = (unsigned long)&g_vmt[SLOT_SIZE] & ~4095UL;
    if (mprotect((void *)page, 16384, PROT_READ | PROT_WRITE) != 0) {
        as_log("mprotect failed"); return 0;
    }
    g_vmt[SLOT_SIZE] = (void *)wrap_size;
    g_vmt[SLOT_AT]   = (void *)wrap_at;
    mprotect((void *)page, 16384, PROT_READ);
    g_patched = 1;
    as_log("vtable patched vmt=%p size=%p at=%p", vmt, s, a);
    return 1;
}

/* ---------- late thread ---------- */
static void *as_thread(void *arg)
{
    (void)arg;
    as_log("late thread started (pid %d)", (int)getpid());
    for (int i = 0; i < 200 && g_run; i++) {
        usleep(250000);
        if (!dlsym((void *)0, "MxBindableAbstractMenu_Reload")) continue;
        if (!dlsym((void *)0, "EwNewStringAnsi")) continue;
        if (as_patch()) return NULL;
    }
    as_log("patch timeout");
    return NULL;
}

static pthread_t g_thr;

static int as_init(void)
{
    if (!as_is_ui()) return 0;
    if (!odji_flag_enabled(AS_FLAG)) { as_log("disabled (no analog-switch-on)"); return 0; }
    g_run = 1;
    if (pthread_create(&g_thr, NULL, as_thread, NULL) != 0) { g_run = 0; return -1; }
    return 0;
}

static void as_exit(void)
{
    if (g_run) { g_run = 0; pthread_join(g_thr, NULL); }
}

static const odji_mod_t g_mod = {
    .name = "analog-switch",
    .version = "0.2.0",
    .api_version = ODJI_MOD_API_VERSION,
    .init = as_init,
    .exit = as_exit,
    .register_menu = NULL,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &g_mod;
}
