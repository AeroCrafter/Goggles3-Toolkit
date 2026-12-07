/*
 * selftest_cvbs.c — synthetic analog-FPV self test for the G3 internal SDR stack.
 *
 * Generates a standards-shaped NTSC composite video waveform (H-sync, broad
 * V-sync pulses, blanking, 8-bar luma pattern + a moving marker), FM-modulates
 * it to 15.36 MSPS int16 I/Q, runs the real device demodulator
 * (fm_cvbs_demod.c) and writes the decoded 640x360 ARGB field to the ODJI
 * canvas file. The on-goggles sdr-view mod blits that canvas full-screen, so
 * with NO analog VTX you can still see that the "snow -> picture" video path
 * of our own receiver works end to end.
 *
 * Build (host verification):
 *   clang -O2 -DHOST_TEST selftest_cvbs.c fm_cvbs_demod.c -o selftest_host
 *   ./selftest_host out.ppm
 * Build (device):
 *   clang --target=aarch64-linux-gnu -mcpu=cortex-a53 -O2 -ffreestanding \
 *         -fno-builtin -nostdlib -static selftest_cvbs.c fm_cvbs_demod.c \
 *         -o s2_cvbs_selftest
 *
 * MIT licensed (see ThirdParty/OpenDJI/LICENSE); part of Goggles3-Toolkit.
 */
#include <stdint.h>
#include "fm_cvbs_demod.h"

#ifdef HOST_TEST
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#else
/* --- minimal freestanding syscalls (aarch64 Linux, same style as the daemon) --- */
typedef unsigned long u64;
#define SYS_openat 56
#define SYS_write  64
#define SYS_close  57
#define SYS_rename 38
#define SYS_nanosleep 101
#define AT_FDCWD (-100)
#define O_WRONLY 1
#define O_CREAT  0100
#define O_TRUNC  01000
static long sys_openat(int dirfd, const char *path, int flags, int mode) {
    register long x0 __asm__("x0") = dirfd; register long x1 __asm__("x1") = (long)path;
    register long x2 __asm__("x2") = flags; register long x3 __asm__("x3") = mode;
    register long x8 __asm__("x8") = SYS_openat;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory");
    return x0;
}
static long sys_write(int fd, const void *buf, long n) {
    register long x0 __asm__("x0") = fd; register long x1 __asm__("x1") = (long)buf;
    register long x2 __asm__("x2") = n; register long x8 __asm__("x8") = SYS_write;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x8) : "memory");
    return x0;
}
static long sys_close(int fd) {
    register long x0 __asm__("x0") = fd; register long x8 __asm__("x8") = SYS_close;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8) : "memory"); return x0;
}
/* aarch64 has no legacy rename(); use renameat(AT_FDCWD, a, AT_FDCWD, b). */
static long sys_rename(const char *a, const char *b) {
    register long x0 __asm__("x0") = AT_FDCWD; register long x1 __asm__("x1") = (long)a;
    register long x2 __asm__("x2") = AT_FDCWD; register long x3 __asm__("x3") = (long)b;
    register long x8 __asm__("x8") = SYS_rename;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory");
    return x0;
}
static void sys_sleep_ms(int ms) {
    long ts[2] = { ms / 1000, (ms % 1000) * 1000000L };
    register long x0 __asm__("x0") = (long)ts; register long x1 __asm__("x1") = 0;
    register long x8 __asm__("x8") = SYS_nanosleep;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x8) : "memory");
}
#define CANVAS_TMP "/data/local/tmp/odji/sdr-canvas.selftest.tmp"
#define CANVAS_DST "/data/local/tmp/odji/sdr-canvas.bin"
#endif

#define FS 15360000u
#define LINE_LEN 976.21f
#define FIELD_LINES 262
#define ACTIVE_LINES 240
#define OUT_W 640
#define OUT_H 360

