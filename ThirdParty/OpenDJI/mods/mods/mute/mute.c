/* mod_mute — silence the goggles' key-press prompt sounds from inside the UI.
 * Strategy: (1) no-op the UI sound-effect play entry points, (2) try to set the
 * system volume-track level to 0 through the stock volume event class.
 * Log: /data/local/tmp/odji/mute.log */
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

#define MU_LOG "/data/local/tmp/odji/mute.log"

static void mu_log(const char *fmt, ...)
{
    FILE *f = fopen(MU_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int mu_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static void mu_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

static void mu_branch(uint8_t out[16], void *target)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8);
    memcpy(out + 8, &target, 8);
}

static int mu_relocate(uint32_t *insn, unsigned long from_pc, unsigned long to_pc)
{
    uint32_t w = *insn;
    if ((w & 0x9F000000u) == 0x90000000u) {
        unsigned long base = from_pc & ~0xFFFUL;
        unsigned long target = base + (((long)((w >> 5) & 0x7FFFF)) << 12);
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

static int mu_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16];
    memcpy(saved, target, 16);
    uint32_t insns[4];
    memcpy(insns, saved, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    for (int i = 0; i < 4; i++) {
        if (mu_relocate(&insns[i], (unsigned long)target + i * 4, (unsigned long)tramp + i * 4) < 0) {
            mu_log("hook %p: unsupported prologue", target); munmap(tramp, 4096); return 0;
        }
    }
    mu_branch((uint8_t *)tramp + 16, (void *)((unsigned long)target + 16));
    memcpy(tramp, insns, 16);
    uint8_t patch[16];
    mu_branch(patch, hook);
    size_t pg = ((unsigned long)target) & 0xFFF;
    void *page = (void *)(((unsigned long)target) & ~0xFFFUL);
    mprotect(page, 8192, PROT_READ | PROT_WRITE | PROT_EXEC);
    memcpy(target, patch, 16);
    mu_flush(page, 8192);
    mprotect(page, 8192, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

static void mu_play_stub(void *a, void *b, void *c, void *d) { (void)a; (void)b; (void)c; (void)d; }

static void *mu_thread(void *arg)
{
    (void)arg;
    mu_log("thread start pid=%d", (int)getpid());
    void *play = dlsym((void *)0, "MxAudioSoundEffect_Play");
    void *dev_play = dlsym((void *)0, "DuAudioDevice_Play");
    void *t1 = 0, *t2 = 0;
    if (play) { int ok = mu_hook(play, (void *)mu_play_stub, &t1); mu_log("MxAudioSoundEffect_Play hook=%d", ok); }
    if (dev_play) { int ok = mu_hook(dev_play, (void *)mu_play_stub, &t2); mu_log("DuAudioDevice_Play hook=%d", ok); }
    mu_log("sound-effect hooks active; skipping volume-setter (unsafe)");
    return NULL;
}

static pthread_t g_thr;
static int mu_init(void)
{
    if (!mu_is_ui()) return 0;
    mu_log("init");
    if (pthread_create(&g_thr, NULL, mu_thread, NULL) != 0) return -1;
    return 0;
}
static void mu_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "mute", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = mu_init, .exit = mu_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
