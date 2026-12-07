/*
 * mod_analog_switch — append an "ANALOG" row to the stock goggles'
 * "Status -> switch -> select aircraft" list (DuStatusMenuUavSwitchItemMenuDataSource).
 *
 * How it works (fw 1600, verified by disassembly):
 *   Size()  returns a count stored in an EW auto-object at +0x26c   (max 13)
 *   At(i)   index-checks i < 13 and returns a radio-group menu item
 *   Both are called DIRECTLY (not through the class vtable), so they must be
 *   patched in code/data:
 *     1. the auto-object count is bumped by one (data patch),
 *     2. At() is inline-hooked (its first 16 bytes contain no PC-relative
 *        instructions, so a trampoline copy is safe); for index == original
 *        count we return a freshly built template item with caption "ANALOG"
 *        and an activation callback that queues "source analog" for the daemon.
 *   SELinux must be permissive (mmap RWX + code patch is denied otherwise).
 *
 * Flags:
 *   /data/local/tmp/odji/analog-switch-on    enable
 *   /data/local/tmp/odji/analog-switch-safe  duplicate row only, no caption/action
 * Log: /data/local/tmp/odji/analog-switch.log
 *
 * MIT, part of Goggles3-Toolkit.
 */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/mman.h>

#include "../../api.h"

#define AS_DIR   "/data/local/tmp/odji"
#define AS_LOG   AS_DIR "/analog-switch.log"
#define AS_FLAG  AS_DIR "/analog-switch-on"
#define AS_SAFE  AS_DIR "/analog-switch-safe"
#define AS_CMD   AS_DIR "/analog.cmd"

/* file vaddrs in the pulled libew_gls.so (fw1600) */
#define VADDR_SIZE_FN   0x908570UL
#define GLOBAL_DESC0    0x6cae5b8UL
#define GLOBAL_DESC1    0x6cae5c0UL
#define AUTO_COUNT_OFF  0x26c

typedef int   (*fn_size)(void *);
typedef void *(*fn_at)(void *, int);
typedef void *(*fn_getauto)(void *, void *);
typedef void *(*fn_newstr)(const char *);
typedef void  (*fn_setcap)(void *, void *);
typedef void  (*fn_setact)(void *, void *, void *);

static fn_size    g_size;        /* trampoline */
static fn_at      g_at;          /* trampoline */
static void      *g_autoobj;
static fn_newstr  g_newstr;
static fn_setcap  g_setcap;
static fn_setact  g_setact;
static int        g_done;

static void as_log(const char *fmt, ...)
{
    FILE *f = fopen(AS_LOG, "a");
    if (!f) return;
    va_list ap; va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap); fputc('\n', f); fclose(f);
}

static int as_is_ui(void)
{
    char comm[32] = {0};
    FILE *f = fopen("/proc/self/comm", "r");
    if (!f) return 0;
    if (!fgets(comm, sizeof comm, f)) comm[0] = 0;
    fclose(f);
    return strstr(comm, "dji_glasses") != NULL;
}

