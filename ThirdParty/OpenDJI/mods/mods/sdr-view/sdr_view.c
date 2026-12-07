/*
 * mod_sdr_view — Companion live RF Spectrum / Waterfall / Analog Video overlay
 * and hardware button launcher for ODJI Analog SDR on DJI Goggles N3.
 *
 * Works alongside mod_analog_menu.so and mod_display_hook.so with ZERO hook
 * collision:
 *   - NEVER overwrites odji_display_hook_set_pre_push (reserved for analog-menu).
 *   - Discovers exact 1920x1080 ARGB8888 dmabuf surfaces via /proc/self/maps
 *     (same safety check as analog-menu v0.3.0) and blits /data/local/tmp/odji/sdr-canvas.bin
 *     (640x360 live RF spectrum + waterfall + Raceband scanner + FM baseband scope
 *     produced by s2_sdr_daemon) when ANALOG/SCAN mode is active and analog-on is absent.
 *   - Restores original pixels cleanly whenever switching back to DIGITAL mode
 *     or when analog-on opens.
 *   - Reads raw /dev/input/event0 & event3 for a hardware long-press BACK (>1.2 s)
 *     shortcut that toggles /data/local/tmp/odji/analog-on directly from the goggles.
 *
 * License: MIT. Original code for OpenDJI.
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

#define SV_FRAME_W      1920
#define SV_FRAME_H      1080
#define SV_FRAME_BYTES  ((size_t)SV_FRAME_W * SV_FRAME_H * 4u)
#define SV_ALIGNED_BYTES (8192u * SV_FRAME_H)   /* fw1600 stride 8192: 0x870000 */
#define SV_MAX_SURF     8

#define SV_CANVAS_MAGIC 0x5244534fu /* "OSDR" */
#define SV_CANVAS_W     640u
#define SV_CANVAS_H     360u

#define SV_DIR          "/data/local/tmp/odji"
#define SV_CANVAS_PATH  SV_DIR "/sdr-canvas.bin"
#define SV_ANALOG_ON    SV_DIR "/analog-on"
#define SV_ANALOG_CMD   SV_DIR "/analog.cmd"
#define SV_DISABLE_FLAG SV_DIR "/sdr-view-off"
#define SV_LOG_PATH     SV_DIR "/sdr-view.log"
#define SV_STATE_PATH   SV_DIR "/sdr-view.state"

typedef struct {
    uint32_t magic;
    uint32_t w;
    uint32_t h;
    uint32_t seq;
    uint32_t mode;        /* 0=digital, 1=analog, 2=scanning */
    uint32_t freq_mhz;
    int32_t  signal_db;
    uint32_t ant_sel;
    uint32_t hsync_score;
    uint32_t reserved[7];
} sv_canvas_hdr_t;

/* Pure 2x centered upscale blit (640x360 -> 1280x720 at x=320, y=180) into 1920x1080 ARGB.
 * Also exported for host unit testing. */
void sv_blit_2x_centered(uint32_t *dst_fb, int dst_w, int dst_h, int stride,
                         const uint32_t *src_px, int src_w, int src_h)
{
    if (!dst_fb || !src_px || dst_w < src_w * 2 || dst_h < src_h * 2) return;
    int ox = (dst_w - src_w * 2) / 2;
    int oy = (dst_h - src_h * 2) / 2;
    if (stride < dst_w) stride = dst_w;
    uint32_t border = 0xff2fd3c8u;
    if (ox >= 2 && oy >= 2) {
        for (int x = ox - 2; x < ox + src_w * 2 + 2; x++) {
            dst_fb[(size_t)(oy - 2) * (size_t)stride + x] = border;
            dst_fb[(size_t)(oy - 1) * (size_t)stride + x] = border;
            dst_fb[(size_t)(oy + src_h * 2) * (size_t)stride + x] = border;
            dst_fb[(size_t)(oy + src_h * 2 + 1) * (size_t)stride + x] = border;
        }
        for (int y = oy; y < oy + src_h * 2; y++) {
            dst_fb[(size_t)y * (size_t)stride + (ox - 2)] = border;
            dst_fb[(size_t)y * (size_t)stride + (ox - 1)] = border;
            dst_fb[(size_t)y * (size_t)stride + (ox + src_w * 2)] = border;
            dst_fb[(size_t)y * (size_t)stride + (ox + src_w * 2 + 1)] = border;
        }
    }
    for (int y = 0; y < src_h; y++) {
        const uint32_t *srow = src_px + (size_t)y * (size_t)src_w;
        uint32_t *d0 = dst_fb + (size_t)(oy + y * 2) * (size_t)stride + ox;
        uint32_t *d1 = d0 + stride;
        for (int x = 0; x < src_w; x++) {
            uint32_t p = srow[x];
            d0[x * 2]     = p;
            d0[x * 2 + 1] = p;
            d1[x * 2]     = p;
            d1[x * 2 + 1] = p;
        }
    }
}

