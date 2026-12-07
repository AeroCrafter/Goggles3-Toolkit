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

/* Per-index clones of the stock drone items. Their activation action is
 * replaced by a wrapper that first tells the SDR daemon to go back to the
 * stock digital link, then invokes the original stock action. Pure data /
 * item-object patching (no code pages are modified - RWX is denied on this
 * device, which also defeats inline hooks). */
#define AS_MAX_ITEMS 16
struct as_stock_item {
    void *orig_obj;          /* action[4] of the original item */
    void  (*orig_fn)(void *);/* action[5] of the original item */
    int   used;
};
static unsigned char g_stock_item[AS_MAX_ITEMS][256] __attribute__((aligned(8)));
static unsigned char g_stock_act[AS_MAX_ITEMS][64] __attribute__((aligned(8)));
static struct as_stock_item g_stock_info[AS_MAX_ITEMS];
static int g_stock_count;
static int g_digital_id;

static void as_stock_action(void *holder)
{
    struct as_stock_item *si = (struct as_stock_item *)holder;
    if (!si) return;
    int fd = open(AS_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source digital\n", 15); close(fd); }
    as_log("stock drone row activated -> queued 'source digital'");
    if (si->orig_fn) si->orig_fn(si->orig_obj);
}

static void *as_wrap_stock_item(int index, void *orig)
{
    if (index < 0 || index >= AS_MAX_ITEMS || !orig) return orig;
    struct as_stock_item *si = &g_stock_info[index];
    if (!si->used) {
        unsigned long *tp = (unsigned long *)orig;
        memcpy(g_stock_item[index], orig, 256);
        unsigned long *d = (unsigned long *)g_stock_item[index];
        if (tp[4]) memcpy(g_stock_act[index], (void *)tp[4], 64);
        else memset(g_stock_act[index], 0, 64);
        si->orig_obj = (void *)tp[4];
        si->orig_fn  = (void (*)(void *))tp[5];
        si->used = 1;
        g_stock_count++;
        ((unsigned long *)g_stock_act[index])[4] = (unsigned long)si;
        ((unsigned long *)g_stock_act[index])[5] = (unsigned long)as_stock_action;
        d[4] = (unsigned long)&g_stock_act[index];
        if (!g_digital_id) g_digital_id = 1;
    }
    return g_stock_item[index];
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
        if (index >= 0 && index < n) {
            void *orig = g_orig_at(ds, index);
            return as_wrap_stock_item(index, orig);
        }
        return NULL;
    }
    return g_orig_at(ds, index);
}

/* ---------- multi-target vtable patch ----------
 * Target 1: the player/UAV radio-group MENU data source (slot 11/12).
 * Target 2: DuStatusMenuUavSwitchDataSource (the "Status -> switch -> select
 * aircraft" list the user actually opens on G3): its StatusMenuDataSource base
 * interface lives at vtable slots [23]=Size [24]=At.
 */
#define AS_TARGETS 3
struct as_target {
    const char *name;
    int size_slot;
    int at_slot;
    fn_size orig_size;
    fn_at   orig_at;
    void  **vmt;
    void   *ds;
    unsigned char item[256];
    unsigned char act[64];
    int item_ready;
};
static struct as_target g_targets[AS_TARGETS] = {
    { "__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu", 11, 12, 0, 0, 0, 0, {0}, {0}, 0 },
    { "__vmt_DuStatusMenuUavSwitchDataSource",          23, 24, 0, 0, 0, 0, {0}, {0}, 0 },
    { "__vmt_DuStatusMenuUavSwitchItemMenuDataSource",  11, 12, 0, 0, 0, 0, {0}, {0}, 0 },
};

