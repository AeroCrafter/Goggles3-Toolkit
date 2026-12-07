/* mod_dsscan — read-only: find the live DuStatusMenuUavSwitchItemMenuDataSource
 * object in the stock UI heap (object[0] == runtime vtable of its class) so the
 * host can exercise At()/Size() with a real data-source argument. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include "../../api.h"

#define DS_LOG "/data/local/tmp/odji/dsscan.log"
#define DS_OUT "/data/local/tmp/odji/ds-found"
#define VADDR_SIZE_FN 0x908570UL
#define VADDR_VT_DS   0x6c94ec0UL

static void ds_log(const char *fmt, ...)
{
    FILE *f = fopen(DS_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}
static int ds_is_ui(void)
{
    char comm[32] = {0}; FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static void *ds_thread(void *arg)
{
    (void)arg;
    void *size_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    if (!size_fn) { ds_log("no Size symbol"); return NULL; }
    unsigned long delta = (unsigned long)size_fn - VADDR_SIZE_FN;
    unsigned long want = delta + VADDR_VT_DS;
    ds_log("delta=%lx want_vt=%lx", delta, want);

    FILE *m = fopen("/proc/self/maps", "r");
    if (!m) return NULL;
    int fd = open("/proc/self/mem", O_RDONLY);
    if (fd < 0) { fclose(m); return NULL; }
    static uint8_t buf[1 << 20];
    char line[512];
    int hits = 0;
    unsigned long total = 0;
    while (fgets(line, sizeof line, m) && hits < 12 && total < 400UL * 1024 * 1024) {
        unsigned long lo, hi; char perms[8];
        if (sscanf(line, "%lx-%lx %7s", &lo, &hi, perms) != 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        if (strstr(line, "dmabuf") || strstr(line, "/dev/")) continue;
        unsigned long sz = hi - lo;
        if (sz < 0x1000 || sz > 64UL * 1024 * 1024) continue;
        for (unsigned long a = lo; a + 8 <= hi && hits < 12; a += sizeof buf) {
            size_t n = (hi - a < sizeof buf) ? (size_t)(hi - a) : sizeof buf;
            ssize_t got = pread(fd, buf, n, (off_t)a);
            if (got <= 0) break;
            total += got;
            for (ssize_t i = 0; i + 8 <= got; i += 8) {
                unsigned long v;
                memcpy(&v, buf + i, 8);
                if (v == want) {
                    char out[64];
                    int on = snprintf(out, sizeof out, "%lx\n", a + (unsigned long)i);
                    int of = open(DS_OUT, O_WRONLY | O_CREAT | O_APPEND, 0666);
                    if (of >= 0) { write(of, out, on); close(of); }
                    ds_log("candidate ds=%lx", a + (unsigned long)i);
                    hits++;
                    if (hits >= 12) break;
                }
            }
            if (total >= 400UL * 1024 * 1024) break;
        }
    }
    close(fd); fclose(m);
    ds_log("scan done hits=%d bytes=%lu", hits, total);
    return NULL;
}
static pthread_t g_thr;
static int ds_init(void)
{
    if (!ds_is_ui()) return 0;
    ds_log("init");
    if (pthread_create(&g_thr, NULL, ds_thread, NULL) != 0) return -1;
    return 0;
}
static void ds_exit(void) { pthread_join(g_thr, NULL); }
static const odji_mod_t g_mod = {
    .name = "dsscan", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = ds_init, .exit = ds_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