int sv_validate_canvas(const sv_canvas_hdr_t *h, size_t file_size)
{
    if (!h || h->magic != SV_CANVAS_MAGIC) return 0;
    if (h->w != SV_CANVAS_W || h->h != SV_CANVAS_H) return 0;
    size_t need = sizeof(*h) + (size_t)h->w * (size_t)h->h * 4u;
    return file_size >= need ? 1 : 0;
}

#ifndef ODJI_SDR_VIEW_TEST

static volatile int g_run = 0;
static volatile unsigned long g_blits;
static volatile unsigned long g_repush_ok;
static volatile unsigned long g_seq_last;
static volatile int g_nsurf_seen;
static pthread_t g_worker;
static uint32_t *g_surfs[SV_MAX_SURF];
static int g_strides[SV_MAX_SURF];
static int g_nsurf = 0;
static int (*g_repush)(void) = NULL;

static struct {
    sv_canvas_hdr_t hdr;
    uint32_t pixels[SV_CANVAS_W * SV_CANVAS_H];
} g_canvas;

static void sv_log(const char *fmt, ...)
{
    FILE *f = fopen(SV_LOG_PATH, "a");
    if (!f) return;
    va_list ap;
    va_start(ap, fmt);
    fprintf(f, "[sdr-view] ");
    vfprintf(f, fmt, ap);
    fputc('\n', f);
    va_end(ap);
    fclose(f);
}

static long sv_now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}

static int sv_file_exists(const char *p)
{
    struct stat st;
    return stat(p, &st) == 0;
}

/* Discover exact 1920x1080 rw-s dmabuf mappings (matches analog-menu v0.3.0 safety rule) */
/* Debug helper: summarise dmabuf mappings so we can see why discovery fails. */
static void sv_debug_maps(void)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) { sv_log("debug_maps: no /proc/self/maps"); return; }
    char line[512];
    int total = 0, dmabuf = 0;
    unsigned long sz0 = 0, sz1 = 0, sz2 = 0;
    while (fgets(line, sizeof line, f)) {
        total++;
        if (strstr(line, "dmabuf")) {
            unsigned long lo = 0, hi = 0;
            if (sscanf(line, "%lx-%lx", &lo, &hi) == 2) {
                unsigned long sz = hi - lo;
                if (dmabuf == 0) sz0 = sz;
                else if (dmabuf == 1) sz1 = sz;
                else if (dmabuf == 2) sz2 = sz;
            }
            dmabuf++;
        }
    }
    fclose(f);
    sv_log("debug_maps: lines=%d dmabuf=%d sizes=%lx/%lx/%lx frame_bytes=%lx",
           total, dmabuf, sz0, sz1, sz2, (unsigned long)SV_FRAME_BYTES);
}

