/* mod_switchopen — read-only recon: locate DuStatusMenuUavSwitchButton objects
 * in the stock UI heap so the host can invoke its activateAction remotely
 * (opens the "切换/选择图传" screen for testing without a user). */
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

#define SO_LOG "/data/local/tmp/odji/switchopen.log"
#define VADDR_SIZE_FN 0x908570UL
#define GLOBAL_DESC0 0x6cae5b8UL
#define GLOBAL_DESC1 0x6cae5c0UL
#define AUTO_COUNT_OFF 0x26c

static void so_log(const char *fmt, ...)
{
    FILE *f = fopen(SO_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt); vfprintf(f, fmt, ap); va_end(ap);
    fputc('\n', f); fclose(f);
}

static int so_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

typedef void *(*fg_auto)(void *, void *);

static long g_vt_button;
static long g_autoobj;

static void scan_region(unsigned long lo, unsigned long hi, const char *tag)
{
    if (hi <= lo || hi - lo > 0x40000000UL) return;
    int fd = open("/proc/self/mem", O_RDONLY);
    if (fd < 0) return;
    static uint8_t buf[1 << 20];
    int hits = 0;
    for (unsigned long a = lo; a < hi && hits < 20; a += sizeof buf) {
        size_t want = (hi - a < sizeof buf) ? (size_t)(hi - a) : sizeof buf;
        ssize_t n = pread(fd, buf, want, (off_t)a);
        if (n <= 0) break;
        for (ssize_t i = 0; i + 8 <= n; i += 8) {
            long v;
            memcpy(&v, buf + i, 8);
            if (v == g_vt_button) {
                unsigned long obj = a + (unsigned long)i;
                so_log("%s: button candidate obj=0x%lx", tag, obj);
                hits++;
                if (hits >= 20) break;
            }
        }
    }
    close(fd);
}

static void *so_thread(void *arg)
{
    (void)arg;
    so_log("thread start pid=%d", (int)getpid());
    g_vt_button = (long)dlsym((void *)0, "__vmt_DuStatusMenuUavSwitchButton");
    so_log("vtable __vmt_DuStatusMenuUavSwitchButton=%p", (void *)g_vt_button);
    if (!g_vt_button) return NULL;

    void *size_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    fg_auto getauto = (fg_auto)dlsym((void *)0, "EwGetAutoObject");
    if (size_fn && getauto) {
        unsigned long delta = (unsigned long)size_fn - VADDR_SIZE_FN;
        void *d0 = *(void **)(delta + GLOBAL_DESC0);
        void *d1 = *(void **)(delta + GLOBAL_DESC1);
        void *obj = getauto(d0, d1);
        so_log("auto obj=%p desc0=%p desc1=%p", obj, d0, d1);
        if (obj) {
            g_autoobj = (long)obj;
            /* scan the auto object + following objects (data source lives nearby) */
            scan_region((unsigned long)obj & ~0xFFFUL, ((unsigned long)obj & ~0xFFFUL) + 0x8000, "autoobj");
        }
    }

    FILE *m = fopen("/proc/self/maps", "r");
    if (!m) return NULL;
    char line[512];
    unsigned long lo, hi; char perms[8]; char path[256];
    while (fgets(line, sizeof line, m)) {
        path[0] = 0;
        if (sscanf(line, "%lx-%lx %7s %*s %*s %*s %255[^\n]", &lo, &hi, perms, path) < 3) continue;
        if (perms[0] != 'r' || perms[1] != 'w') continue;
        if (strstr(line, "dmabuf") || strstr(line, "/dev/")) continue;
        if (path[0] && path[0] != '[') continue;    /* anonymous/bionic only */
        if (hi - lo < 0x1000) continue;
        scan_region(lo, hi, "heap");
    }
    fclose(m);
    so_log("scan done");
    return NULL;
}

static pthread_t g_thr;
static int so_init(void)
{
    if (!so_is_ui()) return 0;
    so_log("init");
    if (pthread_create(&g_thr, NULL, so_thread, NULL) != 0) return -1;
    return 0;
}
static void so_exit(void) { pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "switchopen", .version = "0.1.0", .api_version = ODJI_MOD_API_VERSION,
    .init = so_init, .exit = so_exit, .register_menu = NULL,
};
ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void) { return &g_mod; }
