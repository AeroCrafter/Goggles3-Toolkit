/*
 * mod_reverse_view — Mac -> Goggles3 reverse screen cast overlay.
 *
 * The Mac app captures a 640x360 BGRA frame, prepends a 64-byte header and
 * pushes it to /data/local/tmp/odji/reverse-canvas.bin.  This mod discovers
 * the same 1920x1080 dmabuf surfaces as mod_sdr_view, 2x upscales the frame
 * into a centered 1280x720 rectangle and asks display-hook to repush.
 *
 * Gated by /data/local/tmp/odji/reverse-on.  It yields to the analog overlay
 * while /data/local/tmp/odji/analog-on exists.
 *
 * MIT licensed, original code for Goggles3-Toolkit.
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>
#include <pthread.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <dlfcn.h>

#include "../../api.h"

#define RV_FRAME_W      1920
#define RV_FRAME_H      1080
#define RV_FRAME_BYTES  ((size_t)RV_FRAME_W * RV_FRAME_H * 4u)
#define RV_MAX_SURF     8
#define RV_CANVAS_W     640u
#define RV_CANVAS_H     360u
#define RV_MAGIC        0x43564552u /* "REVC" */

#define RV_DIR          "/data/local/tmp/odji"
#define RV_CANVAS_PATH  RV_DIR "/reverse-canvas.bin"
#define RV_ON           RV_DIR "/reverse-on"
#define RV_ANALOG_ON    RV_DIR "/analog-on"
#define RV_LOG_PATH     RV_DIR "/reverse-view.log"

typedef struct {
    uint32_t magic;
    uint32_t w;
    uint32_t h;
    uint32_t seq;
    uint32_t reserved[12];
} rv_hdr_t;

static volatile int g_run = 0;
static pthread_t g_worker;
static uint32_t *g_surfs[RV_MAX_SURF];
static int g_nsurf = 0;
static int (*g_repush)(void) = NULL;

static struct {
    rv_hdr_t hdr;
    uint32_t pixels[RV_CANVAS_W * RV_CANVAS_H];
} g_canvas;

static void rv_log(const char *fmt, ...)
{
    FILE *f = fopen(RV_LOG_PATH, "a");
    if (!f) return;
    va_list ap;
    va_start(ap, fmt);
    fprintf(f, "[reverse-view] ");
    vfprintf(f, fmt, ap);
    fputc('\n', f);
    va_end(ap);
    fclose(f);
}

static int rv_file_exists(const char *p)
{
    struct stat st;
    return stat(p, &st) == 0;
}

static int rv_find_surfaces(void)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    g_nsurf = 0;
    char line[512];
    while (fgets(line, sizeof line, f) && g_nsurf < RV_MAX_SURF) {
        if (!strstr(line, "dmabuf") && !strstr(line, "ion") && !strstr(line, "gralloc"))
            continue;
        unsigned long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        if ((size_t)(hi - lo) != RV_FRAME_BYTES) continue;
        g_surfs[g_nsurf++] = (uint32_t *)(uintptr_t)lo;
    }
    fclose(f);
    return g_nsurf;
}

static int rv_read_canvas(void)
{
    int fd = open(RV_CANVAS_PATH, O_RDONLY);
    if (fd < 0) return -1;
    size_t need = sizeof(g_canvas);
    size_t got = 0;
    uint8_t *dst = (uint8_t *)&g_canvas;
    while (got < need) {
        ssize_t n = read(fd, dst + got, need - got);
        if (n <= 0) break;
        got += (size_t)n;
    }
    close(fd);
    if (got != need) return -1;
    if (g_canvas.hdr.magic != RV_MAGIC) return -1;
    if (g_canvas.hdr.w != RV_CANVAS_W || g_canvas.hdr.h != RV_CANVAS_H) return -1;
    return 0;
}

static void rv_blit(uint32_t *dst_fb, int dst_w, int dst_h,
                    const uint32_t *src, int src_w, int src_h)
{
    if (!dst_fb || !src || dst_w < src_w * 2 || dst_h < src_h * 2) return;
    int ox = (dst_w - src_w * 2) / 2;
    int oy = (dst_h - src_h * 2) / 2;
    /* black letterbox */
    for (int y = 0; y < dst_h; y++) {
        uint32_t *row = dst_fb + (size_t)y * (size_t)dst_w;
        for (int x = 0; x < dst_w; x++) row[x] = 0xff000000u;
    }
    for (int y = 0; y < src_h; y++) {
        const uint32_t *srow = src + (size_t)y * (size_t)src_w;
        uint32_t *d0 = dst_fb + (size_t)(oy + y * 2) * (size_t)dst_w + ox;
        uint32_t *d1 = d0 + dst_w;
        for (int x = 0; x < src_w; x++) {
            uint32_t p = srow[x];
            d0[x * 2] = p; d0[x * 2 + 1] = p;
            d1[x * 2] = p; d1[x * 2 + 1] = p;
        }
    }
}

static void *rv_worker(void *arg)
{
    (void)arg;
    sleep(3);
    g_repush = (int (*)(void))dlsym(RTLD_DEFAULT, "odji_display_hook_repush");
    int ns = rv_find_surfaces();
    rv_log("online: surfaces=%d repush=%p", ns, (void *)g_repush);
    uint32_t last_seq = 0;
    int tick = 0;
    while (g_run) {
        if (!rv_file_exists(RV_ON) || rv_file_exists(RV_ANALOG_ON)) {
            usleep(100000);
            continue;
        }
        if (g_nsurf == 0 && (++tick % 20) == 0) rv_find_surfaces();
        if (g_nsurf > 0 && rv_read_canvas() == 0 &&
            g_canvas.hdr.seq != last_seq) {
            last_seq = g_canvas.hdr.seq;
            for (int i = 0; i < g_nsurf; i++)
                rv_blit(g_surfs[i], RV_FRAME_W, RV_FRAME_H,
                        g_canvas.pixels, (int)RV_CANVAS_W, (int)RV_CANVAS_H);
            if (g_repush) g_repush();
        }
        usleep(30000); /* ~33 Hz poll; host pushes at 5-10 fps */
    }
    return NULL;
}

static int rv_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static int rv_init(void)
{
    if (!rv_is_ui()) return 0;
    /* Always start; the worker waits for reverse-on so the Mac can enable
     * reverse casting without restarting dji_glasses. */
    if (!odji_flag_enabled(RV_ON))
        rv_log("worker start (reverse-on absent; waiting)");
    g_run = 1;
    if (pthread_create(&g_worker, NULL, rv_worker, NULL) != 0) {
        g_run = 0;
        return -1;
    }
    return 0;
}

static void rv_exit(void)
{
    if (g_run) { g_run = 0; pthread_join(g_worker, NULL); }
}

static const odji_mod_t g_mod = {
    .name = "reverse-view",
    .version = "0.1.0",
    .api_version = ODJI_MOD_API_VERSION,
    .init = rv_init,
    .exit = rv_exit,
    .register_menu = NULL,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &g_mod;
}