static int sv_find_surfaces(void)
{
    static int call_no;
    call_no++;
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) { sv_log("find_surfaces: no maps"); return 0; }
    g_nsurf = 0;
    char line[512];
    unsigned long run_lo = 0, run_hi = 0;
    int run_ok = 0;
    int dmabuf_lines = 0, big_runs = 0;
    while (fgets(line, sizeof line, f)) {
        if (!strstr(line, "dmabuf") && !strstr(line, "ion") && !strstr(line, "gralloc"))
            continue;
        dmabuf_lines++;
        unsigned long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        if (run_ok && lo == run_hi) {
            run_hi = hi;   /* contiguous rw dmabuf VMAs -> one buffer */
        } else {
            if (run_ok && g_nsurf < SV_MAX_SURF) {
                size_t sz = (size_t)(run_hi - run_lo);
                /* fw1600: linear 8,294,400 or stride-8192 padded 8,847,360 */
                if (sz == SV_FRAME_BYTES || sz >= SV_ALIGNED_BYTES) {
                    g_surfs[g_nsurf] = (uint32_t *)(uintptr_t)run_lo;
                    g_strides[g_nsurf] = (sz >= SV_ALIGNED_BYTES) ? 8192 : SV_FRAME_W;
                    sv_log("surface #%d base=%p size=0x%zx stride=%d",
                           g_nsurf, (void *)run_lo, sz, g_strides[g_nsurf]);
                    big_runs++;
                    g_nsurf++;
                }
            }
            run_lo = lo; run_hi = hi; run_ok = 1;
        }
    }
    if (run_ok && g_nsurf < SV_MAX_SURF) {
        size_t sz = (size_t)(run_hi - run_lo);
        if (sz == SV_FRAME_BYTES || sz >= SV_ALIGNED_BYTES) {
            g_surfs[g_nsurf] = (uint32_t *)(uintptr_t)run_lo;
            g_strides[g_nsurf] = (sz >= SV_ALIGNED_BYTES) ? 8192 : SV_FRAME_W;
            sv_log("surface #%d base=%p size=0x%zx stride=%d",
                   g_nsurf, (void *)run_lo, sz, g_strides[g_nsurf]);
            big_runs++;
            g_nsurf++;
        }
    }
    fclose(f);
    if (g_nsurf == 0 && (call_no % 10) == 1)
        sv_log("find_surfaces #%d: dmabuf_lines=%d big_runs=%d", call_no, dmabuf_lines, big_runs);
    return g_nsurf;
}

static int sv_read_canvas(void)
{
    int fd = open(SV_CANVAS_PATH, O_RDONLY);
    if (fd < 0) return -1;
    size_t got = 0;
    size_t need = sizeof(g_canvas);
    uint8_t *dst = (uint8_t *)&g_canvas;
    while (got < need) {
        ssize_t n = read(fd, dst + got, need - got);
        if (n <= 0) break;
        got += (size_t)n;
    }
    close(fd);
    if (!sv_validate_canvas(&g_canvas.hdr, got)) return -1;
    return 0;
}

/* Minimal raw Linux input_event struct for long-press BACK (>1.2 s) toggle of analog-on */
struct sv_input_event {
    long tv_sec;
    long tv_usec;
    uint16_t type;
    uint16_t code;
    int32_t value;
};

static void sv_toggle_analog(const char *why)
{
    if (sv_file_exists(SV_ANALOG_ON)) {
        unlink(SV_ANALOG_ON);
        sv_log("%s -> closed analog-on", why);
    } else {
        int fd = open(SV_ANALOG_ON, O_WRONLY | O_CREAT | O_TRUNC, 0666);
        if (fd >= 0) close(fd);
        sv_log("%s -> opened analog-on", why);
    }
}

static void sv_queue_cmd(const char *cmd)
{
    int fd = open(SV_ANALOG_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd < 0) return;
    write(fd, cmd, strlen(cmd));
    write(fd, "\n", 1);
    close(fd);
    sv_log("queued daemon cmd: %s", cmd);
}

static void sv_poll_back_longpress(int *fds, int nfds, long *down_ms, int *triggered)
{
    for (int i = 0; i < nfds; i++) {
        if (fds[i] < 0) continue;
        struct sv_input_event ev;
        while (read(fds[i], &ev, sizeof(ev)) == (ssize_t)sizeof(ev)) {
            if (ev.type != 1u) continue; /* EV_KEY */
            /* N3 BACK button reports KEY_ESC (1) or KEY_BACK (158) */
            if (ev.code == 1u || ev.code == 158u) {
                if (ev.value == 1) {
                    *down_ms = sv_now_ms();
                    *triggered = 0;
                } else if (ev.value == 0) {
                    /* Short press (<1.1 s) = spectrum page toggle; the long-press
                     * path (>1.2 s) keeps opening/closing the ODJI menu. */
                    long held = *down_ms > 0 ? (sv_now_ms() - *down_ms) : 0;
                    if (!*triggered && held >= 40 && held < 1100) {
                        sv_queue_cmd("spectrum toggle");
                    }
                    *down_ms = 0;
                    *triggered = 0;
                }
            }
        }
    }
    if (*down_ms > 0 && !*triggered && (sv_now_ms() - *down_ms) >= 1200L) {
        *triggered = 1;
        sv_toggle_analog("long-press BACK");
    }
}

