/*
 * mod_pushhook — capture what the stock UI actually submits to the display.
 *
 * Installs a single-instruction detour (B veneer, atomic 4-byte store — the
 * technique natartos uses) on duss_hal_display_push_frame.  Every push is
 * logged (plane id + buffer pointer + mapped extent); on request it copies the
 * last pushed buffer of each plane into /data/local/tmp/odji/push-pN.bin.
 *
 * This tells us which plane carries the UI and gives us true screenshots of it.
 *
 * Request:  touch /data/local/tmp/odji/pushcap-req
 * Log:      /data/local/tmp/odji/pushhook.log
 * Output:   push-pN.bin + push.meta
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>

#include "../../api.h"

#define PH_DIR  "/data/local/tmp/odji"
#define PH_LOG  PH_DIR "/pushhook.log"
#define PH_REQ  PH_DIR "/pushcap-req"
#define PH_META PH_DIR "/push.meta"

#define FRAME_LINEAR 0x7E9000u
#define FRAME_STRIDE 0x870000u
#define MAX_PLANES 8

typedef int (*push_fn)(void *, int, void *);
static push_fn g_real;

struct plane_info {
    void *buf;
    unsigned int n;
    unsigned long long last_seq;
};
static struct plane_info g_planes[MAX_PLANES];
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static int g_inited;

static void ph_log(const char *fmt, ...)
{
    FILE *f = fopen(PH_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int ph_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static void ph_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64) __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

static long ph_munmap(void *a, long l)
{
    register long x0 __asm__("x0") = (long)a; register long x1 __asm__("x1") = l;
    register long x8 __asm__("x8") = 215;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x8) : "memory");
    return x0;
}

static void *ph_map_near(unsigned long near)
{
    static const long deltas[] = { -0x200000L, 0x200000L, -0x2000000L, 0x2000000L, -0x6000000L, 0x6000000L };
    for (int i = 0; i < 6; i++) {
        unsigned long hint = (near + (unsigned long)deltas[i]) & ~0xFFFUL;
        void *p = mmap((void *)hint, 0x1000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (p == MAP_FAILED) continue;
        long off = (long)((unsigned long)p - near);
        if (off > -0x7000000L && off < 0x7000000L) return p;
        ph_munmap(p, 0x1000);
    }
    return NULL;
}

/* single-instruction detour: B <veneer>; veneer = ldr x16,#8; br x16; .quad hook */
static int ph_install_detour(void *target, void *hook)
{
    unsigned int *t = (unsigned int *)target;
    unsigned int insn0 = t[0];
    void *stub = ph_map_near((unsigned long)target);
    if (!stub) { ph_log("detour: no stub in range"); return 0; }
    unsigned int *s = (unsigned int *)stub;
    int i = 0;
    /* call-original trampoline lives at stub start (unused in this hook) */
    s[i++] = insn0;
    s[i++] = 0x58000050; s[i++] = 0xD61F0200;
    *(unsigned long *)&s[i] = (unsigned long)target + 4; i += 2;
    unsigned int *veneer = &s[i];
    s[i++] = 0x58000050; s[i++] = 0xD61F0200;
    *(unsigned long *)&s[i] = (unsigned long)hook; i += 2;
    __asm__ volatile("dsb ish" ::: "memory");
    ph_flush(stub, (unsigned long)i * 4);

    long off = (long)((unsigned long)veneer - (unsigned long)target);
    if (off <= -0x8000000L || off >= 0x8000000L) { ph_log("detour: veneer out of range"); return 0; }
    unsigned int b_insn = 0x14000000u | (((unsigned int)(off >> 2)) & 0x03FFFFFFu);

    unsigned long page = (unsigned long)target & ~0xFFFUL;
    if (mprotect((void *)page, 0x1000, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) {
        ph_log("detour: mprotect failed"); return 0;
    }
    __atomic_store_n(t, b_insn, __ATOMIC_RELEASE);
    ph_flush(target, 4);
    mprotect((void *)page, 0x1000, PROT_READ | PROT_EXEC);
    return 1;
}

/* find the contiguous mapped extent that contains ptr (max len) */
static unsigned long ph_extent(void *ptr, unsigned long want)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    unsigned long lo = 0, hi = 0, best = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned long a = 0, b = 0;
        if (sscanf(line, "%lx-%lx", &a, &b) != 2) continue;
        if ((unsigned long)ptr >= a && (unsigned long)ptr < b) { lo = a; hi = b; break; }
    }
    fclose(f);
    if (!lo) return 0;
    unsigned long avail = hi - (unsigned long)ptr;
    best = avail < want ? avail : want;
    return best;
}

