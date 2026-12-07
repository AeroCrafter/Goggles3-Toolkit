/*
 * mod_analog_overlay — show the SDR daemon's live analog picture on the G3 panel.
 *
 * The stock UI maps its scanout DMA-buffers into its own address space; this mod
 * (running inside the UI process) finds them by coalescing the dmabuf/ion VMAs
 * (fw1600 splits the frame into many small VMAs), then, while
 * /data/local/tmp/odji/analog-on exists, upscales the daemon's 640x360 canvas
 * (/data/local/tmp/odji/sdr-canvas.bin) 3x to 1920x1080 and paints every scanout
 * buffer at 30 Hz.  The panel keeps scanning those buffers, so the analog
 * picture appears full screen without touching the stock UI code.
 *
 * This is our own implementation of the "write into the scanout dmabufs"
 * technique that natartos' overlay module uses on this SoC.
 *
 * Log: /data/local/tmp/odji/analog-overlay.log
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <pthread.h>
#include <sys/stat.h>
#include <sys/time.h>

#include "../../api.h"

#define AO_DIR      "/data/local/tmp/odji"
#define AO_LOG      AO_DIR "/analog-overlay.log"
#define AO_CANVAS   AO_DIR "/sdr-canvas.bin"
#define AO_ON       AO_DIR "/analog-on"
#define AO_SEARCH   AO_DIR "/analog-search"
#define AO_CMD      AO_DIR "/analog.cmd"
#define AO_STATE    AO_DIR "/analog-overlay.state"

#define AO_W 1920
#define AO_H 1080
#define AO_FRAME_LINEAR 0x7E9000u
#define AO_FRAME_STRIDE 0x870000u
#define AO_MAX_SURF 8

#define CV_MAGIC 0x5244534fu
#define CV_W 640u
#define CV_H 360u

typedef struct {
    uint32_t magic, w, h, seq, mode, freq_mhz;
    int32_t signal_db;
    uint32_t ant_sel, hsync_score, reserved[7];
} cv_hdr_t;

static uint32_t g_canvas[CV_W * CV_H];
static volatile unsigned long g_frames, g_paints;
static void ao_log(const char *fmt, ...);

/* Paint guard: some scanout runs contain pages that are not CPU-writable even
 * though the VMA says rw; a write there raises SIGSEGV/SEGV_ACCERR.  We catch
 * it, mark that surface bad and keep painting the others. */
#include <setjmp.h>
#include <signal.h>
static sigjmp_buf g_jmp;
static volatile sig_atomic_t g_guard, g_fault_idx;
static int g_bad[AO_MAX_SURF];

static volatile unsigned long g_fault_addr;

static void ao_segv(int sig, siginfo_t *si, void *uc)
{
    (void)sig; (void)uc;
    if (g_guard) { g_fault_addr = (unsigned long)(si ? si->si_addr : 0); siglongjmp(g_jmp, 1); }
    _exit(1);
}

static void ao_install_guard(void)
{
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = ao_segv;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = SA_SIGINFO | SA_NODEFER;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
}
static volatile uint32_t g_canvas_seq;

static uint32_t *g_surfs[AO_MAX_SURF];
static int g_strides[AO_MAX_SURF];
static int g_dst_w[AO_MAX_SURF];
static int g_dst_h[AO_MAX_SURF];
static unsigned long g_surf_base[AO_MAX_SURF], g_surf_len[AO_MAX_SURF];
static int g_nsurf;

#define AO_MAX_SEG 128
struct ao_seg { unsigned long lo, hi; };
static struct ao_seg g_segs[AO_MAX_SURF][AO_MAX_SEG];
static int g_segcount[AO_MAX_SURF];
static int g_bad_seg[AO_MAX_SURF][AO_MAX_SEG];

/* Paint each scanout VMA of the surface separately, so a non-writable page
 * disables only its own segment instead of the whole frame. */
