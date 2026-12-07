/*
 * mod_selftest — in-process self-test for the ANALOG row work.
 *
 * Runs a helper thread inside the (stock) dji_glasses process:
 *   1. scans its own rw memory for the class descriptor pointers of
 *      DuStatusMenuUavSwitchItemMenuDataSource and CoreRoot, giving candidate
 *      object addresses without ptrace or the UI;
 *   2. with a SIGSEGV/SIGBUS guard, calls Size()/At() on the data-source
 *      candidates and DriveKeyboardHitting() on the CoreRoot candidates;
 *   3. optionally replays key events from /data/local/tmp/odji/selftest.cmd
 *      ("k <evdev-code> <action>") so the status menu can be opened by
 *      software for verification.
 *
 * Flag: /data/local/tmp/odji/selftest-on    Log: /data/local/tmp/odji/selftest.log
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <sys/mman.h>

#include "../../api.h"

#define ST_DIR  "/data/local/tmp/odji"
#define ST_LOG  ST_DIR "/selftest.log"
#define ST_FLAG ST_DIR "/selftest-on"
#define ST_CMD  ST_DIR "/selftest.cmd"

static jmp_buf g_jmp;
static volatile int g_guard;

static void st_log(const char *fmt, ...)
{
    FILE *f = fopen(ST_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static void st_sig(int sig)
{
    st_log("caught signal %d guard=%d", sig, g_guard);
    if (g_guard) siglongjmp(g_jmp, sig);
    _exit(1);
}

static int st_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

/* scan own rw memory for an 8-byte value; return hits */
static int st_scan(uint64_t want, uint64_t *hits, int maxhits)
{
    FILE *maps = fopen("/proc/self/maps", "r");
    if (!maps) return 0;
    int mem = open("/proc/self/mem", O_RDONLY);
    if (mem < 0) { fclose(maps); return 0; }
    uint8_t *buf = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED) { close(mem); fclose(maps); return 0; }
    char line[512];
    int n = 0;
    while (n < maxhits && fgets(line, sizeof line, maps)) {
        unsigned long long start = 0, end = 0;
        char perms[8] = {0};
        if (sscanf(line, "%llx-%llx %7s", &start, &end, perms) != 3) continue;
        if (perms[1] != 'w' || end <= start || (end - start) > (64ULL << 20)) continue;
        st_log("scan region %llx-%llx", start, end);
        for (unsigned long long off = start; off < end && n < maxhits; ) {
            size_t chunk = (size_t)((end - off) > (1 << 20) ? (1 << 20) : (end - off));
            ssize_t r = pread(mem, buf, chunk, (off_t)off);
            if (r <= 0) break;
            for (ssize_t i = 0; i + 8 <= r; i += 8) {
                uint64_t v; memcpy(&v, buf + i, 8);
                if (v == want) { hits[n++] = off + (unsigned long long)i; if (n >= maxhits) break; }
            }
            off += (unsigned long long)r;
        }
    }
    munmap(buf, 1 << 20);
    close(mem);
    fclose(maps);
    return n;
}

typedef int   (*fn_size)(void *);
typedef void *(*fn_at)(void *, int);
typedef long  (*fn_drive)(void *, int, int, int);

static void *st_try(void *(*fn)(void *), void *arg, int *ok)
{
    static void *ret;
    int sig = sigsetjmp(g_jmp, 1);
    g_guard = 1;
    if (!sig) ret = fn(arg);
    g_guard = 0;
    *ok = (sig == 0);
    return ret;
}

struct at_args { fn_at fn; void *ds; int index; void *item; };

static void *at_thread_fn(void *p)
{
    struct at_args *a = (struct at_args *)p;
    a->item = a->fn(a->ds, a->index);
    return NULL;
}

static void *st_at_try(fn_at fn, void *ds, int index, int *ok)
{
    struct at_args a = { fn, ds, index, NULL };
    return st_try(at_thread_fn, &a, ok);
}

static void *st_size_try(fn_size fn, void *ds, int *ok)
{
    struct size_args { fn_size fn; void *ds; } a = { fn, ds };
    struct size_thread { struct size_args a; } args = { a };
    (void)args;
    /* simple wrapper via nested function is not portable; inline */
    struct size_call { fn_size fn; void *ds; } call = { fn, ds };
    static struct size_call *cp;
    cp = &call;
    struct at_args2 { int dummy; } d2; (void)d2;
    int sig = sigsetjmp(g_jmp, 1);
    g_guard = 1;
    int r = 0;
    if (!sig) r = fn(ds);
    g_guard = 0;
    *ok = (sig == 0);
    return (void *)(long)r;
}

