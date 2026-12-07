/*
 * mod_keylog — observe-only inline hooks on the EW input entry points.
 *
 * Logs every key/touch event that reaches EwBspKeyEventProcess /
 * EwBspTouchEventProcess (arg pointers, key code / value when they look sane),
 * so we can tell whether synthetic evdev writes actually reach the UI.
 * Pass-through only: the original functions run via a trampoline.
 *
 * Log: /data/local/tmp/odji/keylog.log
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/mman.h>

#include "../../api.h"

#define KL_DIR  "/data/local/tmp/odji"
#define KL_LOG  KL_DIR "/keylog.log"
#define KL_FLAG KL_DIR "/keylog-on"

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

static void kl_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

static void kl_branch(uint8_t out[16], void *t)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8); memcpy(out + 8, &t, 8);
}

static int kl_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16]; memcpy(saved, target, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) return 0;
    memcpy(tramp, saved, 16);
    kl_branch((uint8_t *)tramp + 16, (uint8_t *)target + 16);
    kl_flush(tramp, 32);
    unsigned long page = (unsigned long)target & ~4095UL;
    if (mprotect((void *)page, 4096, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) return 0;
    kl_branch((uint8_t *)target, hook);
    kl_flush(target, 16);
    mprotect((void *)page, 4096, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}

typedef long (*fn_proc)(void *, void *, void *, void *);
static fn_proc g_key, g_touch;
static long g_key_calls;
typedef long (*fn_drive)(void *, int, int, int);
static fn_drive g_drive;

static long kl_drive(void *root, int code, int a2, int action)
{
    kl_log("DRIVE root=%p code=%d a2=%d action=%d", root, code, a2, action);
    return g_drive ? g_drive(root, code, a2, action) : -1;
}

static long kl_key(void *a0, void *a1, void *a2, void *a3)
{
    char d1[100] = "?", d2[100] = "?";
    if (a1) {
        unsigned char *p = (unsigned char *)a1;
        int n = 0;
        for (int i = 0; i < 16 && n < 90; i++) n += snprintf(d1 + n, sizeof d1 - n, "%02x", p[i]);
    }
    if (a2) {
        unsigned char *p = (unsigned char *)a2;
        int n = 0;
        for (int i = 0; i < 8 && n < 90; i++) n += snprintf(d2 + n, sizeof d2 - n, "%02x", p[i]);
    }
    long r = g_key ? g_key(a0, a1, a2, a3) : 0;
    kl_log("key a1=[%s] a2=[%s] ret=%ld out=%d", d1, d2, r, a3 ? *(int *)a3 : -1);
    return r;
}
static long kl_touch(void *a0, void *a1, void *a2, void *a3)
{
    kl_log("touch %p %p %p %p", a0, a1, a2, a3);
    return g_touch ? g_touch(a0, a1, a2, a3) : 0;
}

static void *kl_thread(void *arg)
{
    (void)arg;
    kl_log("thread start pid=%d", (int)getpid());
    /* Only the final consumer is hooked: hooking the BSP entry points proved
     * unsafe (the 16-byte patch of a hot function can catch another thread
     * mid-patch and there are aliases).  DriveKeyboardHitting is called once per
     * real key press, so it is a safe observation point. */
    (void)kl_key; (void)kl_touch;
    void *drive_fn = dlsym((void *)0, "CoreRoot_DriveKeyboardHitting");
    if (drive_fn && kl_hook(drive_fn, (void *)kl_drive, (void **)&g_drive)) kl_log("drive hooked %p", drive_fn);
    return NULL;
}

static pthread_t g_thr;
static int kl_init(void)
{
    if (!kl_is_ui()) return 0;
    if (!odji_flag_enabled(KL_FLAG)) return 0;
    kl_log("init");
    if (pthread_create(&g_thr, NULL, kl_thread, NULL) != 0) return -1;
    return 0;
}
static void kl_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "keylog", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = kl_init, .exit = kl_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