static void ao_paint_segments(int surf)
{
    unsigned long base = g_surf_base[surf];
    int stride = g_strides[surf];
    for (int k = 0; k < g_segcount[surf]; k++) {
        if (g_bad_seg[surf][k]) continue;
        unsigned long lo = g_segs[surf][k].lo, hi = g_segs[surf][k].hi;
        if (hi <= base || lo >= base + (unsigned long)stride * AO_H) continue;
        g_guard = 1;
        g_fault_addr = 0;
        int sig = sigsetjmp(g_jmp, 1);
        if (!sig) {
            unsigned long sb = (unsigned long)stride * 4u;   /* byte stride */
            unsigned long y0 = (lo > base) ? (lo - base) / sb : 0;
            unsigned long y1 = (hi - base + sb - 1) / sb;
            if (y1 > AO_H) y1 = AO_H;
            for (unsigned long y = y0; y < y1; y++) {
                unsigned long rlo = base + y * sb;
                unsigned long rhi = rlo + sb;
                if (rhi > hi) rhi = hi;
                if (rlo < lo) rlo = lo;
                if (rhi <= rlo) continue;
                int scale = (g_dst_h[surf] >= 1080) ? 3 : 2;
                int src_w = g_dst_w[surf] >= 1920 ? 1920 : 1280;
                unsigned int sy = (unsigned int)(y / (unsigned)scale); if (sy >= CV_H) sy = CV_H - 1;
                const uint32_t *src = &g_canvas[sy * CV_W];
                uint32_t *dst = (uint32_t *)rlo;
                unsigned long rowbase = rlo;
                unsigned int x0 = (rlo > rowbase) ? (unsigned int)((rlo - rowbase) / 4u) : 0u;
                unsigned int x1 = (unsigned int)((rhi - rowbase) / 4u);
                for (unsigned int x = x0; x < x1 && x < (unsigned int)src_w; x++) {
                    unsigned int sxx = x / (unsigned)scale;
                    if (sxx >= CV_W) sxx = CV_W - 1;
                    dst[x] = src[sxx];
                }
            }
            g_guard = 0;
            g_paints++;
        } else {
            g_guard = 0;
            g_bad_seg[surf][k] = 1;
            ao_log("paint fault surf#%d seg#%d 0x%lx-0x%lx fault=0x%lx -> disabled",
                   surf, k, lo, hi, g_fault_addr);
        }
    }
}

static volatile int g_active;