/* 1024-entry signed sine table, full circle = 2^32 phase units. */
static const int16_t kSin[1024] = {
    0, 201, 402, 603, 804, 1005, 1206, 1407, 1608, 1809, 2009, 2210, 2410, 2611, 2811, 3012,
    3212, 3412, 3612, 3811, 4011, 4210, 4410, 4609, 4808, 5007, 5205, 5404, 5602, 5800, 5998, 6195,
    6393, 6590, 6786, 6983, 7179, 7375, 7571, 7767, 7962, 8157, 8351, 8545, 8739, 8933, 9126, 9319,
    9512, 9704, 9896, 10087, 10278, 10469, 10659, 10849, 11039, 11228, 11417, 11605, 11793, 11980, 12167, 12353,
    12539, 12725, 12910, 13094, 13279, 13462, 13645, 13828, 14010, 14191, 14372, 14553, 14732, 14912, 15090, 15269,
    15446, 15623, 15800, 15976, 16151, 16325, 16499, 16673, 16846, 17018, 17189, 17360, 17530, 17700, 17869, 18037,
    18204, 18371, 18537, 18703, 18868, 19032, 19195, 19357, 19519, 19680, 19841, 20000, 20159, 20317, 20475, 20631,
    20787, 20942, 21096, 21250, 21403, 21554, 21705, 21856, 22005, 22154, 22301, 22448, 22594, 22739, 22884, 23027,
    23170, 23311, 23452, 23592, 23731, 23870, 24007, 24143, 24279, 24413, 24547, 24680, 24811, 24942, 25072, 25201,
    25329, 25456, 25582, 25708, 25832, 25955, 26077, 26198, 26319, 26438, 26556, 26674, 26790, 26905, 27019, 27133,
    27245, 27356, 27466, 27575, 27683, 27790, 27896, 28001, 28105, 28208, 28310, 28411, 28510, 28609, 28706, 28803,
    28898, 28992, 29085, 29177, 29268, 29358, 29447, 29534, 29621, 29706, 29791, 29874, 29956, 30037, 30117, 30195,
    30273, 30349, 30424, 30498, 30571, 30643, 30714, 30783, 30852, 30919, 30985, 31050, 31113, 31176, 31237, 31297,
    31356, 31414, 31470, 31526, 31580, 31633, 31685, 31736, 31785, 31833, 31880, 31926, 31971, 32014, 32057, 32098,
    32137, 32176, 32213, 32250, 32285, 32318, 32351, 32382, 32412, 32441, 32469, 32495, 32521, 32545, 32567, 32589,
    32609, 32628, 32646, 32663, 32678, 32692, 32705, 32717, 32728, 32737, 32745, 32752, 32757, 32761, 32765, 32766,
    32767, 32766, 32765, 32761, 32757, 32752, 32745, 32737, 32728, 32717, 32705, 32692, 32678, 32663, 32646, 32628,
    32609, 32589, 32567, 32545, 32521, 32495, 32469, 32441, 32412, 32382, 32351, 32318, 32285, 32250, 32213, 32176,
    32137, 32098, 32057, 32014, 31971, 31926, 31880, 31833, 31785, 31736, 31685, 31633, 31580, 31526, 31470, 31414,
    31356, 31297, 31237, 31176, 31113, 31050, 30985, 30919, 30852, 30783, 30714, 30643, 30571, 30498, 30424, 30349,
    30273, 30195, 30117, 30037, 29956, 29874, 29791, 29706, 29621, 29534, 29447, 29358, 29268, 29177, 29085, 28992,
    28898, 28803, 28706, 28609, 28510, 28411, 28310, 28208, 28105, 28001, 27896, 27790, 27683, 27575, 27466, 27356,
    27245, 27133, 27019, 26905, 26790, 26674, 26556, 26438, 26319, 26198, 26077, 25955, 25832, 25708, 25582, 25456,
    25329, 25201, 25072, 24942, 24811, 24680, 24547, 24413, 24279, 24143, 24007, 23870, 23731, 23592, 23452, 23311,
    23170, 23027, 22884, 22739, 22594, 22448, 22301, 22154, 22005, 21856, 21705, 21554, 21403, 21250, 21096, 20942,
    20787, 20631, 20475, 20317, 20159, 20000, 19841, 19680, 19519, 19357, 19195, 19032, 18868, 18703, 18537, 18371,
    18204, 18037, 17869, 17700, 17530, 17360, 17189, 17018, 16846, 16673, 16499, 16325, 16151, 15976, 15800, 15623,
    15446, 15269, 15090, 14912, 14732, 14553, 14372, 14191, 14010, 13828, 13645, 13462, 13279, 13094, 12910, 12725,
    12539, 12353, 12167, 11980, 11793, 11605, 11417, 11228, 11039, 10849, 10659, 10469, 10278, 10087, 9896, 9704,
    9512, 9319, 9126, 8933, 8739, 8545, 8351, 8157, 7962, 7767, 7571, 7375, 7179, 6983, 6786, 6590,
    6393, 6195, 5998, 5800, 5602, 5404, 5205, 5007, 4808, 4609, 4410, 4210, 4011, 3811, 3612, 3412,
    3212, 3012, 2811, 2611, 2410, 2210, 2009, 1809, 1608, 1407, 1206, 1005, 804, 603, 402, 201,
    0, -201, -402, -603, -804, -1005, -1206, -1407, -1608, -1809, -2009, -2210, -2410, -2611, -2811, -3012,
    -3212, -3412, -3612, -3811, -4011, -4210, -4410, -4609, -4808, -5007, -5205, -5404, -5602, -5800, -5998, -6195,
    -6393, -6590, -6786, -6983, -7179, -7375, -7571, -7767, -7962, -8157, -8351, -8545, -8739, -8933, -9126, -9319,
    -9512, -9704, -9896, -10087, -10278, -10469, -10659, -10849, -11039, -11228, -11417, -11605, -11793, -11980, -12167, -12353,
    -12539, -12725, -12910, -13094, -13279, -13462, -13645, -13828, -14010, -14191, -14372, -14553, -14732, -14912, -15090, -15269,
    -15446, -15623, -15800, -15976, -16151, -16325, -16499, -16673, -16846, -17018, -17189, -17360, -17530, -17700, -17869, -18037,
    -18204, -18371, -18537, -18703, -18868, -19032, -19195, -19357, -19519, -19680, -19841, -20000, -20159, -20317, -20475, -20631,
    -20787, -20942, -21096, -21250, -21403, -21554, -21705, -21856, -22005, -22154, -22301, -22448, -22594, -22739, -22884, -23027,
    -23170, -23311, -23452, -23592, -23731, -23870, -24007, -24143, -24279, -24413, -24547, -24680, -24811, -24942, -25072, -25201,
    -25329, -25456, -25582, -25708, -25832, -25955, -26077, -26198, -26319, -26438, -26556, -26674, -26790, -26905, -27019, -27133,
    -27245, -27356, -27466, -27575, -27683, -27790, -27896, -28001, -28105, -28208, -28310, -28411, -28510, -28609, -28706, -28803,
    -28898, -28992, -29085, -29177, -29268, -29358, -29447, -29534, -29621, -29706, -29791, -29874, -29956, -30037, -30117, -30195,
    -30273, -30349, -30424, -30498, -30571, -30643, -30714, -30783, -30852, -30919, -30985, -31050, -31113, -31176, -31237, -31297,
    -31356, -31414, -31470, -31526, -31580, -31633, -31685, -31736, -31785, -31833, -31880, -31926, -31971, -32014, -32057, -32098,
    -32137, -32176, -32213, -32250, -32285, -32318, -32351, -32382, -32412, -32441, -32469, -32495, -32521, -32545, -32567, -32589,
    -32609, -32628, -32646, -32663, -32678, -32692, -32705, -32717, -32728, -32737, -32745, -32752, -32757, -32761, -32765, -32766,
    -32767, -32766, -32765, -32761, -32757, -32752, -32745, -32737, -32728, -32717, -32705, -32692, -32678, -32663, -32646, -32628,
    -32609, -32589, -32567, -32545, -32521, -32495, -32469, -32441, -32412, -32382, -32351, -32318, -32285, -32250, -32213, -32176,
    -32137, -32098, -32057, -32014, -31971, -31926, -31880, -31833, -31785, -31736, -31685, -31633, -31580, -31526, -31470, -31414,
    -31356, -31297, -31237, -31176, -31113, -31050, -30985, -30919, -30852, -30783, -30714, -30643, -30571, -30498, -30424, -30349,
    -30273, -30195, -30117, -30037, -29956, -29874, -29791, -29706, -29621, -29534, -29447, -29358, -29268, -29177, -29085, -28992,
    -28898, -28803, -28706, -28609, -28510, -28411, -28310, -28208, -28105, -28001, -27896, -27790, -27683, -27575, -27466, -27356,
    -27245, -27133, -27019, -26905, -26790, -26674, -26556, -26438, -26319, -26198, -26077, -25955, -25832, -25708, -25582, -25456,
    -25329, -25201, -25072, -24942, -24811, -24680, -24547, -24413, -24279, -24143, -24007, -23870, -23731, -23592, -23452, -23311,
    -23170, -23027, -22884, -22739, -22594, -22448, -22301, -22154, -22005, -21856, -21705, -21554, -21403, -21250, -21096, -20942,
    -20787, -20631, -20475, -20317, -20159, -20000, -19841, -19680, -19519, -19357, -19195, -19032, -18868, -18703, -18537, -18371,
    -18204, -18037, -17869, -17700, -17530, -17360, -17189, -17018, -16846, -16673, -16499, -16325, -16151, -15976, -15800, -15623,
    -15446, -15269, -15090, -14912, -14732, -14553, -14372, -14191, -14010, -13828, -13645, -13462, -13279, -13094, -12910, -12725,
    -12539, -12353, -12167, -11980, -11793, -11605, -11417, -11228, -11039, -10849, -10659, -10469, -10278, -10087, -9896, -9704,
    -9512, -9319, -9126, -8933, -8739, -8545, -8351, -8157, -7962, -7767, -7571, -7375, -7179, -6983, -6786, -6590,
    -6393, -6195, -5998, -5800, -5602, -5404, -5205, -5007, -4808, -4609, -4410, -4210, -4011, -3811, -3612, -3412,
    -3212, -3012, -2811, -2611, -2410, -2210, -2009, -1809, -1608, -1407, -1206, -1005, -804, -603, -402, -201,
};