struct drive_args { fn_drive fn; void *root; int code, action; };

static void *drive_thread_fn(void *p)
{
    struct drive_args *a = (struct drive_args *)p;
    a->fn(a->root, a->code, 0, a->action);
    return NULL;
}

static void *st_drive_try(fn_drive fn, void *root, int code, int action, int *ok)
{
    struct drive_args a = { fn, root, code, action };
    return st_try(drive_thread_fn, &a, ok);
}

static uint64_t st_sym(const char *n) { return (uint64_t)(uintptr_t)dlsym((void *)0, n); }

static void st_run_cmds(fn_drive drive, void *root)
{
    FILE *f = fopen(ST_CMD, "r");
    if (!f) { st_log("no selftest.cmd"); return; }
    char line[128];
    while (fgets(line, sizeof line, f)) {
        int code = 0, action = 1;
        if (line[0] == 'k') {
            if (sscanf(line + 1, "%d %d", &code, &action) < 1) continue;
            int ok = 0;
            st_drive_try(drive, root, code, 1, &ok);
            usleep(60000);
            st_drive_try(drive, root, code, 0, &ok);
            st_log("key %d ok=%d", code, ok);
            usleep(400000);
        }
    }
    fclose(f);
}

static void *st_thread(void *arg)
{
    (void)arg;
    st_log("selftest start pid=%d", (int)getpid());
    struct sigaction sa; memset(&sa, 0, sizeof sa);
    sa.sa_handler = st_sig; sigemptyset(&sa.sa_mask); sa.sa_flags = SA_NODEFER;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGILL, &sa, NULL);
    sleep(3);

    uint64_t ds_desc = st_sym("__vmt_DuStatusMenuUavSwitchItemMenuDataSource");
    uint64_t root_desc = st_sym("__vmt_CoreRoot");
    fn_size size = (fn_size)(uintptr_t)dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    fn_at at = (fn_at)(uintptr_t)dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_At");
    fn_drive drive = (fn_drive)(uintptr_t)dlsym((void *)0, "CoreRoot_DriveKeyboardHitting");
    st_log("ds_desc=0x%llx root_desc=0x%llx size=%p at=%p drive=%p",
           (unsigned long long)ds_desc, (unsigned long long)root_desc, size, at, drive);
    if (!ds_desc || !at) { st_log("symbols missing"); return NULL; }

    /* 1) data source candidates */
    uint64_t hits[16]; int n = st_scan(ds_desc, hits, 16);
    st_log("ds candidates=%d", n);
    void *ds = NULL;
    for (int i = 0; i < n; i++) {
        uint64_t cand = hits[i];
        st_log("ds cand[%d]=0x%llx", i, (unsigned long long)cand);
        if (!ds) {
            int ok = 0;
            void *sz = st_size_try(size, (void *)(uintptr_t)cand, &ok);
            st_log("  Size(0x%llx) ok=%d ret=%ld", (unsigned long long)cand, ok, (long)sz);
            if (ok && size) ds = (void *)(uintptr_t)cand;
        }
    }
    if (ds) {
        int ok = 0;
        void *item = st_at_try(at, ds, 0, &ok);
        st_log("At(ds,0) ok=%d item=%p", ok, item);
        ok = 0;
        void *item2 = st_at_try(at, ds, 1000, &ok);   /* our hook answers index==count */
        st_log("At(ds,big) ok=%d item=%p (ANALOG row)", ok, item2);
    }

    /* 2) CoreRoot candidates for key injection */
    n = st_scan(root_desc, hits, 16);
    st_log("root candidates=%d", n);
    void *root = NULL;
    for (int i = 0; i < n && !root; i++) {
        st_log("root cand[%d]=0x%llx", i, (unsigned long long)hits[i]);
        if (!drive) continue;
        /* validate with a harmless Enter press pair */
        int ok = 0;
        st_drive_try(drive, (void *)(uintptr_t)hits[i], 28, 1, &ok);
        usleep(50000);
        st_drive_try(drive, (void *)(uintptr_t)hits[i], 28, 0, &ok);
        if (ok) { root = (void *)(uintptr_t)hits[i]; st_log("root valid=0x%llx", (unsigned long long)hits[i]); }
        usleep(200000);
    }
    if (root) st_run_cmds(drive, root);
    st_log("selftest done");
    return NULL;
}

static pthread_t g_thr;

static int st_init(void)
{
    if (!st_is_ui()) return 0;
    if (!odji_flag_enabled(ST_FLAG)) return 0;
    st_log("init");
    if (pthread_create(&g_thr, NULL, st_thread, NULL) != 0) return -1;
    return 0;
}
static void st_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "selftest", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = st_init, .exit = st_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