static void ao_log(const char *fmt, ...)
{
    FILE *f = fopen(AO_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int ao_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static long ao_now_ms(void)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (long)tv.tv_sec * 1000 + tv.tv_usec / 1000;
}

static int ao_file_exists(const char *p)
{
    struct stat st;
    return stat(p, &st) == 0;
}

/* Coalesce contiguous dmabuf/ion VMAs into runs and pick frame-sized buffers. */
static int ao_find_surfaces(void)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    unsigned long run_lo = 0, run_hi = 0;
    int run_ok = 0, n = 0, dl = 0;
    while (fgets(line, sizeof line, f)) {
        if (!strstr(line, "dmabuf") && !strstr(line, "ion") && !strstr(line, "gralloc")) continue;
        dl++;
        unsigned long lo = 0, hi = 0;
        char perms[8] = {0};
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        if (run_ok && lo == run_hi) { run_hi = hi; continue; }
        if (run_ok) {
            unsigned long sz = run_hi - run_lo;
            /* contiguous dmabuf VMAs are often SEVERAL independent buffers:
             * split the run by exact frame sizes instead of treating it as one
             * frame (a 0xA8C000 run is 3 x 1280x720 UI buffers, not a 1920x1080
             * frame). */
            if (sz % 0x384000UL == 0) {
                for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x384000UL) {
                    g_surfs[n] = (uint32_t *)(run_lo + o);
                    g_strides[n] = 1280;
                    g_surf_base[n] = run_lo + o;
                    g_surf_len[n] = 0x384000UL;
                    g_dst_w[n] = 1280; g_dst_h[n] = 720;
                    g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x384000UL;
                    g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                    ao_log("surface #%d (720p) base=%p", n, (void *)(run_lo + o));
                    n++;
                }
            } else if (sz % 0x7e9000UL == 0) {
                for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x7e9000UL) {
                    g_surfs[n] = (uint32_t *)(run_lo + o);
                    g_strides[n] = 1920;
                    g_surf_base[n] = run_lo + o;
                    g_surf_len[n] = 0x7e9000UL;
                    g_dst_w[n] = 1920; g_dst_h[n] = 1080;
                    g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x7e9000UL;
                    g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                    ao_log("surface #%d (1080p) base=%p", n, (void *)(run_lo + o));
                    n++;
                }
            } else if (sz % 0x870000UL == 0) {
                for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x870000UL) {
                    g_surfs[n] = (uint32_t *)(run_lo + o);
                    g_strides[n] = 2048;
                    g_surf_base[n] = run_lo + o;
                    g_surf_len[n] = 0x870000UL;
                    g_dst_w[n] = 1920; g_dst_h[n] = 1080;
                    g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x870000UL;
                    g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                    ao_log("surface #%d (1080p/8192) base=%p", n, (void *)(run_lo + o));
                    n++;
                }
            }
        }
        run_lo = lo; run_hi = hi; run_ok = 1;
    }
    if (run_ok) {
        unsigned long sz = run_hi - run_lo;
        if (sz % 0x384000UL == 0) {
            for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x384000UL) {
                g_surfs[n] = (uint32_t *)(run_lo + o);
                g_strides[n] = 1280;
                g_surf_base[n] = run_lo + o;
                g_surf_len[n] = 0x384000UL;
                g_dst_w[n] = 1280; g_dst_h[n] = 720;
                g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x384000UL;
                g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                ao_log("surface #%d (720p) base=%p", n, (void *)(run_lo + o));
                n++;
            }
        } else if (sz % 0x7e9000UL == 0) {
            for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x7e9000UL) {
                g_surfs[n] = (uint32_t *)(run_lo + o);
                g_strides[n] = 1920;
                g_surf_base[n] = run_lo + o;
                g_surf_len[n] = 0x7e9000UL;
                g_dst_w[n] = 1920; g_dst_h[n] = 1080;
                g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x7e9000UL;
                g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                ao_log("surface #%d (1080p) base=%p", n, (void *)(run_lo + o));
                n++;
            }
        } else if (sz % 0x870000UL == 0) {
            for (unsigned long o = 0; o < sz && n < AO_MAX_SURF; o += 0x870000UL) {
                g_surfs[n] = (uint32_t *)(run_lo + o);
                g_strides[n] = 2048;
                g_surf_base[n] = run_lo + o;
                g_surf_len[n] = 0x870000UL;
                g_dst_w[n] = 1920; g_dst_h[n] = 1080;
                g_segs[n][0].lo = run_lo + o; g_segs[n][0].hi = run_lo + o + 0x870000UL;
                g_segcount[n] = 1; g_bad_seg[n][0] = 0;
                ao_log("surface #%d (1080p/8192) base=%p", n, (void *)(run_lo + o));
                n++;
            }
        }
    }
    fclose(f);
    g_nsurf = n;
    ao_log("find_surfaces: dmabuf_lines=%d surfaces=%d", dl, n);
    return n;
}

static int ao_read_canvas(void)
{
    int fd = open(AO_CANVAS, O_RDONLY);
    if (fd < 0) return -1;
    cv_hdr_t h;
    if (read(fd, &h, sizeof h) != (ssize_t)sizeof h) { close(fd); return -1; }
    if (h.magic != CV_MAGIC || h.w != CV_W || h.h != CV_H) { close(fd); return -1; }
    size_t need = (size_t)CV_W * CV_H * 4;
    size_t got = 0;
    uint8_t *dst = (uint8_t *)g_canvas;
    while (got < need) {
        ssize_t r = read(fd, dst + got, need - got);
        if (r <= 0) break;
        got += (size_t)r;
    }
    close(fd);
    if (got != need) return -1;
    g_canvas_seq = h.seq;
    return 0;
}

/* nearest 3x: 640x360 -> 1920x1080 */
static void ao_blit3x(uint32_t *dst, int stride)
{
    for (int y = 0; y < (int)CV_H; y++) {
        const uint32_t *src = &g_canvas[y * CV_W];
        uint32_t *d0 = dst + (size_t)(y * 3) * (size_t)stride;
        uint32_t *d1 = d0 + stride;
        uint32_t *d2 = d1 + stride;
        for (int x = 0; x < (int)CV_W; x++) {
            uint32_t c = src[x];
            uint32_t *p = d0 + x * 3;
            p[0] = c; p[1] = c; p[2] = c;
            p = d1 + x * 3;
            p[0] = c; p[1] = c; p[2] = c;
            p = d2 + x * 3;
            p[0] = c; p[1] = c; p[2] = c;
        }
    }
}