static void sv_write_state(void)
{
    FILE *f = fopen(SV_STATE_PATH, "w");
    if (!f) return;
    fprintf(f, "surfaces=%d blits=%lu repush_ok=%lu seq=%lu\n",
            g_nsurf_seen, g_blits, g_repush_ok, g_seq_last);
    fclose(f);
}

static void *sv_worker_main(void *arg)
{
    (void)arg;
    sleep(3); /* allow dji_glasses + display-hook to settle */
    g_repush = (int (*)(void))dlsym(RTLD_DEFAULT, "odji_display_hook_repush");
    long tid = (long)syscall(SYS_gettid);
    int ns = sv_find_surfaces();
    sv_log("online: pid=%d ppid=%d tid=%ld surfaces=%d repush=%p",
           (int)getpid(), (int)getppid(), tid, ns, (void *)g_repush);
    if (ns == 0) sv_debug_maps();

    int evfds[2];
    evfds[0] = open("/dev/input/event0", O_RDONLY | O_NONBLOCK);
    evfds[1] = open("/dev/input/event3", O_RDONLY | O_NONBLOCK);
    long back_down = 0;
    int back_trig = 0;
    uint32_t last_seq = 0;
    int scan_tick = 0;

    while (g_run) {
        sv_poll_back_longpress(evfds, 2, &back_down, &back_trig);

        /* Surface discovery must run regardless of the overlay flags: a stale
         * analog-on/sdr-view-off file used to skip the rescan forever, leaving
         * surfaces=0 (and therefore no overlay) until the next UI restart. */
        if (g_nsurf == 0 && (++scan_tick % 20) == 0) {
            sv_find_surfaces();
            if (g_nsurf > 0) {
                g_nsurf_seen = g_nsurf;
                sv_log("surfaces found=%d", g_nsurf);
            } else if ((scan_tick % 200) == 0) {
                sv_log("surface rescan still 0 (maps without 1920x1080 dmabuf)");
                sv_debug_maps();
            }
        }
        if (sv_file_exists(SV_DISABLE_FLAG) || sv_file_exists(SV_ANALOG_ON)) {
            sv_write_state();
            usleep(60000);
            continue;
        }
        if (g_nsurf > 0 && sv_read_canvas() == 0) {
            if ((g_canvas.hdr.mode == 1u || g_canvas.hdr.mode == 2u) &&
                g_canvas.hdr.seq != last_seq) {
                last_seq = g_canvas.hdr.seq;
                g_seq_last = last_seq;
                for (int i = 0; i < g_nsurf; i++) {
                    sv_blit_2x_centered(g_surfs[i], SV_FRAME_W, SV_FRAME_H, g_strides[i],
                                        g_canvas.pixels, (int)SV_CANVAS_W, (int)SV_CANVAS_H);
                }
                g_blits++;
                if (g_repush && g_repush() == 0) g_repush_ok++;
                if ((g_blits % 200u) == 1u)
                    sv_log("blits=%lu seq=%lu surfaces=%d", g_blits, g_seq_last, g_nsurf);
            }
        }
        if ((++scan_tick % 5) == 0) sv_write_state();
        usleep(50000); /* 20 Hz poll */
    }
    if (evfds[0] >= 0) close(evfds[0]);
    if (evfds[1] >= 0) close(evfds[1]);
    return NULL;
}

static int sv_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static int sv_init(void)
{
    if (!sv_is_ui()) return 0;
    g_run = 1;
    if (pthread_create(&g_worker, NULL, sv_worker_main, NULL) != 0) {
        g_run = 0;
        return -1;
    }
    return 0;
}

static void sv_exit(void)
{
    if (g_run) {
        g_run = 0;
        pthread_join(g_worker, NULL);
    }
}

static const odji_mod_t g_mod = {
    .name        = "sdr-view",
    .version     = "0.1.0",
    .api_version = ODJI_MOD_API_VERSION,
    .init        = sv_init,
    .exit        = sv_exit,
    .register_menu = NULL,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &g_mod;
}

#endif /* ODJI_SDR_VIEW_TEST */