static int16_t sin_q(uint32_t phase) {
    uint32_t idx = (phase >> 22) & 1023u;
    return kSin[idx];
}
static int16_t cos_q(uint32_t phase) { return sin_q(phase + 0x40000000u); }

/* ---------- synthetic CVBS (NTSC, luma) ---------- */
static uint32_t g_noise_amp;      /* AWGN amplitude for host NR verification (0=off) */
static uint32_t g_rng = 0x13572468u;
static int16_t g_noise_val[4];
static int g_noise_idx;
static int16_t noise_sample(void)
{
    if (!g_noise_amp) return 0;
    if (g_noise_idx == 0) {
        for (int k = 0; k < 4; k++) {
            uint32_t x = g_rng;
            x ^= x << 13; x ^= x >> 17; x ^= x << 5; g_rng = x;
            /* difference of two uniforms ~ triangular, cheap Gaussian-ish */
            int32_t u = (int32_t)((x >> 8) & 0xffffu) - 32768;
            g_noise_val[k] = (int16_t)(u * (int32_t)g_noise_amp / 32768);
        }
    }
    int16_t v = g_noise_val[g_noise_idx];
    g_noise_idx = (g_noise_idx + 1) & 3;
    return v;
}

static float g_line_in_line;      /* fractional sample position inside current line */
static int   g_line_index;        /* 0..FIELD_LINES-1 */
static int   g_field_line;        /* line within field */
static int   g_field_count;
static uint32_t g_marker;         /* moving marker column */
static uint32_t g_phase;          /* FM phase accumulator */
static int g_marker_fixed;        /* 1 = keep marker off the measured area */

