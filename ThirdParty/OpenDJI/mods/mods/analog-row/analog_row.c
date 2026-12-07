/* mod_analog_row — add a genuine "模拟图传" row to the stock 选择机型 list and
 * make selecting it enter analog mode, without touching stock objects.
 *
 *  - Size(ds)  -> live count + 1 (and caches the real data-source pointer)
 *  - At(ds,count) -> private deep copy of the last row's MxBindableMenuItemData
 *                    with caption "模拟图传", subtitle "5.8G ANALOG VRX" and a
 *                    sentinel index/type value in data+0x90.
 *  - activation probe: inline-hooks the switch data source activation entry;
 *    if the argument carries our sentinel, opens analog mode instead of doing
 *    a stock UAP-type switch.  Everything else passes through.
 *
 * Log: /data/local/tmp/odji/analog-row.log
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

#define AR_DIR "/data/local/tmp/odji"
#define AR_LOG AR_DIR "/analog-row.log"
#define VADDR_SIZE_FN 0x908570UL
#define GLOBAL_DESC0 0x6cae5b8UL
#define GLOBAL_DESC1 0x6cae5c0UL
#define AUTO_COUNT_OFF 0x26c
#define SENTINEL 0x5a5a

static void ar_log(const char *fmt, ...)
{
    FILE *f = fopen(AR_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static int ar_is_ui(void)
{
    char comm[32] = {0}; FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

/* ---------- tiny inline hook (prologue rewrite, pass-through trampoline) ---------- */
static void ar_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}
static void ar_branch(uint8_t out[16], void *t)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8); memcpy(out + 8, &t, 8);
}
static int ar_reloc(uint32_t *insn, unsigned long from_pc, unsigned long to_pc)
{
    uint32_t w = *insn;
    if ((w & 0x9F000000u) == 0x90000000u) {
        unsigned long target = (from_pc & ~0xFFFUL) + (((long)((w >> 5) & 0x7FFFF)) << 12);
        long delta = (long)target - (long)(to_pc & ~0xFFFUL);
        long imm = delta >> 12;
        if (imm < -(1L << 20) || imm >= (1L << 20)) return -1;
        *insn = (w & 0x9F00001Fu) | ((uint32_t)(imm & 0x3FFFF) << 5);
        return 0;
    }
    if ((w & 0xFC000000u) == 0x94000000u) return -1;
    if ((w & 0x7C000000u) == 0x14000000u) return -1;
    return 0;
}
static int ar_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16]; memcpy(saved, target, 16);
    uint32_t insns[4]; memcpy(insns, saved, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    for (int i = 0; i < 4; i++)
        if (ar_reloc(&insns[i], (unsigned long)target + i * 4, (unsigned long)tramp + i * 4) < 0) {
            munmap(tramp, 4096); return 0;
        }
    memcpy(tramp, insns, 16);
    ar_branch((uint8_t *)tramp + 16, (void *)((unsigned long)target + 16));
    ar_flush(tramp, 32);
    unsigned long page = (unsigned long)target & ~4095UL;
    if (mprotect((void *)page, 4096, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) { munmap(tramp, 4096); return 0; }
    ar_branch((uint8_t *)target, hook);
    ar_flush(target, 16);
    mprotect((void *)page, 4096, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

/* ---------- state ---------- */
typedef void *(*fn_newstr)(const char *);
typedef void *(*fn_copydata)(void *);
typedef void *(*fn_at)(void *, int);
typedef int   (*fn_size)(void *);
static fn_newstr g_str;
static fn_copydata g_copy;
static void *g_autoobj, *g_extra;
static void *g_at_impl;
static void *g_size_impl;
static unsigned long g_lastsentinel;   /* where we wired the sentinel, for the probe */

static void ar_enter_analog(const char *why)
{
    int fd = open(AR_DIR "/analog-on", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    fd = open(AR_DIR "/analog-search", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    fd = open(AR_DIR "/analog.cmd", O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source analog\nlock\n", 20); close(fd); }
    ar_log("ENTER ANALOG (%s)", why);
}

/* ---------- Size hook ---------- */
static int ar_size(void *ds)
{
    int n = g_autoobj ? *(int *)((char *)g_autoobj + AUTO_COUNT_OFF) : -1;
    if (ds) {
        char b[32]; int len = snprintf(b, sizeof b, "%lx\n", (unsigned long)ds);
        int fd = open(AR_DIR "/ds-ptr", O_WRONLY | O_CREAT | O_TRUNC, 0666);
        if (fd >= 0) { write(fd, b, len); close(fd); }
    }
    if (n < 0 || n > 64) return 0;
    return n + 1;
}

/* ---------- At hook ---------- */
static void *ar_at(void *ds, int index)
{
    int count = g_autoobj ? *(int *)((char *)g_autoobj + AUTO_COUNT_OFF) : -1;
    if (index == count && g_at_impl && g_copy && g_str) {
        if (g_extra) return g_extra;
        void *tmpl = ((fn_at)g_at_impl)(ds, count - 1);
        ar_log("At(extra): ds=%p tmpl=%p", ds, tmpl);
        if (tmpl) {
            void *copy = g_copy(tmpl);
            if (copy) {
                void *cap = g_str("模拟图传");
                void *sub = g_str("5.8G ANALOG VRX");
                if (cap) *(void **)((char *)copy + 0x80) = cap;
                if (sub) *(void **)((char *)copy + 0x88) = sub;
                *(int *)((char *)copy + 0x90) = SENTINEL;
                g_lastsentinel = (unsigned long)copy;
                g_extra = copy;
                ar_log("At(extra): copy=%p caption sentinel=%d", copy, SENTINEL);
                return copy;
            }
        }
    }
    return g_at_impl ? ((fn_at)g_at_impl)(ds, index) : 0;
}
/* ---------- activation probe ---------- */
typedef void (*fn_act)(void *, void *, void *, void *);
static fn_act g_act_orig;
static int ar_has_sentinel(const void *p, unsigned long n)
{
    const unsigned char *b = p;
    for (unsigned long i = 0; i + 4 <= n; i += 4) {
        int v; memcpy(&v, b + i, 4);
        if (v == SENTINEL) return 1;
    }
    return 0;
}
static void ar_act_hook(void *a, void *b, void *c, void *d)
{
    ar_log("activation a0=%p a1=%p a2=%p a3=%p", a, b, c, d);
    if ((long)b == SENTINEL || (long)c == SENTINEL || (long)d == SENTINEL ||
        (a && ar_has_sentinel(a, 0x200))) {
        ar_enter_analog("activation carried sentinel");
        return;
    }
    if (g_act_orig) g_act_orig(a, b, c, d);
}

/* ---------- setup ---------- */
static void *ar_worker(void *arg)
{
    (void)arg;
    ar_log("worker start pid=%d", (int)getpid());
    void *size_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    void *at_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_At");
    void *getauto = dlsym((void *)0, "EwGetAutoObject");
    g_str = (fn_newstr)dlsym((void *)0, "EwNewStringAnsi");
    g_copy = (fn_copydata)dlsym((void *)0, "MxBindableMenuItemData_CreateCopy");
    ar_log("syms size=%p at=%p auto=%p str=%p copy=%p", size_fn, at_fn, getauto, g_str, g_copy);
    if (!size_fn || !at_fn || !getauto || !g_str || !g_copy) return NULL;
    unsigned long delta = (unsigned long)size_fn - VADDR_SIZE_FN;
    void *d0 = *(void **)(delta + GLOBAL_DESC0);
    void *d1 = *(void **)(delta + GLOBAL_DESC1);
    g_autoobj = ((void *(*)(void *, void *))getauto)(d0, d1);
    ar_log("autoobj=%p", g_autoobj);
    g_at_impl = at_fn;
    if (!ar_hook(at_fn, (void *)ar_at, (void **)&g_at_impl)) { ar_log("hook At failed"); }
    if (!ar_hook(size_fn, (void *)ar_size, (void **)&g_size_impl)) { ar_log("hook Size failed"); }
    /* activation probe: try the most likely entry points */
    const char *acts[] = { "DuStatusMenuUavSwitchDataSource_onSetToSetUavType",
                           "DuStatusMenuUavSwitchDataSource_onUpdateUav" };
    void *hit = 0;
    for (int i = 0; i < 2; i++) {
        hit = dlsym((void *)0, acts[i]);
        if (hit) { ar_log("activation candidate %s=%p", acts[i], hit); break; }
    }
    if (hit && ar_hook(hit, (void *)ar_act_hook, (void **)&g_act_orig))
        ar_log("activation probe hooked");
    return NULL;
}
static int ar_init(void)
{
    if (!ar_is_ui()) return 0;
    ar_log("init");
    pthread_t t;
    if (pthread_create(&t, NULL, ar_worker, NULL) != 0) return -1;
    pthread_detach(t);
    return 0;
}
static void ar_exit(void) { }

static const odji_mod_t g_mod = {
    .name = "analog-row", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = ar_init, .exit = ar_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