static void ph_dump_plane(int plane)
{
    void *buf = g_planes[plane].buf;
    if (!buf) return;
    unsigned long want = ph_extent(buf, FRAME_STRIDE);
    if (want < 4096) return;
    char path[128];
    snprintf(path, sizeof path, PH_DIR "/push-p%d.bin", plane);
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return;
    size_t done = 0;
    while (done < want) {
        size_t chunk = want - done > (1 << 16) ? (1 << 16) : want - done;
        ssize_t w = write(fd, (char *)buf + done, chunk);
        if (w <= 0) break;
        done += (size_t)w;
    }
    close(fd);
    FILE *mf = fopen(PH_META, "a");
    if (mf) { fprintf(mf, "plane=%d buf=%p wrote=%zu\n", plane, buf, done); fclose(mf); }
    ph_log("dump plane %d buf=%p wrote=%zu", plane, buf, done);
}

int duss_hal_display_push_frame(void *handle, int plane, void *buf)
{
    if (plane >= 0 && plane < MAX_PLANES) {
        pthread_mutex_lock(&g_lock);
        g_planes[plane].buf = buf;
        g_planes[plane].n++;
        g_planes[plane].last_seq++;
        pthread_mutex_unlock(&g_lock);
    }
    return g_real ? g_real(handle, plane, buf) : 0;
}

/* Replace every 8-byte slot in writable memory that holds `real` with `hook`.
 * This catches GOT/PLT entries of the consumers (libdisp_eng and friends) even
 * when the real function entry is reached through them. */
static int ph_patch_pointers(void *real, void *hook)
{
    int patched = 0;
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    int mem = open("/proc/self/mem", O_RDWR);
    char line[512];
    uint8_t *buf = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED) { if (mem >= 0) close(mem); fclose(f); return 0; }
    while (fgets(line, sizeof line, f)) {
        unsigned long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        unsigned long sz = hi - lo;
        if (sz == 0 || sz > (64UL << 20)) continue;
        for (unsigned long off = 0; off < sz; ) {
            size_t chunk = sz - off > (1 << 20) ? (1 << 20) : (size_t)(sz - off);
            ssize_t r = mem >= 0 ? pread(mem, buf, chunk, (off_t)(lo + off)) : -1;
            if (r <= 0) break;
            for (ssize_t i = 0; i + 8 <= r; i += 8) {
                if (*(void **)(buf + i) == real) {
                    if (mem >= 0 && pwrite(mem, &hook, 8, (off_t)(lo + off + (unsigned long)i)) == 8) patched++;
                }
            }
            off += (unsigned long)r;
        }
    }
    munmap(buf, 1 << 20);
    if (mem >= 0) close(mem);
    fclose(f);
    return patched;
}

static void *ph_thread(void *arg)
{
    (void)arg;
    ph_log("thread start pid=%d", (int)getpid());
    sleep(2);
    void *fn = dlsym((void *)0, "duss_hal_display_push_frame");
    if (!fn) { ph_log("push_frame symbol missing"); return NULL; }
    g_real = (push_fn)fn;
    int gots = ph_patch_pointers(fn, (void *)duss_hal_display_push_frame);
    ph_log("pointer slots patched=%d real=%p", gots, fn);
    if (!ph_install_detour(fn, (void *)duss_hal_display_push_frame)) { ph_log("detour failed"); return NULL; }
    g_inited = 1;
    ph_log("detour installed real=%p", fn);
    for (;;) {
        usleep(150000);
        struct stat st;
        if (stat(PH_REQ, &st) != 0) continue;
        for (int p = 0; p < MAX_PLANES; p++) ph_dump_plane(p);
        unlink(PH_REQ);
    }
    return NULL;
}

static pthread_t g_thr;
static int ph_init(void)
{
    if (!ph_is_ui()) return 0;
    ph_log("init");
    if (pthread_create(&g_thr, NULL, ph_thread, NULL) != 0) return -1;
    return 0;
}
static void ph_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "pushhook", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = ph_init, .exit = ph_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