static void reset_gen(void)
{
    g_line_in_line = 0.0f;
    g_field_line = 0;
    g_field_count = 0;
    g_marker = g_marker_fixed ? 5u : 0u;
    g_phase = 0;
    g_rng = 0x13572468u;
    g_noise_idx = 0;
}

static float cvbs_at(int line, int s, int field)
{
    (void)field;
    /* vertical blanking: 3 broad sync pulses + 3 equalizing lines */
    if (line < 3) {
        if (s < 419) return 0.0f;             /* 27.3 us broad sync */
        return 0.30f;
    }
    if (line < 6) {
        int half = 35;                        /* ~2.3 us pulses */
        return ((s / half) & 1) ? 0.30f : 0.0f;
    }
    if (line < 6 + ACTIVE_LINES) {
        if (s < 72) return 0.0f;              /* H-sync 4.7 us */
        if (s < 144) return 0.30f;            /* back porch */
        if (s < 952) {                        /* active video */
            int x = (s - 144) * OUT_W / 808;
            if (x >= (int)g_marker && x < (int)g_marker + 24) return 0.95f;
            int bar = x * 8 / OUT_W;          /* 8 grey bars 0.35..0.95 */
            return 0.35f + 0.60f * (float)bar / 7.0f;
        }
        return 0.30f;                          /* front porch */
    }
    if (s < 72) return 0.0f;                   /* remaining blanking lines: H-sync */
    return 0.30f;
}

