/*
 * mod_probe — observe-only inline hooks for the stock UI menu data sources.
 *
 * Logs which menu data sources the goggles query while the user (or the
 * selftest key injector) navigates: StatusMenu (the "status" list), the UAV
 * switch special menu and the PlayerRadioGroup menu.  Behaves exactly like
 * the original functions (trampoline + pass-through), so it is safe to load
 * on the stock UI; it only exists to make navigation testable from logs.
 *
 * Inline hook supports the one PC-relative form these prologues use (ADRP).
 * Flag: /data/local/tmp/odji/probe-on
 * Log:  /data/local/tmp/odji/probe.log
 */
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

#define PB_DIR  "/data/local/tmp/odji"
#define PB_LOG  PB_DIR "/probe.log"
#define PB_FLAG PB_DIR "/probe-on"

typedef int   (*fn_size)(void *);
typedef void *(*fn_at)(void *, int);

struct probe {
    const char *name;
    const char *sym_size;
    const char *sym_at;
    void  *orig_size;
    void  *orig_at;
    void  *tramp_size;
    void  *tramp_at;
    fn_size call_size;
    fn_at call_at;
};

static struct probe g_probes[] = {
    { "StatusMenu",        "DuStatusMenuStatusMenuDataSource_Size",
      "DuStatusMenuStatusMenuDataSource_At", 0, 0, 0, 0, 0, 0 },
    { "UavSwitchSpecial",  "DuStatusMenuUavSwitchSpecialMenuDataSource_Size",
      "DuStatusMenuUavSwitchSpecialMenuDataSource_At", 0, 0, 0, 0, 0, 0 },
    { "PlayerRadioGroup",  "DuMenuItemsDataSourcePlayerRadioGroupMenu_Size",
      "DuMenuItemsDataSourcePlayerRadioGroupMenu_At", 0, 0, 0, 0, 0, 0 },
};
#define NPROBE (int)(sizeof(g_probes) / sizeof(g_probes[0]))

static void pb_log(const char *fmt, ...)
{
    FILE *f = fopen(PB_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int pb_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static void pb_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

static void pb_branch(uint8_t out[16], void *target)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };  /* ldr x16,#8 ; br x16 */
    memcpy(out, insn, 8);
    memcpy(out + 8, &target, 8);
}

/* returns 1 if insn was relocated, 0 if not pc-relative, -1 if unsupported */
static int pb_relocate(uint32_t *insn, unsigned long from_pc, unsigned long to_pc, int *nword)
{
    uint32_t w = *insn;
    if ((w & 0x9F000000u) == 0x90000000u) {            /* ADRP */
        unsigned long target = (from_pc & ~0xFFFUL) + ((((long)(w >> 5) & 0x7FFFF) << 12) | ((long)(w & 0x1F) << 12) & 0);
        target = (from_pc & ~0xFFFUL) + (((long)((w >> 5) & 0x7FFFF)) << 12);
        long delta = (long)(target - (to_pc & ~0xFFFUL));
        long imm = delta >> 12;
        if (imm < -(1L << 20) || imm >= (1L << 20)) return -1;
        *insn = (w & 0x9F00001Fu) | (((uint32_t)(imm & 0x3FFFF)) << 5);
        unsigned long check = (to_pc & ~0xFFFUL) + (((long)((imm & 0x3FFFF))) << 12);
        return check == target ? 1 : -1;
    }
    if ((w & 0x9F000000u) != 0x10000000u && (w & 0xFC000000u) == 0x94000000u) return -1; /* BL */
    if ((w & 0x7C000000u) == 0x14000000u) return -1;   /* B */
    return 0;
}

static int pb_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16];
    memcpy(saved, target, 16);
    uint32_t insns[4];
    memcpy(insns, saved, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    for (int i = 0; i < 4; i++) {
        int nw = 1;
        int r = pb_relocate(&insns[i], (unsigned long)target + i * 4, (unsigned long)tramp + i * 4, &nw);
        if (r < 0) { munmap(tramp, 4096); pb_log("hook %s: unsupported prologue", (char *)0); return 0; }
        memcpy((uint8_t *)tramp + i * 4, &insns[i], 4);
    }
    pb_branch((uint8_t *)tramp + 16, (uint8_t *)target + 16);
    pb_flush(tramp, 32);
    unsigned long page = (unsigned long)target & ~4095UL;
    if (mprotect((void *)page, 4096, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) { munmap(tramp, 4096); return 0; }
    pb_branch((uint8_t *)target, hook);
    pb_flush(target, 16);
    mprotect((void *)page, 4096, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

/* pass-through hooks (per probe index) */
#define DEF_HOOKS(i)                                                              \
static int pb_size_##i(void *ds) {                                                \
    struct probe *p = &g_probes[i];                                               \
    int r = p->call_size ? p->call_size(ds) : 0;                                   \
    if (r > 0) pb_log("%s.Size() = %d", p->name, r);                               \
    return r;                                                                     \
}                                                                                 \
static void *pb_at_##i(void *ds, int idx) {                                       \
    struct probe *p = &g_probes[i];                                               \
    void *r = p->call_at ? p->call_at(ds, idx) : 0;                                \
    pb_log("%s.At(%d) = %p", p->name, idx, r);                                     \
    return r;                                                                     \
}
DEF_HOOKS(0)
DEF_HOOKS(1)
DEF_HOOKS(2)

static void *size_hooks[] = { (void *)pb_size_0, (void *)pb_size_1, (void *)pb_size_2 };
static void *at_hooks[]   = { (void *)pb_at_0,   (void *)pb_at_1,   (void *)pb_at_2 };
static void *size_orig[3], *at_orig[3];

static void *pb_thread(void *arg)
{
    (void)arg;
    pb_log("probe thread start pid=%d", (int)getpid());
    sleep(3);
    for (int i = 0; i < NPROBE; i++) {
        struct probe *p = &g_probes[i];
        p->orig_size = dlsym((void *)0, p->sym_size);
        p->orig_at = dlsym((void *)0, p->sym_at);
        if (!p->orig_size || !p->orig_at) { pb_log("%s: symbols missing", p->name); continue; }
        if (pb_hook(p->orig_size, size_hooks[i], &p->tramp_size)) {
            p->call_size = (fn_size)p->tramp_size;
            pb_log("%s.Size hooked orig=%p", p->name, p->orig_size);
        }
        if (pb_hook(p->orig_at, at_hooks[i], &p->tramp_at)) {
            p->call_at = (fn_at)p->tramp_at;
            pb_log("%s.At hooked orig=%p", p->name, p->orig_at);
        }
    }
    pb_log("probe ready");
    return NULL;
}

static pthread_t g_thr;
static int pb_init(void)
{
    if (!pb_is_ui()) return 0;
    if (!odji_flag_enabled(PB_FLAG)) return 0;
    pb_log("init");
    if (pthread_create(&g_thr, NULL, pb_thread, NULL) != 0) return -1;
    return 0;
}
static void pb_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "probe", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = pb_init, .exit = pb_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