static inline void as_flush(void *p, unsigned long len)
{
    unsigned long a = (unsigned long)p;
    for (unsigned long o = 0; o < len; o += 64)
        __asm__ volatile("dc cvau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (unsigned long o = 0; o < len; o += 64)
        __asm__ volatile("ic ivau, %0" :: "r"(a + o) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

/* 16-byte absolute branch: ldr x16,#8 ; br x16 ; .quad target */
static void as_branch(uint8_t out[16], void *target)
{
    uint32_t insn[2] = { 0x58000050u, 0xD61F0200u };
    memcpy(out, insn, 8);
    memcpy(out + 8, &target, 8);
}

static int as_inline_hook(void *target, void *hook, void **tramp_out)
{
    uint8_t saved[16];
    memcpy(saved, target, 16);
    void *tramp = mmap(NULL, 4096, PROT_READ | PROT_WRITE | PROT_EXEC,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (tramp == MAP_FAILED) { as_log("mmap trampoline failed"); return 0; }
    memcpy(tramp, saved, 16);
    as_branch((uint8_t *)tramp + 16, (uint8_t *)target + 16);
    as_flush(tramp, 32);

    unsigned long page = (unsigned long)target & ~4095UL;
    if (mprotect((void *)page, 4096, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) {
        as_log("mprotect text failed"); return 0;
    }
    as_branch((uint8_t *)target, hook);
    as_flush(target, 16);
    mprotect((void *)page, 4096, PROT_READ | PROT_EXEC);
    *tramp_out = tramp;
    return 1;
}


/* ---- diagnostics: where does a switch-list item keep its caption text? ---- */
static int as_printable_run(const unsigned char *b, int n)
{
    int run = 0, best = 0;
    for (int i = 0; i < n; i++) {
        if (b[i] >= 0x20 && b[i] < 0x7f) { run++; if (run > best) best = run; }
        else run = 0;
    }
    return best;
}

static int as_safe_read(unsigned long addr, void *buf, int len)
{
    int fd = open("/proc/self/mem", O_RDONLY);
    if (fd < 0) return -1;
    ssize_t n = pread(fd, buf, len, (off_t)addr);
    close(fd);
    return n == len ? 0 : -1;
}

static int as_printable_run2(const unsigned char *b, int n)
{
    int run = 0, best = 0;
    for (int i = 0; i < n; i++) {
        if (b[i] >= 0x20 && b[i] < 0x7f) { run++; if (run > best) best = run; }
        else run = 0;
    }
    return best;
}

static void as_text_at(unsigned long addr, char *out, int outn)
{
    unsigned char b[96];
    out[0] = 0;
    if (as_safe_read(addr, b, sizeof b) != 0) return;
    int k = 0;
    for (int i = 0; i < 96 && k < outn - 1; i++) {
        if (b[i] >= 0x20 && b[i] < 0x7f) out[k++] = (char)b[i];
        else if (b[i] == 0 && k > 0) break;
    }
    out[k] = 0;
}

static void as_scan_item_strings(void *item, void *item0)
{
    if (!item) return;
    unsigned long base = (unsigned long)item, base0 = (unsigned long)item0;
    as_log("diag item=%p vptr=%p v0x1b0=%p", item, *(void **)item,
           ((void **)*(void **)item)[0x1b0 / 8]);
    for (unsigned long off = 0; off < 0x2000; off += 8) {
        unsigned long v = 0, v0 = 0;
        if (as_safe_read(base + off, &v, 8) != 0) break;
        if (v < 0x7000000000UL || v > 0x8000000000UL) continue;
        char txt[48]; as_text_at(v, txt, sizeof txt);
        int pr = as_printable_run2((const unsigned char *)txt, (int)strlen(txt));
        if (pr < 6) continue;
        as_log("diag off=0x%lx ptr=%p text='%s'", off, (void *)v, txt);
        if (item0) {
            if (as_safe_read(base0 + off, &v0, 8) == 0 && v0 != v) {
                char t0[48]; as_text_at(v0, t0, sizeof t0);
                as_log("diag   item0 off=0x%lx ptr0=%p text0='%s'", off, (void *)v0, t0);
            }
        }
    }
}

/* ---------- activation ---------- */
static void as_analog_action(void *user)
{
    (void)user;
    int fd = open(AS_CMD, O_WRONLY | O_CREAT | O_APPEND, 0666);
    if (fd >= 0) { write(fd, "source analog\nlock\n", 20); close(fd); }
    /* show the live analog picture: the overlay mod paints the daemon canvas
     * over the scanout buffers while this flag exists */
    fd = open(AS_DIR "/analog-on", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd >= 0) close(fd);
    unlink(AS_DIR "/analog-user-off");
    as_log("ANALOG row activated -> queued source analog + lock, analog-on opened");
}

/* ---------- Size() hook: returns live count + 1 ---------- */
static int as_hook_size(void *ds)
{
    (void)ds;
    if (!g_autoobj) return 0;
    int n = *(int *)((char *)g_autoobj + AUTO_COUNT_OFF);
    if (n < 0 || n > 64) return 0;
    static int last = -1;
    if (n != last) { as_log("Size() ds=%p live_count=%d -> %d", ds, n, n + 1); last = n; }
    return n + 1;
}

/* ---------- At() hook ---------- */
static void *as_hook_at(void *ds, int index)
{
    int count = g_autoobj ? *(int *)((char *)g_autoobj + AUTO_COUNT_OFF) : -1;
    if (index >= count - 1)
        as_log("At(ds=%p, index=%d) live_count=%d", ds, index, count);
    if (index == count && g_at) {
        void *p0 = g_at(ds, 0);
        void *p12 = g_at(ds, 12);   /* a distinct stored item if the LUT has 13 slots */
        void *item = p12 ? p12 : p0;
        as_log("At(%d): templates idx0=%p idx12=%p chosen=%p (same=%d)",
               index, p0, p12, item, p0 == p12);
        if (item && !odji_flag_enabled(AS_SAFE)) {
            if (odji_flag_enabled(AS_DIR "/sniff-on")) as_scan_item_strings(item, p0);
            void *str = g_newstr ? g_newstr("ANALOG") : 0;
            if (str) {
                /* the canonical caption path: MxBindableBaseRadioGroupMenuItem_
                 * InitializeWithData calls vtable slot +0x1b0 with an EwString,
                 * so use the same virtual setter instead of guessing fields. */
                void **vt = *(void ***)item;
                void (*setcap)(void *, void *) = vt ? (void (*)(void *, void *))vt[0x1b0 / 8] : 0;
                if (setcap) {
                    setcap(item, str);
                    as_log("caption set via vtable+0x1b0=%p", (void *)setcap);
                } else {
                    as_log("vtable caption setter missing");
                }
                *(void **)((char *)item + 0x8b8) = str;   /* fallback field */
            }
            if (g_at) {
                void (*setidx)(void *, int) = (void (*)(void *, int))
                    dlsym((void *)0, "MxBindableBaseRadioGroupMenuItem_OnSetMyIndex");
                if (setidx) { setidx(item, index); as_log("myIndex set"); }
            }
            if (g_setact) {
                g_setact(item, (void *)as_analog_action, 0);
                as_log("activation set");
            }
        }
        return item;
    }
    return g_at ? g_at(ds, index) : 0;
}

/* ---------- setup ---------- */
static int as_setup(void)
{
    void *size_fn = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size");
    void *at_fn   = dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_At");
    g_newstr  = (fn_newstr)dlsym((void *)0, "EwNewStringAnsi");
    g_setcap  = (fn_setcap)dlsym((void *)0, "MxBindableMenuItem_OnSetCaption");
    g_setact  = (fn_setact)dlsym((void *)0, "MxBindableMenuItem_OnSetOnActivate");
    fn_getauto getauto = (fn_getauto)dlsym((void *)0, "EwGetAutoObject");
    if (!size_fn || !at_fn || !getauto || !g_newstr || !g_setcap) {
        as_log("missing symbols size=%p at=%p auto=%p str=%p cap=%p",
               size_fn, at_fn, getauto, g_newstr, g_setcap);
        return 0;
    }

    unsigned long delta = (unsigned long)size_fn - VADDR_SIZE_FN;
    void *desc0 = *(void **)(delta + GLOBAL_DESC0);
    void *desc1 = *(void **)(delta + GLOBAL_DESC1);
    void *obj = getauto(desc0, desc1);
    if (!obj) { as_log("EwGetAutoObject returned null"); return 0; }
    int count = *(int *)((char *)obj + AUTO_COUNT_OFF);
    as_log("auto object=%p count=%d", obj, count);
    if (count < 0 || count > 32) { as_log("unexpected count %d, refusing", count); return 0; }

    if (!as_inline_hook(at_fn, (void *)as_hook_at, (void **)&g_at)) {
        as_log("inline hook At failed"); return 0;
    }
    if (!as_inline_hook(size_fn, (void *)as_hook_size, (void **)&g_size)) {
        as_log("inline hook Size failed"); return 0;
    }
    g_autoobj = obj;
    as_log("hooks installed: Size orig=%p tramp=%p At orig=%p tramp=%p (initial count=%d)",
           size_fn, g_size, at_fn, g_at, count);
    as_log("template strategy: At(12) first, At(0) fallback");
    return 1;
}

static void *as_thread(void *arg)
{
    (void)arg;
    as_log("late thread started (pid %d)", (int)getpid());
    for (int i = 0; i < 120; i++) {
        usleep(250000);
        if (!dlsym((void *)0, "EwGetAutoObject")) continue;
        if (!dlsym((void *)0, "DuStatusMenuUavSwitchItemMenuDataSource_Size")) continue;
        if (as_setup()) { g_done = 1; return NULL; }
        usleep(500000);
    }
    as_log("setup timeout");
    return NULL;
}

static pthread_t g_thr;

static int as_init(void)
{
    if (!as_is_ui()) return 0;
    if (!odji_flag_enabled(AS_FLAG)) { as_log("disabled (no analog-switch-on)"); return 0; }
    as_log("init v0.6");
    if (pthread_create(&g_thr, NULL, as_thread, NULL) != 0) return -1;
    return 0;
}

static void as_exit(void) { if (g_done) pthread_join(g_thr, NULL); }

static const odji_mod_t g_mod = {
    .name = "analog-switch",
    .version = "0.7.0",
    .api_version = ODJI_MOD_API_VERSION,
    .init = as_init,
    .exit = as_exit,
    .register_menu = NULL,
};

ODJI_MOD_API_EXPORT const odji_mod_t *odji_mod_entry(void)
{
    return &g_mod;
}