static void ao_write_state(void)
{
    int fd = open(AO_STATE, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return;
    char b[128];
    int l = snprintf(b, sizeof b, "surfaces=%d active=%d frames=%lu paints=%lu seq=%u\n",
                     g_nsurf, g_active, g_frames, g_paints, g_canvas_seq);
    write(fd, b, (size_t)l); close(fd);
}

/* Force the stock UI to repaint over our last painted scanout frame by feeding a
 * BACK press/release into event0 (the same trick natartos uses on exit). */
static void ao_poke_repaint(void)
{
    int fd = open("/dev/input/event0", O_WRONLY);
    if (fd < 0) return;
    struct { long sec, usec; unsigned short type, code; int value; } ev;
    memset(&ev, 0, sizeof ev);
    ev.type = 1; ev.code = 158; ev.value = 1;
    write(fd, &ev, sizeof ev);
    memset(&ev, 0, sizeof ev);
    ev.type = 0;
    write(fd, &ev, sizeof ev);
    usleep(40000);
    memset(&ev, 0, sizeof ev);
    ev.type = 1; ev.code = 158; ev.value = 0;
    write(fd, &ev, sizeof ev);
    memset(&ev, 0, sizeof ev);
    ev.type = 0;
    write(fd, &ev, sizeof ev);
    close(fd);
    ao_log("poke repaint sent (BACK on event0)");
}

/* ---- analog-mode state helpers ---------------------------------------- */
static volatile int g_cvbs;
static volatile int g_last_cvbs;

static void ao_read_status_cvbs(void)
{
    int fd = open(AO_DIR "/analog.status", O_RDONLY);
    if (fd < 0) return;
    char b[512];
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n <= 0) return;
    b[n] = 0;
    char *p = strstr(b, "cvbs=");
    if (p) g_cvbs = (p[5] == '1');
}

/* When the user leaves analog mode, hand the 5.8 GHz link back to the stock
 * digital O4 path so DJI operations behave normally again. */
