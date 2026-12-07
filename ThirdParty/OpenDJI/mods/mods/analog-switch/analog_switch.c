/*
 * mod_analog_switch — stock-UI integration for the analog FPV source.
 *
 * Stage 1 (this file): read-only probe. Resolves the exported EW class
 * vtables and function symbols that make up the goggles' "switch/select
 * drone" (UAV switch) menu and logs which vtable slot holds which exported
 * method. No patching, no crash risk — used to map the layout on fw 1600.
 *
 * Gated by /data/local/tmp/odji/analog-switch-on (persistent flag); without
 * it the mod only logs that it is disabled.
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
#include <dlfcn.h>
#include <pthread.h>

#include "../../api.h"

#define AS_DIR  "/data/local/tmp/odji"
#define AS_LOG  AS_DIR "/analog-switch.log"
#define AS_FLAG AS_DIR "/analog-switch-on"

static volatile int g_run;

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

static const char *const CAND_VTABLES[] = {
    "__vmt_DuStatusMenuUavSwitchDataSource",
    "__vmt_DuStatusMenuUavSwitchItemMenuDataSource",
    "__vmt_DuStatusMenuUavSwitchItemProvider",
    "__vmt_DuStatusMenuUavSwitchButton",
    "__vmt_DuStatusMenuUavSwitchIndexedImageMenuItem",
    "__vmt_DuMenuItemsDataSourcePlayerRadioGroupMenu",
    "__vmt_DuMenuItemsDataSourceAudienceRadioGroupMenu",
    "__vmt_DuStatusMenuStatusMenuDataSource",
    "__vmt_MxBindableBaseRadioGroupMenuItem",
    "__vmt_DuThemedControlsRadioGroupMenuItem",
    "__vmt_MxBindableAbstractMenu",
    "__vmt_MxBindableAbstractDataSource",
    NULL
};

static const char *const CAND_METHODS[] = {
    "DuMenuItemsDataSourcePlayerRadioGroupMenu_Size",
    "DuMenuItemsDataSourcePlayerRadioGroupMenu_At",
    "DuMenuItemsDataSourcePlayerRadioGroupMenu_onEvent",
    "DuMenuItemsDataSourcePlayerRadioGroupMenu__Init",
    "DuMenuItemsDataSourceAudienceRadioGroupMenu_Size",
    "DuMenuItemsDataSourceAudienceRadioGroupMenu_At",
    "DuStatusMenuUavSwitchDataSource_onPopUpUavSwitchMenu",
    "DuStatusMenuUavSwitchDataSource_onCommit",
    "DuStatusMenuUavSwitchDataSource_OnGetToSetUavType",
    "DuStatusMenuUavSwitchDataSource_OnSetToSetUavType",
    "DuStatusMenuUavSwitchDataSource_getIndexOfUAVTypeInLUT",
    "DuStatusMenuUavSwitchDataSource_ConfigLUT",
    "DuStatusMenuUavSwitchItemMenuDataSource_Size",
    "DuStatusMenuUavSwitchItemMenuDataSource_At",
    "DuStatusMenuUavSwitchItemMenuDataSource__ReInit",
    "DuStatusMenuUavSwitchItemProvider__Init",
    "DuStatusMenuUavSwitchRadioGroupMenuItem__Init",
    "DuStatusMenuUavSwitchDataSource_DismissCurrentMenu",
    "DuStatusMenuUavSwitchButton_activateAction",
    "DuStatusMenuStatusMenuDataSource_Size",
    "DuStatusMenuStatusMenuDataSource_At",
    "MxBindableAbstractMenu_Reload",
    "EwNewStringAnsi",
    "CoreVerticalList_OnSetNoOfItems",
    NULL
};

struct sym_ent { const char *name; void *addr; };

static int as_resolve(const char *const *names, struct sym_ent *ents)
{
    int ok = 0;
    for (int i = 0; names[i]; i++) {
        ents[i].name = names[i];
        ents[i].addr = dlsym((void *)0, names[i]);
        if (ents[i].addr) ok++;
    }
    ents[0].name = names[0];
    return ok;
}

static void as_probe(void)
{
    struct sym_ent methods[64] = {{0}};
    struct sym_ent vt[16] = {{0}};
    int nm = as_resolve(CAND_METHODS, methods);
    int nv = as_resolve(CAND_VTABLES, vt);
    if (!nm) return;
    as_log("=== analog-switch probe: methods=%d vtables=%d ===", nm, nv);
    for (int i = 0; methods[i].name; i++)
        as_log("sym %-56s %p", methods[i].name, methods[i].addr);
    for (int i = 0; vt[i].name; i++)
        as_log("vmt %-56s %p", vt[i].name, vt[i].addr);
    Dl_info li;
    unsigned long base = 0;
    if (dladdr((void *)methods[17].addr /* EwNewStringAnsi */, &li) && li.dli_fbase)
        base = (unsigned long)li.dli_fbase;
    as_log("libew_base=%p", (void *)base);
    as_log("--- vtable slot scan (slot: offset) ---");
    for (int i = 0; vt[i].name; i++) {
        if (!vt[i].addr) continue;
        void **v = (void **)vt[i].addr;
        for (int s = 0; s < 200; s++) {
            void *p = v[s];
            if (!p) continue;
            if (base) as_log("vtoff %s [%d] = +0x%lx", vt[i].name, s,
                             (unsigned long)p - base);
            const char *hit = "?";
            for (int m = 0; methods[m].name; m++) {
                if (methods[m].addr == p) { hit = methods[m].name; break; }
            }
            if (strcmp(hit, "?") != 0)
                as_log("vt %s slot[%d] = %p -> %s", vt[i].name, s, p, hit);
        }
    }
    as_log("=== probe done ===");
}

static void *as_thread(void *arg)
{
    (void)arg;
    as_log("late thread started (pid %d)", (int)getpid());
    for (int i = 0; i < 200 && g_run; i++) {
        usleep(250000);
        if (!dlsym((void *)0, "EwNewStringAnsi")) continue;
        if (!dlsym((void *)0, "__vmt_DuStatusMenuUavSwitchDataSource")) {
            if (i % 20 == 0) as_log("waiting for EW symbols (tick %d)", i);
            continue;
        }
        as_probe();
        return NULL;
    }
    as_log("probe timeout");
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
    .version = "0.1.0-probe",
    .api_version = ODJI_MOD_API_VERSION,
    .init = as_init,
    .exit = as_exit,
    .register_menu = NULL,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &g_mod;
}