/* Generate `count` interleaved int16 I/Q samples of FM-modulated CVBS. */
static void gen_iq(int16_t *out, int count)
{

    const float dev_hz = 4.0e6f;               /* +-2 MHz deviation */
    for (int n = 0; n < count; n++) {
        float v = cvbs_at(g_field_line, (int)g_line_in_line, g_field_count);
        int64_t inc = (int64_t)((v - 0.5f) * dev_hz * 4294967296.0f / (float)FS);
        g_phase += (uint32_t)(int32_t)inc;
        out[2 * n] = (int16_t)((int32_t)cos_q(g_phase) + noise_sample());
        out[2 * n + 1] = (int16_t)((int32_t)sin_q(g_phase) + noise_sample());
        g_line_in_line += 1.0f;
        if (g_line_in_line >= LINE_LEN) {
            g_line_in_line -= LINE_LEN;
            g_field_line++;
            if (g_field_line >= FIELD_LINES) {
                g_field_line = 0;
                g_field_count++;
                if (!g_marker_fixed)
                    g_marker = (uint32_t)((g_field_count * 40) % (OUT_W - 24));
            }
        }
    }
}

#ifdef HOST_TEST
static uint32_t px_clean[OUT_W * OUT_H];
static uint32_t px_noisy_off[OUT_W * OUT_H];
static uint32_t px_noisy_on[OUT_W * OUT_H];
static uint32_t px_prev_field[OUT_W * OUT_H];

static double luma_mean_abs_diff(const uint32_t *a, const uint32_t *b)
{
    double acc = 0.0; int n = 0;
    for (int y = 30; y < 210; y++) {
        for (int x = 80; x < 560; x++) {
            uint32_t pa = a[y * OUT_W + x], pb = b[y * OUT_W + x];
            int ya = ((pa >> 16 & 255) * 77 + (pa >> 8 & 255) * 150 + (pa & 255) * 29) >> 8;
            int yb = ((pb >> 16 & 255) * 77 + (pb >> 8 & 255) * 150 + (pb & 255) * 29) >> 8;
            int d = ya - yb; if (d < 0) d = -d;
            acc += d; n++;
        }
    }
    return n ? acc / (double)n : 0.0;
}

static double psnr_vs(const uint32_t *a, const uint32_t *b)
{
    double mse = 0.0; int n = 0;
    for (int y = 30; y < 210; y++) {
        for (int x = 80; x < 560; x++) {
            uint32_t pa = a[y * OUT_W + x], pb = b[y * OUT_W + x];
            for (int sh = 0; sh <= 16; sh += 8) {
                int ch = (pa >> sh) & 255, rc = (pb >> sh) & 255;
                int d = ch - rc; mse += (double)(d * d); n++;
            }
        }
    }
    mse /= (double)n;
    if (mse <= 1e-9) return 99.0;
    return 10.0 * log10((255.0 * 255.0) / mse);
}

/* Run `fields` fields with AWGN amplitude `noise` and NR on/off.
 * Returns the temporal pixel noise: average luma standard deviation measured on
 * flat patches of the static test bars over many fields. */
static double run_case_ex(int noise, int nr, float alpha, float lo, float hi, int fields, uint32_t *out_px)
{
    static fm_cvbs_demod_t d;
    static int16_t iq[65536];
    g_marker_fixed = 1;
    reset_gen();
    g_noise_amp = (uint32_t)noise;
    fm_cvbs_init(&d, FS, 1);
    fm_cvbs_set_nr(&d, nr, alpha, lo, hi);
    double s1 = 0.0, s2 = 0.0;
    int frames = 0;
    int done = 0;
    while (done < fields) {
        gen_iq(iq, 32768);
        int got = fm_cvbs_process_i16(&d, iq, 32768);
        if (got > 0) {
            fm_cvbs_blit_640x360(&d, px_prev_field, OUT_W);
            memcpy(out_px, px_prev_field, sizeof(px_prev_field));
            done += got;
            if (done > 20) {
                /* sample a small window centered inside the 4th grey bar so
                 * horizontal sync jitter stays within the flat area */
                for (int y = 100; y < 140; y += 10) {
                    for (int x = 300; x < 340; x += 10) {
                        uint32_t p = out_px[y * OUT_W + x];
                        int l = ((p >> 16 & 255) * 77 + (p >> 8 & 255) * 150 + (p & 255) * 29) >> 8;
                        s1 += l; s2 += (double)l * l;
                    }
                }
                frames++;
            }
        }
    }
    if (frames < 2) return 0.0;
    int n = frames * 4 * 4; /* 4 rows x 4 cols */
    double mean = s1 / (double)n;
    double var = s2 / (double)n - mean * mean;
    return var > 0.0 ? sqrt(var) : 0.0;
}

