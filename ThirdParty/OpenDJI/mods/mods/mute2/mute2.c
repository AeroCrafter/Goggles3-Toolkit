/* mod_mute2 — silence the key-press prompt sounds without risky code patches.
 *
 * Strategy: overwrite ONLY the first 4 bytes of each sound-play entry point
 * with a single B instruction that jumps to a small thunk page mapped within
 * +/-128 MB of the target.  The thunk contains an absolute branch to our stub
 * (which just returns).  Unlike a 16-byte entry patch this cannot corrupt a
 * neighbouring short function.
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

#define M2_LOG "/data/local/tmp/odji/mute2.log"

static void m2_log(const char *fmt, ...)
{
    FILE *f = fopen(M2_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static int m2_is_ui(void)
{
    char comm[32] = {0}; FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}
static void m2_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

static void *m2_thunk_near(unsigned long target, void *stub)
{
    /* find a free page within B range (+/-128 MB) of target */
    for (long step = 0; step < 128; step++) {
        for (int sign = -1; sign <= 1; sign += 2) {
            unsigned long hint = (target & ~0xFFFFFUL) + (unsigned long)(sign * step * 0x100000L);
            void *p = mmap((void *)hint, 4096, PROT_READ | PROT_WRITE | PROT_EXEC,
                           MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) continue;
            long d = (long)p - (long)target;
            if (d > -(127L << 20) && d < (127L << 20)) {
                uint8_t *c = (uint8_t *)p;
                uint32_t ld = 0x58000050u, br = 0xD61F0200u;
                memcpy(c, &ld, 4); memcpy(c + 4, &br, 4); memcpy(c + 8, &stub, 8);
                m2_flush(p, 64);
                return p;
            }
            munmap(p, 4096);
        }
    }
    return NULL;
}

static int m2_hook4(void *target, void *stub)
{
    void *thunk = m2_thunk_near((unsigned long)target, stub);
    if (!thunk) { m2_log("no thunk near %p", target); return 0; }
    long delta = (long)thunk - (long)target;
    if (delta & 3) return 0;
    if (delta < -(1L << 27) || delta >= (1L << 27)) return 0;
    uint32_t b = 0x14000000u | (uint32_t)((delta >> 2) & 0x03FFFFFFu);
    void *page = (void *)((unsigned long)target & ~0xFFFUL);
    if (mprotect(page, 8192, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) {
        m2_log("mprotect failed for %p", target); return 0;
    }
    memcpy(target, &b, 4);
    m2_flush(page, 8192);
    mprotect(page, 8192, PROT_READ | PROT_EXEC);
    m2_log("hooked %p -> thunk %p", target, thunk);
    return 1;
}

static void m2_stub(void) { }

static void *m2_thread(void *arg)
{
    (void)arg;
    m2_log("thread start pid=%d", (int)getpid());
    const char *names[] = { "MxAudioSoundEffect_Play", "DuAudioDevice_Play" };
    for (int i = 0; i < 2; i++) {
        void *fn = dlsym((void *)0, names[i]);
        m2_log("%s=%p", names[i], fn);
        if (fn) m2_hook4(fn, (void *)m2_stub);
    }
    return NULL;
}
static pthread_t g_thr;
static int m2_init(void)
{
    if (!m2_is_ui()) return 0;
    m2_log("init");
    if (pthread_create(&g_thr, NULL, m2_thread, NULL) != 0) return -1;
    return 0;
}
static void m2_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "mute2", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = m2_init, .exit = m2_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
