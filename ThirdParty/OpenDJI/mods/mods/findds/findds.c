/*
 * mod_findds — find the live DuStatusMenuUavSwitchItemMenuDataSource instance
 * and self-test the ANALOG row through the real object, inside the stock UI.
 *
 * Runs a forked child (so a wrong candidate cannot take the UI down):
 *   - scans its own rw memory for the class vtable pointer
 *     (__vmt_DuStatusMenuUavSwitchItemMenuDataSource),
 *   - for each candidate calls Size(ds), At(ds,0), At(ds,count) — the last one
 *     is answered by mod_analog_switch (ANALOG row) — with a SIGSEGV/SIGBUS
 *     guard, and writes the results to /data/local/tmp/odji/findds.log.
 *
 * Flag: /data/local/tmp/odji/findds-on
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
#include <sys/wait.h>
#include <setjmp.h>
#include <signal.h>

#include "../../api.h"

#define FD_DIR  "/data/local/tmp/odji"
#define FD_LOG  FD_DIR "/findds.log"
#define FD_FLAG FD_DIR "/findds-on"

static FILE *g_out;
static void fd_log(const char *fmt, ...)
{
    if (!g_out) g_out = fopen(FD_LOG, "a");
    if (!g_out) return;
    va_list ap; va_start(ap, fmt); vfprintf(g_out, fmt, ap); va_end(ap);
    fputc('\n', g_out); fflush(g_out);
}

static sigjmp_buf g_jmp;
static volatile sig_atomic_t g_guard;
static void fd_sig(int sig) { if (g_guard) siglongjmp(g_jmp, sig); _exit(2); }

typedef int   (*fn_size)(void *);
typedef void *(*fn_at)(void *, int);

static void *fd_guarded_call(void *fn, void *a, int b, int *ok, long *ret)
{
    (void)fn;
    *ok = 0; *ret = 0;
    g_guard = 1;
    int sig = sigsetjmp(g_jmp, 1);
    if (!sig) {
        typedef void *(*fn2)(void *, int);
        *ret = (long)((fn2)fn)(a, b);
        *ok = 1;
    }
    g_guard = 0;
    return NULL;
}

static int fd_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static int fd_scan(uint64_t want, uint64_t *hits, int maxhits)
{
    FILE *maps = fopen("/proc/self/maps", "r");
    if (!maps) return 0;
    int mem = open("/proc/self/mem", O_RDONLY);
    if (mem < 0) { fclose(maps); return 0; }
    unsigned char *buf = malloc(1 << 20);
    if (!buf) { close(mem); fclose(maps); return 0; }
    char line[512];
    int n = 0;
    while (n < maxhits && fgets(line, sizeof line, maps)) {
        unsigned long long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%llx-%llx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[1] != 'w' || hi <= lo || (hi - lo) > (64ULL << 20)) continue;
        unsigned long long off = lo;
        while (off < hi && n < maxhits) {
            size_t chunk = (size_t)((hi - off) > (1 << 20) ? (1 << 20) : (hi - off));
            ssize_t r = pread(mem, buf, chunk, (off_t)off);
            if (r <= 0) break;
            for (ssize_t i = 0; i + 8 <= r; i += 8) {
                uint64_t v; memcpy(&v, buf + i, 8);
                if (v == want) { hits[n++] = off + (unsigned long long)i; if (n >= maxhits) break; }
            }
            off += (unsigned long long)r;
        }
    }
    free(buf); close(mem); fclose(maps);
    return n;
}

static void fd_child(void)
{
    struct sigaction sa; memset(&sa, 0, sizeof sa);
    sa.sa_handler = fd_sig; sigemptyset(&sa.sa_mask); sa.sa_flags = SA_NODEFER;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGILL, &sa, NULL);

    uint64_t desc = (uint64_t)(uintptr_t)dlsym((void *)0, "__vmt_DuStatusMenuUavSwitchItemMenuDataSource");
    fn_size size = (fn_size)(uintptr_t)dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    fn_at at = (fn_at)(uintptr_t)dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_At");
    fd_log("desc=0x%llx size=%p at=%p", (unsigned long long)desc, size, at);
    if (!desc || !at || !size) { _exit(3); }

    uint64_t hits[8]; int n = fd_scan(desc, hits, 8);
    fd_log("candidates=%d", n);
    for (int i = 0; i < n; i++) {
        unsigned long long cand = hits[i];
        fd_log("cand[%d]=0x%llx", i, cand);
        int ok = 0; long ret = 0;
        fd_guarded_call((void *)size, (void *)(uintptr_t)cand, 0, &ok, &ret);
        fd_log("  Size ok=%d ret=%ld", ok, ok ? ret : -1L);
        if (!ok) continue;
        ok = 0; ret = 0;
        fd_guarded_call((void *)at, (void *)(uintptr_t)cand, 0, &ok, &ret);
        fd_log("  At(0) ok=%d ret=0x%lx", ok, ok ? ret : 0UL);
        if (!ok) continue;
        ok = 0; ret = 0;
        fd_guarded_call((void *)at, (void *)(uintptr_t)cand, 10, &ok, &ret);
        fd_log("  At(10) ok=%d item=0x%lx", ok, ok ? ret : 0UL);  /* ANALOG row */
    }
    fd_log("done");
    _exit(0);
}

static void *fd_thread(void *arg)
{
    (void)arg;
    sleep(3);
    pid_t pid = fork();
    if (pid == 0) { fd_child(); _exit(1); }
    if (pid > 0) {
        int st = 0;
        waitpid(pid, &st, 0);
        fd_log("child exit status=%d%s", WIFEXITED(st) ? WEXITSTATUS(st) : -1,
               WIFSIGNALED(st) ? " (signal)" : "");
    }
    return NULL;
}

static pthread_t g_thr;
static int fd_init(void)
{
    if (!fd_is_ui()) return 0;
    if (!odji_flag_enabled(FD_FLAG)) return 0;
    fd_log("init pid=%d", (int)getpid());
    if (pthread_create(&g_thr, NULL, fd_thread, NULL) != 0) return -1;
    return 0;
}
static void fd_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "findds", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = fd_init, .exit = fd_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
