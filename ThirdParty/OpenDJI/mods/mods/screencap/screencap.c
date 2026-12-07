/*
 * mod_screencap — in-process screen capture for the goggles UI.
 *
 * The stock UI maps its scanout DMA-buffers as many small "dmabuf"/"ion" VMAs.
 * Those mappings cannot be read from outside (/proc/pid/mem returns EIO), so a
 * helper thread inside the UI process coalesces the VMAs, picks a non-blank
 * frame and writes it to /data/local/tmp/odji/screencap.bin.
 *
 * Request:  touch /data/local/tmp/odji/screencap-req
 * Output:   screencap.bin (BGRA 1920x1080, 7680 or 8192 stride) + screencap.meta
 * Log:      /data/local/tmp/odji/screencap.log
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>

#include "../../api.h"

#define SC_DIR   "/data/local/tmp/odji"
#define SC_LOG   SC_DIR "/screencap.log"
#define SC_REQ   SC_DIR "/screencap-req"
#define SC_OUT   SC_DIR "/screencap.bin"
#define SC_META  SC_DIR "/screencap.meta"

#define FRAME_LINEAR  0x7E9000u   /* 1920*1080*4 */
#define FRAME_STRIDE  0x870000u   /* 8192*1080 */

static void sc_log(const char *fmt, ...)
{
    FILE *f = fopen(SC_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int sc_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static int sc_blank(const uint8_t *p, size_t n)
{
    size_t cnt = 0;
    for (size_t i = 0; i < n; i++) if (p[i]) cnt++;
    return cnt < 64;
}

struct run { unsigned long lo, hi; };
#define MAX_RUNS 32

static int sc_runs(struct run *runs, int max)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    int n = 0;
    int have = 0;
    struct run cur = {0, 0};
    while (fgets(line, sizeof line, f)) {
        if (!strstr(line, "dmabuf") && !strstr(line, "ion") && !strstr(line, "gralloc")) continue;
        unsigned long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' && perms[0] != 'r') continue;
        if (have && lo == cur.hi) { cur.hi = hi; }
        else {
            if (have && n < max) runs[n++] = cur;
            cur.lo = lo; cur.hi = hi; have = 1;
        }
    }
    if (have && n < max) runs[n++] = cur;
    fclose(f);
    return n;
}

static int sc_dump_one(const char *path, const uint8_t *p, size_t sz)
{
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return -1;
    size_t done = 0;
    while (done < sz) {
        ssize_t w = write(fd, p + done, sz - done > (1 << 16) ? (1 << 16) : sz - done);
        if (w <= 0) break;
        done += (size_t)w;
    }
    close(fd);
    return done == sz ? 0 : -1;
}

static int sc_capture_all(void)
{
    struct run runs[MAX_RUNS];
    int n = sc_runs(runs, MAX_RUNS);
    sc_log("capture-all: %d runs", n);
    FILE *mf = fopen(SC_DIR "/frames-all.meta", "w");
    int idx = 0;
    for (int i = 0; i < n && idx < 8; i++) {
        unsigned long sz = runs[i].hi - runs[i].lo;
        unsigned long fsz; int stride;
        if (sz % 0x384000UL == 0) { fsz = 0x384000UL; stride = 1280; }
        else if (sz % 0x7e9000UL == 0) { fsz = 0x7e9000UL; stride = 1920; }
        else if (sz % 0x870000UL == 0) { fsz = 0x870000UL; stride = 8192; }
        else continue;
        for (unsigned long off = 0; off + fsz <= sz && idx < 8; off += fsz) {
            const uint8_t *p = (const uint8_t *)(runs[i].lo + off);
            char path[128];
            snprintf(path, sizeof path, SC_DIR "/frames-r%d.bin", idx);
            if (sc_dump_one(path, p, fsz) == 0) {
                if (mf) fprintf(mf, "r%d addr=0x%lx size=0x%lx stride=%d\n",
                                idx, runs[i].lo + off, fsz, stride);
                idx++;
            }
        }
    }
    if (mf) fclose(mf);
    sc_log("capture-all: wrote %d frames", idx);
    return idx > 0 ? 0 : -1;
}

static int sc_capture(void)
{
    struct run runs[MAX_RUNS];
    int n = sc_runs(runs, MAX_RUNS);
    sc_log("capture: %d dmabuf runs", n);
    if (n <= 0) return -1;
    const uint8_t *best = NULL;
    size_t best_sz = 0;
    int best_stride = 0;
    unsigned long best_addr = 0;
    for (int i = 0; i < n; i++) {
        unsigned long sz = runs[i].hi - runs[i].lo;
        if (sz < FRAME_LINEAR) continue;
        size_t fsz = (sz >= FRAME_STRIDE) ? FRAME_STRIDE : FRAME_LINEAR;
        int stride = (sz >= FRAME_STRIDE) ? 8192 : 7680;
        for (unsigned long off = 0; off + fsz <= sz; off += fsz) {
            const uint8_t *p = (const uint8_t *)(runs[i].lo + off);
            if (!sc_blank(p, 1 << 16)) {
                best = p; best_sz = fsz; best_stride = stride; best_addr = runs[i].lo + off;
                break;
            }
        }
        if (best) break;
    }
    if (!best) { sc_log("capture: all blank"); return -1; }
    int fd = open(SC_OUT, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) { sc_log("capture: open out failed"); return -1; }
    size_t done = 0;
    while (done < best_sz) {
        ssize_t w = write(fd, best + done, best_sz - done > (1 << 16) ? (1 << 16) : best_sz - done);
        if (w <= 0) break;
        done += (size_t)w;
    }
    close(fd);
    fd = open(SC_META, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) {
        char b[160];
        int l = snprintf(b, sizeof b, "addr=0x%lx size=0x%zx stride=%d\n", best_addr, best_sz, best_stride);
        write(fd, b, (size_t)l); close(fd);
    }
    sc_log("capture: OK addr=0x%lx size=0x%zx stride=%d written=%zu", best_addr, best_sz, best_stride, done);
    return 0;
}

static void *sc_thread(void *arg)
{
    (void)arg;
    sc_log("thread start pid=%d", (int)getpid());
    for (;;) {
        usleep(150000);
        struct stat st;
        if (stat(SC_REQ, &st) != 0) continue;
        if (stat(SC_DIR "/screencap-all", &st) == 0) sc_capture_all();
        else sc_capture();
        unlink(SC_REQ);
    }
    return NULL;
}

static pthread_t g_thr;
static int sc_init(void)
{
    if (!sc_is_ui()) return 0;
    sc_log("init");
    if (pthread_create(&g_thr, NULL, sc_thread, NULL) != 0) return -1;
    return 0;
}
static void sc_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "screencap", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = sc_init, .exit = sc_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
