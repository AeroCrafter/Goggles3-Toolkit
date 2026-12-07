/* mod_capwatch — let the host relabel the extra analog row in the stock
 * "选择机型" list.
 *
 * Hooks MxBindableMenuItem_OnSetCaption(self, EwString*), logs every call with
 * the target object pointer and the incoming caption text, and (optionally)
 * substitutes the caption for the object whose pointer is written to
 * /data/local/tmp/odji/cap-target (hex).  Pass-through otherwise.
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

#define CW_DIR "/data/local/tmp/odji"
#define CW_LOG CW_DIR "/capwatch.log"
#define CW_TARGET CW_DIR "/cap-target"

static void cw_log(const char *fmt, ...)
{
    FILE *f = fopen(CW_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static int cw_is_ui(void)
{
    char comm[32] = {0}; FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}
static void cw_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}
static void cw_branch(uint8_t out[16], void *t)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8); memcpy(out + 8, &t, 8);
}
static int cw_reloc(uint32_t *insn, unsigned long from_pc, unsigned long to_pc)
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
    return 0;
}
static int cw_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16]; memcpy(saved, target, 16);
    uint32_t insns[4]; memcpy(insns, saved, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    for (int i = 0; i < 4; i++) {
        if (cw_reloc(&insns[i], (unsigned long)target + i * 4, (unsigned long)tramp + i * 4) < 0) {
            cw_log("hook %p unsupported prologue", target); munmap(tramp, 4096); return 0;
        }
    }
    cw_branch((uint8_t *)tramp + 16, (void *)((unsigned long)target + 16));
    memcpy(tramp, insns, 16);
    uint8_t patch[16]; cw_branch(patch, hook);
    void *page = (void *)((unsigned long)target & ~0xFFFUL);
    mprotect(page, 8192, PROT_READ | PROT_WRITE | PROT_EXEC);
    memcpy(target, patch, 16); cw_flush(page, 8192);
    mprotect(page, 8192, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

typedef void (*fn_setcap)(void *, void *);
static fn_setcap g_orig;
static void *g_newstr;

static void cw_preview(void *str, char *out, int n)
{
    out[0] = 0;
    if (!str) return;
    int fd = open("/proc/self/mem", O_RDONLY);
    if (fd < 0) return;
    unsigned char b[128];
    ssize_t got = pread(fd, b, sizeof b, (off_t)(unsigned long)str);
    close(fd);
    if (got <= 0) return;
    int k = 0;
    for (int i = 0; i < got && k < n - 1; i++) {
        if (b[i] >= 0x20 && b[i] < 0x7f) out[k++] = (char)b[i];
        else if (k > 3) break;
    }
    out[k] = 0;
}

static unsigned long cw_target(void)
{
    char b[64] = {0};
    int fd = open(CW_TARGET, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof b - 1); close(fd);
    if (n <= 0) return 0;
    unsigned long v = 0;
    if (sscanf(b, "%lx", &v) != 1) return 0;
    return v;
}

static void cw_setcap(void *self, void *str)
{
    char prev[96]; cw_preview(str, prev, sizeof prev);
    unsigned long t = cw_target();
    cw_log("OnSetCaption self=%p str=%p text='%s' target=%lx%s", self, str, prev, t,
           (t && (unsigned long)self == t) ? " MATCH" : "");
    if (t && (unsigned long)self == t && g_newstr) {
        void *ns = ((void *(*)(const char *))g_newstr)("ANALOG");
        if (ns) { cw_log("substituted caption"); g_orig(self, ns); return; }
    }
    g_orig(self, str);
}

static pthread_t g_thr;
static void *cw_thread(void *arg)
{
    (void)arg;
    void *fn = dlsym((void *)0, "MxBindableMenuItem_OnSetCaption");
    g_newstr = dlsym((void *)0, "EwNewStringAnsi");
    cw_log("thread start, fn=%p newstr=%p", fn, g_newstr);
    if (fn && g_newstr && cw_hook(fn, (void *)cw_setcap, (void **)&g_orig))
        cw_log("hook installed");
    return NULL;
}
static int cw_init(void)
{
    if (!cw_is_ui()) return 0;
    cw_log("init");
    if (pthread_create(&g_thr, NULL, cw_thread, NULL) != 0) return -1;
    return 0;
}
static void cw_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "capwatch", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = cw_init, .exit = cw_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