static void write_ppm(const char *path, const uint32_t *px)
{
    FILE *f = fopen(path, "wb");
    if (!f) return;
    fprintf(f, "P6\n%d %d\n255\n", OUT_W, OUT_H);
    for (int i = 0; i < OUT_W * OUT_H; i++) {
        uint32_t p = px[i];
        unsigned char rgb[3] = { (p >> 16) & 0xff, (p >> 8) & 0xff, p & 0xff };
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
}

static double run_case(int noise, int nr, int fields, uint32_t *out_px)
{
    return run_case_ex(noise, nr, 0.45f, 6.0f, 40.0f, fields, out_px);
}

int main(int argc, char **argv)
{
    (void)argc; (void)argv;
    double t_clean = run_case(0, 0, 60, px_clean);
    double t_off   = run_case(250, 0, 60, px_noisy_off);
    double p_off   = psnr_vs(px_noisy_off, px_clean);
    fprintf(stderr, "clean  : temporal_noise=%.2f\n", t_clean);
    fprintf(stderr, "noisy(250) NR off: temporal_noise=%.2f  PSNR=%.2f dB\n", t_off, p_off);
    const float alphas[3] = {0.45f, 0.60f, 0.70f};
    const float his[3] = {40.0f, 60.0f, 80.0f};
    for (int k = 0; k < 3; k++) {
        double t = run_case_ex(250, 1, alphas[k], 6.0f, his[k], 60, px_noisy_on);
        double p = psnr_vs(px_noisy_on, px_clean);
        fprintf(stderr, "noisy(250) NR on alpha=%.2f hi=%.0f: temporal_noise=%.2f  PSNR=%.2f dB\n",
                alphas[k], his[k], t, p);
    }
    write_ppm("/tmp/selftest_clean.ppm", px_clean);
    write_ppm("/tmp/selftest_noisy_nr_off.ppm", px_noisy_off);
    write_ppm("/tmp/selftest_noisy_nr_on.ppm", px_noisy_on);
    return 0;
}
#else
#include <stdint.h>

int main(int argc, char **argv)
{
    (void)argc; (void)argv;
    static fm_cvbs_demod_t demod;
    fm_cvbs_demod_t *d = &demod;
    fm_cvbs_init(d, FS, 1);
    static int16_t iq[65536];
    uint32_t seq = 0;
    int frames_seen = 0;
    int fields_done = 0;
    for (;;) {
        gen_iq(iq, 32768);
        frames_seen += fm_cvbs_process_i16(d, iq, 32768);
        if (frames_seen > 0) {
            frames_seen = 0;
            fields_done++;
            static uint32_t hdr[16];
            static uint32_t px[OUT_W * OUT_H];
            hdr[0] = 0x5244534fu; hdr[1] = OUT_W; hdr[2] = OUT_H; hdr[3] = ++seq;
            hdr[4] = 1; hdr[5] = 0; hdr[6] = (uint32_t)(int32_t)-50;
            hdr[7] = 0; hdr[8] = 100;
            fm_cvbs_blit_640x360(d, px, OUT_W);
            long fd = sys_openat(AT_FDCWD, CANVAS_TMP, O_WRONLY | O_CREAT | O_TRUNC, 0644);
            if (fd >= 0) {
                sys_write((int)fd, hdr, sizeof(hdr));
                sys_write((int)fd, px, sizeof(px));
                sys_close((int)fd);
                sys_rename(CANVAS_TMP, CANVAS_DST);
            }
            sys_sleep_ms(35);
        }
        (void)fields_done;
    }
    return 0;
}

__attribute__((naked)) void _start(void)
{
    __asm__ volatile(
        "ldr x0, [sp]\n\t"
        "add x1, sp, #8\n\t"
        "bl main\n\t"
        "mov x8, #94\n\t"
        "svc #0\n\t"
    );
}
#endif