static void as_action_for(struct as_target *t)
{
    (void)t;
    int fd = open(AS_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source analog\n", 14); close(fd); }
    as_log("ANALOG row activated -> queued 'source analog'");
}

static int as_build_item_for(struct as_target *t)
{
    if (t->item_ready || !t->orig_at || !t->orig_size) return t->item_ready;
    int n = t->orig_size(t->ds);
    if (n < 1) { as_log("%s: data source empty", t->name); return 0; }
    void *tmpl = t->orig_at(t->ds, 0);
    if (!tmpl) { as_log("%s: template item null", t->name); return 0; }
    unsigned long *tp = (unsigned long *)tmpl;
    if (tp[4]) memcpy(t->act, (void *)tp[4], sizeof t->act);
    else memset(t->act, 0, sizeof t->act);
    ((unsigned long *)t->act)[4] = (unsigned long)&g_action_id;
    ((unsigned long *)t->act)[5] = (unsigned long)as_action_for;
    memcpy(t->item, tmpl, sizeof t->item);
    unsigned long *d = (unsigned long *)t->item;
    d[4] = (unsigned long)t->act;
    if (tp[5]) d[5] = tp[5];
    void *fn = dlsym((void *)0, "EwNewStringAnsi");
    if (!fn) { as_log("%s: EwNewStringAnsi missing", t->name); return 0; }
    void *title = ((void *(*)(const char *))fn)("ANALOG");
    void *sub   = ((void *(*)(const char *))fn)("FPV");
    if (!title) return 0;
    d[16] = (unsigned long)title;
    d[17] = sub ? (unsigned long)sub : 0;
    t->item_ready = 1;
    as_log("%s: item ready (size=%d)", t->name, n);
    return 1;
}

#define DEFINE_WRAPS(N) \
static int wrap_size##N(void *ds) { \
    struct as_target *t = &g_targets[N]; \
    if (!t->orig_size) return 0; \
    if (!t->ds) { t->ds = ds; as_log("%s: ds=%p size=%d", t->name, ds, t->orig_size(ds)); as_build_item_for(t); } \
    int n = t->orig_size(ds); return (ds == t->ds) ? n + 1 : n; } \
static void *wrap_at##N(void *ds, int index) { \
    struct as_target *t = &g_targets[N]; \
    if (!t->orig_at) return NULL; \
    if (ds == t->ds) { \
        int n = t->orig_size ? t->orig_size(ds) : 0; \
        if (index == n) { if (!t->item_ready) as_build_item_for(t); \
            if (t->item_ready) { as_log("%s: ANALOG item at %d (size=%d)", t->name, index, n); return t->item; } } \
        if (index >= 0 && index < n) return as_wrap_stock_item(index, t->orig_at(ds, index)); \
        return NULL; } \
    return t->orig_at(ds, index); }

DEFINE_WRAPS(0)
DEFINE_WRAPS(1)
DEFINE_WRAPS(2)

static void *wrap_size_table[AS_TARGETS] = { (void *)wrap_size0, (void *)wrap_size1, (void *)wrap_size2 };
static void *wrap_at_table[AS_TARGETS]   = { (void *)wrap_at0,   (void *)wrap_at1,   (void *)wrap_at2 };

static int as_patch_one(struct as_target *t, int idx)
{
    void *vmt = dlsym((void *)0, t->name);
    if (!vmt) { as_log("%s: vtable not found", t->name); return 0; }
    t->vmt = (void **)vmt;
    void *s = t->vmt[t->size_slot];
    void *a = t->vmt[t->at_slot];
    if (!s || !a) { as_log("%s: slots null", t->name); return 0; }
    t->orig_size = (fn_size)s;
    t->orig_at   = (fn_at)a;
    unsigned long page = (unsigned long)&t->vmt[t->size_slot] & ~4095UL;
    if (mprotect((void *)page, 16384, PROT_READ | PROT_WRITE) != 0) {
        as_log("%s: mprotect failed", t->name); return 0;
    }
    t->vmt[t->size_slot] = wrap_size_table[idx];
    t->vmt[t->at_slot]   = wrap_at_table[idx];
    mprotect((void *)page, 16384, PROT_READ);
    as_log("%s: patched vmt=%p size=%p at=%p", t->name, vmt, s, a);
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
        int ok = 1;
        for (int i = 0; i < AS_TARGETS; i++) {
            if (!g_targets[i].vmt && !as_patch_one(&g_targets[i], i)) ok = 0;
        }
        if (ok) return NULL;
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
