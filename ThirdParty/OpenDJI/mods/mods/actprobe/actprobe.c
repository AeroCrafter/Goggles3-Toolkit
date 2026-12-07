/* mod_actprobe — observe-only inline hooks on the stock UAV-switch activation
 * path.  Logs arguments so we can learn exactly which function fires when the
 * user selects a row, and where the selected UAV type comes from.
 * Log: /data/local/tmp/odji/actprobe.log */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/mman.h>
#include "../../api.h"

#define AP_LOG "/data/local/tmp/odji/actprobe.log"

static void ap_log(const char *fmt, ...)
{
    FILE *f = fopen(AP_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static int ap_is_ui(void)
{
    char comm[32] = {0}; FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}
static void ap_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}
static void ap_branch(uint8_t out[16], void *t)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8); memcpy(out + 8, &t, 8);
}
static int ap_reloc(uint32_t *insn, unsigned long from_pc, unsigned long to_pc)
{
    uint32_t w = *insn;
    if ((w & 0x9F000000u) == 0x90000000u) {            /* ADRP */
        unsigned long target = (from_pc & ~0xFFFUL) + (((long)((w >> 5) & 0x7FFFF)) << 12);
        long delta = (long)target - (long)(to_pc & ~0xFFFUL);
        long imm = delta >> 12;
        if (imm < -(1L << 20) || imm >= (1L << 20)) return -1;
        *insn = (w & 0x9F00001Fu) | ((uint32_t)(imm & 0x3FFFF) << 5);
        return 0;
    }
    if ((w & 0xFC000000u) == 0x94000000u) return -1;   /* BL */
    if ((w & 0x7C000000u) == 0x14000000u) return -1;   /* B */
    return 0;
}
static int ap_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16]; memcpy(saved, target, 16);
    uint32_t insns[4]; memcpy(insns, saved, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    for (int i = 0; i < 4; i++) {
        if (ap_reloc(&insns[i], (unsigned long)target + i * 4, (unsigned long)tramp + i * 4) < 0) {
            munmap(tramp, 4096); return 0;
        }
    }
    memcpy(tramp, insns, 16);
    ap_branch((uint8_t *)tramp + 16, (void *)((unsigned long)target + 16));
    ap_flush(tramp, 32);
    unsigned long page = (unsigned long)target & ~4095UL;
    if (mprotect((void *)page, 4096, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) { munmap(tramp, 4096); return 0; }
    ap_branch((uint8_t *)target, hook);
    ap_flush(target, 16);
    mprotect((void *)page, 4096, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

typedef void (*fn_generic)(void *, void *, void *, void *, void *);
struct ap_probe { const char *name, *sym; void *orig, *tramp; fn_generic call; };
static struct ap_probe g_probes[] = {
    { "SetUavType",  "DuStatusMenuUavSwitchDataSource_onSetToSetUavType", 0, 0, 0 },
    { "UpdateUav",   "DuStatusMenuUavSwitchDataSource_onUpdateUav", 0, 0, 0 },
    { "ButtonAct",   "DuStatusMenuUavSwitchButton_activateAction", 0, 0, 0 },
    { "PopUpMenu",   "DuStatusMenuUavSwitchDataSource_onPopUpUavSwitchMenu", 0, 0, 0 },
    { "DismissMenu", "DuStatusMenuUavSwitchDataSource_DismissCurrentMenu", 0, 0, 0 },
    { "RowInit",     "MxBindableBaseRadioGroupMenuItem_InitializeWithData", 0, 0, 0 },
};

static void ap_hook_0(void *a, void *b, void *c, void *d, void *e) { ap_log("SetUavType a0=%p a1=%p a2=%p a3=%p", a,b,c,d); g_probes[0].call(a,b,c,d,e); }
static void ap_hook_1(void *a, void *b, void *c, void *d, void *e) { ap_log("UpdateUav a0=%p a1=%p a2=%p a3=%p", a,b,c,d); g_probes[1].call(a,b,c,d,e); }
static void ap_hook_2(void *a, void *b, void *c, void *d, void *e) { ap_log("ButtonAct a0=%p a1=%p a2=%p a3=%p", a,b,c,d); g_probes[2].call(a,b,c,d,e); }
static void ap_hook_3(void *a, void *b, void *c, void *d, void *e) { ap_log("PopUpMenu a0=%p a1=%p a2=%p a3=%p", a,b,c,d); g_probes[3].call(a,b,c,d,e); }
static void ap_hook_4(void *a, void *b, void *c, void *d, void *e) { ap_log("DismissMenu a0=%p a1=%p a2=%p a3=%p", a,b,c,d); g_probes[4].call(a,b,c,d,e); }
static void ap_hook_5(void *a, void *b, void *c, void *d, void *e) { ap_log("RowInit item=%p data=%p idx=%p", a,b,c); g_probes[5].call(a,b,c,d,e); }

static void *ap_worker(void *arg)
{
    (void)arg;
    ap_log("worker start pid=%d", (int)getpid());
    void *hooks[] = { (void*)ap_hook_0,(void*)ap_hook_1,(void*)ap_hook_2,(void*)ap_hook_3,(void*)ap_hook_4,(void*)ap_hook_5 };
    int n = (int)(sizeof(g_probes)/sizeof(g_probes[0]));
    for (int i = 0; i < n; i++) {
        g_probes[i].orig = dlsym((void *)0, g_probes[i].sym);
        if (!g_probes[i].orig) { ap_log("%s missing", g_probes[i].name); continue; }
        if (ap_hook(g_probes[i].orig, hooks[i], (void **)&g_probes[i].tramp)) {
            g_probes[i].call = (fn_generic)g_probes[i].tramp;
            ap_log("%s hooked orig=%p", g_probes[i].name, g_probes[i].orig);
        } else {
            ap_log("%s hook failed", g_probes[i].name);
        }
    }
    return NULL;
}
static pthread_t g_thr;
static int ap_init(void)
{
    if (!ap_is_ui()) return 0;
    ap_log("init");
    if (pthread_create(&g_thr, NULL, ap_worker, NULL) != 0) return -1;
    return 0;
}
static void ap_exit(void) { pthread_join(g_thr, NULL); }
static const odji_mod_t g_mod = {
    .name = "actprobe", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = ap_init, .exit = ap_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
