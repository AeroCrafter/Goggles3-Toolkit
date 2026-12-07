/* mod_lut — expose one extra analog row in the stock UAV-switch list.
 * The data source keeps a 13-entry int32 type LUT at autoobj+0x238 and a live
 * count at autoobj+0x26c.  Entries 10..12 are -1 (invalid).  We copy a valid
 * device type into slot 10 so the ORIGINAL At() builds a genuine item for the
 * extra row; mod_analog_switch then renames it and binds the analog action.
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <dlfcn.h>
#include <pthread.h>
#include "../../api.h"

#define LT_LOG "/data/local/tmp/odji/lut.log"
#define VADDR_SIZE_FN 0x908570UL
#define GLOBAL_DESC0 0x6cae5b8UL
#define GLOBAL_DESC1 0x6cae5c0UL
#define AUTO_LUT_OFF  0x238
#define AUTO_COUNT_OFF 0x26c
#define SLOT 10

static void lt_log(const char *fmt, ...)
{
    FILE *f = fopen(LT_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int lt_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static void *lt_thread(void *arg)
{
    (void)arg;
    void *size_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    void *getauto = dlsym((void *)0, "EwGetAutoObject");
    if (!size_fn || !getauto) { lt_log("symbols missing"); return NULL; }
    unsigned long delta = (unsigned long)size_fn - VADDR_SIZE_FN;
    void *d0 = *(void **)(delta + GLOBAL_DESC0);
    void *d1 = *(void **)(delta + GLOBAL_DESC1);
    void *obj = ((void *(*)(void *, void *))getauto)(d0, d1);
    lt_log("autoobj=%p", obj);
    if (!obj) return NULL;
    int32_t *lut = (int32_t *)((char *)obj + AUTO_LUT_OFF);
    int count = *(int *)((char *)obj + AUTO_COUNT_OFF);
    lt_log("count=%d lut10=%d lut9=%d", count, lut[10], lut[9]);
    int32_t type = lut[9];                 /* a valid device type (last model) */
    if (type >= 0) {
        lut[10] = type;
        lut[11] = type;
        lt_log("lut[10] set to valid type %d", type);
    }
    return NULL;
}

static pthread_t g_thr;
static int lt_init(void)
{
    if (!lt_is_ui()) return 0;
    lt_log("init");
    if (pthread_create(&g_thr, NULL, lt_thread, NULL) != 0) return -1;
    return 0;
}
static void lt_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "lut", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = lt_init, .exit = lt_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