static void ao_queue_digital(void)
{
    int fd = open(AO_DIR "/analog.cmd", O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source digital\n", 16); close(fd); }
    fd = open(AO_DIR "/analog-user-off", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    ao_log("queued source digital (stock RF restored)");
}

/* animated full-screen snow, exactly what an analog goggles shows without a VTX */
static void ao_build_snow(uint32_t frame)
{
    static uint32_t rng = 0x12345678u;
    for (int i = 0; i < (int)(CV_W * CV_H); i++) {
        rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
        uint32_t v = (rng >> 24) & 0xFFu;
        if ((rng & 0x3FFu) < 8u) v = 0xFFu;      /* sparkle */
        g_canvas[i] = 0xFF000000u | (v << 16) | (v << 8) | v;
    }
    (void)frame;
}

static int ao_has(const char *p) { struct stat st; return stat(p, &st) == 0; }

static void ao_enter_analog(void)
{
    int fd = open(AO_ON, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    fd = open(AO_SEARCH, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    unlink(AO_DIR "/analog-user-off");
    fd = open(AO_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source analog\nlock\n", 20); close(fd); }
    ao_log("long BACK -> analog mode ON");
}

static void ao_exit_analog(void)
{
    unlink(AO_ON);
    unlink(AO_SEARCH);
    int fd = open(AO_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source digital\n", 16); close(fd); }
    ao_log("BACK -> analog mode OFF (digital restored)");
}

static int ao_read_freq(void)
{
    char b[512];
    int fd = open(AO_DIR "/analog.status", O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n <= 0) return 0;
    b[n] = 0;
    char *p = strstr(b, "freq_mhz=");
    return p ? atoi(p + 9) : 0;
}

static void ao_step_channel(int dir)
{
    static const int race[8] = {5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917};
    int cur = ao_read_freq(), idx = 0, best = 1 << 30;
    for (int i = 0; i < 8; i++) {
        int d = cur > race[i] ? cur - race[i] : race[i] - cur;
        if (d < best) { best = d; idx = i; }
    }
    idx = (idx + dir + 8) % 8;
    char buf[96];
    snprintf(buf, sizeof buf, "set-mode analog band R ch %d freq %d\n", idx + 1, race[idx]);
    int fd = open(AO_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, buf, strlen(buf)); close(fd); }
    int sf = open(AO_SEARCH, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (sf >= 0) close(sf);
    ao_log("channel step -> R%d %dMHz", idx + 1, race[idx]);
}

static void *ao_back_thread(void *arg)
{
    (void)arg;
    int fds[4] = { -1, -1, -1, -1 };
    const char *paths[4] = { "/dev/input/event0", "/dev/input/event3", "/dev/input/event2", "/dev/input/event1" };
    long enter_down = 0, back_down = 0, tmp_left_down = 0;
    int used = 0;
    ao_log("back thread start");
    for (;;) {
        usleep(40000);
        for (int i = 0; i < 4; i++) {
            if (fds[i] < 0) {
                fds[i] = open(paths[i], O_RDONLY | O_NONBLOCK);
                if (fds[i] < 0) continue;
            }
            struct { long sec, usec; unsigned short type, code; int value; } ev;
            while (read(fds[i], &ev, sizeof ev) == (ssize_t)sizeof ev) {
                if (ev.type != 1u) continue;
                int active = ao_has(AO_ON);
                if (ev.code == 28u) {                    /* ENTER */
                    if (ev.value == 1) { enter_down = ao_now_ms(); used = 0; }
                    else {
                        long held = enter_down ? ao_now_ms() - enter_down : 0;
                        enter_down = 0;
                        if (held >= 30 && active) {
                            if (ao_has(AO_SEARCH)) { unlink(AO_SEARCH); ao_log("search page OFF (snow)"); }
                            else {
                                int fd = open(AO_SEARCH, O_WRONLY | O_CREAT | O_TRUNC, 0666);
                                if (fd >= 0) close(fd);
                                ao_log("search page ON");
                            }
                        }
                    }
                } else if (ev.code == 105u) {              /* LEFT: long = enter/exit analog */
                    if (ev.value == 1) { tmp_left_down = ao_now_ms(); }
                    else {
                        long held = tmp_left_down ? ao_now_ms() - tmp_left_down : 0;
                        tmp_left_down = 0;
                        if (held >= 1200) {
                            if (active) ao_exit_analog();
                            else ao_enter_analog();
                        }
                    }
                } else if (ev.code == 158u || ev.code == 1u) {   /* BACK */
                    if (ev.value == 1) { back_down = ao_now_ms(); }
                    else {
                        long held = back_down ? ao_now_ms() - back_down : 0;
                        back_down = 0;
                        if (active) { if (held >= 20) ao_exit_analog(); }
                        else if (held >= 1200) ao_enter_analog();
                    }
                } else if (active && ev.value == 1 && (ev.code == 103u || ev.code == 108u)) {
                    ao_step_channel(ev.code == 108u ? +1 : -1);
                }
            }
        }
    }
    return NULL;
}

static void *ao_thread(void *arg)
{
    (void)arg;
    ao_log("thread start pid=%d", (int)getpid());
    ao_install_guard();
    long last_state = 0;
    while (1) {
        usleep(33000);
        int on = ao_file_exists(AO_ON);
        if (on != g_active) {
            g_active = on;
            ao_log(on ? "analog-on: overlay ON" : "analog-on removed: overlay OFF");
            if (on) {
                if (g_nsurf == 0) ao_find_surfaces();
            } else {
                ao_queue_digital();
            }
        }
        if (ao_now_ms() - last_state > 2000) { ao_write_state(); last_state = ao_now_ms(); }
        if (!g_active) continue;
        if (g_nsurf == 0) { if (ao_find_surfaces() == 0) continue; }
        if ((g_frames % 15u) == 0u) ao_read_status_cvbs();
        if (g_cvbs) {
            if (ao_read_canvas() != 0) ao_build_snow(g_frames);
        } else {
            ao_build_snow(g_frames);   /* no VTX -> snow, like a real analog VRX */
        }
        g_frames++;
        for (int i = 0; i < g_nsurf; i++) {
            if (g_bad[i]) continue;
            ao_paint_segments(i);
        }
        if ((g_frames % 300) == 1) ao_log("frames=%lu paints=%lu surfaces=%d", g_frames, g_paints, g_nsurf);
    }
    return NULL;
}

static pthread_t g_thr;
static int ao_init(void)
{
    if (!ao_is_ui()) return 0;
    ao_log("init");
    static pthread_t back_thr;
    pthread_create(&back_thr, NULL, ao_back_thread, NULL);
    if (pthread_create(&g_thr, NULL, ao_thread, NULL) != 0) return -1;
    return 0;
}
static void ao_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "analog-overlay", .version = "0.8.0", .api_version = ODJI_MOD_API_VERSION,
    .init = ao_init, .exit = ao_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
