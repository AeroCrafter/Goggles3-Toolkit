/* g3inject.c — remote dlopen injector for a running Goggles 3 process.
 *
 * Freestanding aarch64 (static, no libc).  Usage:  g3inject <pid> <path.so>
 *
 * Attaches to every thread of <pid> with ptrace, calls libc mmap() in the
 * target to get a RWX scratch page, writes the .so path there, then calls
 * libdl dlopen(path, RTLD_NOW) in the target.  The loader's constructor runs
 * inside the target, so the ODJI mods start in the *stock* UI process (with a
 * working display and input path) instead of a manually respawned one.
 *
 * Requires SELinux permissive (ptrace is denied while enforcing).
 * Offsets below are for the fw 01.00.1600 system image (libc/libdl).
 */
#include <stdint.h>
#include <stddef.h>

#define SYS_ptrace     117
#define SYS_wait4      260
#define SYS_openat     56
#define SYS_read       63
#define SYS_close      57
#define SYS_write      64
#define SYS_getdents64 61
#define SYS_nanosleep  101
#define SYS_exit_group 94
#define SYS_pread64    67
#define SYS_lseek      62
#define SYS_process_vm_readv 270
#define SYS_mmap 222
#define SYS_nanosleep 101

#define AT_FDCWD (-100)
#define O_RDONLY 0

#define PTRACE_POKEDATA 5
#define PTRACE_CONT     7
#define PTRACE_GETREGSET 0x4204
#define PTRACE_SETREGSET 0x4205
#define PTRACE_SEIZE     0x4206
#define PTRACE_INTERRUPT 0x4207
#define NT_PRSTATUS     1
#define PTRACE_DETACH   17

/* fw 1600 offsets (file vaddrs in the pulled libs) */
#define LIBC_MMAP_OFF  0x6fd88UL
#define LIBDL_DLOPEN_OFF 0xef8UL

struct regs { uint64_t x[31]; uint64_t sp; uint64_t pc; uint64_t pstate; };

void *memcpy(void *dst, const void *src, unsigned long n)
{
    unsigned char *d = dst; const unsigned char *s = src;
    while (n--) *d++ = *s++;
    return dst;
}

static uint8_t g_maps[1 << 20];
static uint8_t g_scan[1 << 20];
static char g_path[256];

static long sys(long n, long a, long b, long c, long d, long e, long f)
{
    register long x0 __asm__("x0") = a; register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c; register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e; register long x5 __asm__("x5") = f;
    register long x8 __asm__("x8") = n;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x8) : "memory");
    return x0;
}
#define sys1(n,a) sys((n),(long)(a),0,0,0,0,0)
#define sys2(n,a,b) sys((n),(long)(a),(long)(b),0,0,0,0)
#define sys3(n,a,b,c) sys((n),(long)(a),(long)(b),(long)(c),0,0,0)
#define sys4(n,a,b,c,d) sys((n),(long)(a),(long)(b),(long)(c),(long)(d),0,0)

static void puts_(const char *s) { long n = 0; while (s[n]) n++; sys3(SYS_write, 1, s, n); }
static void hex_(unsigned long v) { char b[19]; int i = 17; b[18] = '\n'; b[17] = 0; if (!v) { puts_("0"); return; }
    while (v) { int d = (int)(v & 15); b[i--] = (char)(d < 10 ? '0' + d : 'a' + d - 10); v >>= 4; }
    sys3(SYS_write, 1, &b[i + 1], 18 - i - 1); }
static void num_(long v) { char b[24]; int i = 22; b[23] = '\n'; int neg = v < 0; if (neg) v = -v;
    if (!v) b[i--] = '0'; while (v) { b[i--] = (char)('0' + v % 10); v /= 10; }
    if (neg) b[i--] = '-'; sys3(SYS_write, 1, &b[i + 1], 22 - i); }
static int atoi_(const char *s) { int v = 0; while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0'); return v; }

static long read_all(const char *path, uint8_t *buf, long cap)
{
    long fd = sys4(SYS_openat, AT_FDCWD, path, O_RDONLY, 0);
    if (fd < 0) return fd;
    long total = 0;
    for (;;) {
        long n = sys3(SYS_read, fd, buf + total, cap - total - 1);
        if (n <= 0) break;
        total += n;
        if (total >= cap - 1) break;
    }
    sys1(SYS_close, fd);
    buf[total] = 0;
    return total;
}

/* find the ELF load base of a file in /proc/<pid>/maps (line with offset 0) */
static unsigned long map_base(int pid, const char *file)
{
    char p[64]; char *q = p; *q++ = '/'; *q++ = 'p'; *q++ = 'r'; *q++ = 'o'; *q++ = 'c'; *q++ = '/';
    char tmp[12]; int n = 0; int v = pid; if (!v) tmp[n++] = '0'; while (v) { tmp[n++] = (char)('0' + v % 10); v /= 10; }
    while (n) *q++ = tmp[--n];
    const char *s = "/maps"; while (*s) *q++ = *s++; *q = 0;
    long len = read_all(p, g_maps, sizeof(g_maps));
    if (len <= 0) return 0;
    char *line = (char *)g_maps;
    while (*line) {
        char *e = line; while (*e && *e != '\n') e++;
        char save = *e; *e = 0;
        /* format: start-end perms offset dev inode path */
        char *str = line;
        unsigned long start = 0, off = 0;
        while (*str && *str != '-') { int d = *str++; if (d >= '0' && d <= '9') start = start * 16 + (unsigned)(d - '0'); else if (d >= 'a' && d <= 'f') start = start * 16 + (unsigned)(d - 'a' + 10); }
        if (*str == '-') str++;
        while (*str && *str != ' ') str++;
        while (*str == ' ') str++;
        while (*str && *str != ' ') str++;      /* perms */
        while (*str == ' ') str++;
        while (*str && *str != ' ') { int d = *str++; if (d >= '0' && d <= '9') off = off * 16 + (unsigned)(d - '0'); else if (d >= 'a' && d <= 'f') off = off * 16 + (unsigned)(d - 'a' + 10); }
        /* substring match of the library name anywhere in the line */
        char *name = str; while (*name && *name != '/') name++;
        int match = 0;
        for (char *q = name; *q; q++) {
            int ok = 1;
            for (int i = 0; file[i]; i++) if (q[i] != file[i]) { ok = 0; break; }
            if (ok) { match = 1; break; }
        }
        if (match && off == 0) { *e = save; return start; }
        *e = save;
        line = *e ? e + 1 : e;
    }
    return 0;
}

static unsigned long peek(int pid, unsigned long addr)
{
    long v = sys4(SYS_ptrace, 1 /*PEEKDATA*/, pid, (void *)addr, 0);
    return (unsigned long)v;
}

struct iovec_ { void *base; uint64_t len; };

static int get_regs(int pid, struct regs *r)
{
    struct iovec_ v = { r, sizeof(*r) };
    return (int)sys4(SYS_ptrace, PTRACE_GETREGSET, pid, NT_PRSTATUS, &v);
}
static int set_regs(int pid, struct regs *r)
{
    struct iovec_ v = { r, sizeof(*r) };
    return (int)sys4(SYS_ptrace, PTRACE_SETREGSET, pid, NT_PRSTATUS, &v);
}

static int wait_timeout(int pid, int *status, int timeout_ms)
{
    struct { long sec, nsec; } ts = { 0, 20 * 1000 * 1000 };  /* 20 ms */
    for (int i = 0; i < timeout_ms / 20; i++) {
        long r = sys4(SYS_wait4, pid, status, 1 /*WNOHANG*/, 0);
        if (r == pid) return 0;
        sys2(SYS_nanosleep, &ts, 0);
    }
    return -1;
}

static long remote_call(int pid, unsigned long fn, long a0, long a1, long a2, long a3, long a4, long a5)
{
    struct regs r, save;
    if (get_regs(pid, &save) < 0) { puts_("getregset failed\n"); return -1; }
    r = save;
    r.x[0] = (uint64_t)a0; r.x[1] = (uint64_t)a1; r.x[2] = (uint64_t)a2;
    r.x[3] = (uint64_t)a3; r.x[4] = (uint64_t)a4; r.x[5] = (uint64_t)a5;
    r.x[30] = 0;               /* lr = 0 -> segfault when the callee returns */
    r.pc = fn;
    long s1 = set_regs(pid, &r);
    long s2 = sys4(SYS_ptrace, PTRACE_CONT, pid, 0, 0);
    int status = 0;
    if (s1 < 0 || s2 < 0) { puts_("remote_call setregs/cont failed\n"); return -1; }
    if (wait_timeout(pid, &status, 5000) != 0) {
        /* The remote call did not return (e.g. the loader construction blocked).
         * Stop the thread again and restore its registers so we never leave the
         * target permanently stopped — that would freeze the UI and hang adbd. */
        puts_("remote_call TIMEOUT; interrupting and restoring\n");
        sys4(SYS_ptrace, PTRACE_INTERRUPT, pid, 0, 0);
        int st2 = 0;
        wait_timeout(pid, &st2, 2000);
        set_regs(pid, &save);
        return -2;
    }
    struct regs out;
    long ret = -1;
    if (get_regs(pid, &out) >= 0) ret = (long)out.x[0];
    set_regs(pid, &save);
    return ret;
}

static void *sys_mmap_raw(void *addr, unsigned long len, long prot, long flags, long fd, long off)
{
    register long x0 __asm__("x0") = (long)addr; register long x1 __asm__("x1") = (long)len;
    register long x2 __asm__("x2") = prot; register long x3 __asm__("x3") = flags;
    register long x4 __asm__("x4") = fd; register long x5 __asm__("x5") = off;
    register long x8 __asm__("x8") = SYS_mmap;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x8) : "memory");
    return (void *)x0;
}

static long vm_read(int pid, unsigned long addr, void *buf, unsigned long len)
{
    /* iovec local {buf,len}, remote {addr,len} */
    struct { void *base; uint64_t len; } lv = { buf, len }, rv = { (void *)addr, len };
    return sys(SYS_process_vm_readv, pid, (long)&lv, 1, (long)&rv, 1, 0);
}

static unsigned long parse_hex(const char *s)
{
    unsigned long v = 0;
    while (*s) { int d = *s++; if (d >= '0' && d <= '9') v = v * 16 + (unsigned)(d - '0');
        else if (d >= 'a' && d <= 'f') v = v * 16 + (unsigned)(d - 'a' + 10);
        else if (d >= 'A' && d <= 'F') v = v * 16 + (unsigned)(d - 'A' + 10); }
    return v;
}

int main(int argc, char **argv)
{
    if (argc >= 4 && argv[1][0] == '-' && argv[1][1] == '-') {
        int op = 0;  /* 1=call 2=dump 3=dlsym */
        if (argv[1][2] == 'c') op = 1; else if (argv[1][2] == 'd') op = 2; else if (argv[1][2] == 's') op = 3; else if (argv[1][2] == 'f') op = 4; else if (argv[1][2] == 'r') op = 5;
        int pid = atoi_(argv[2]);
        long args[6] = {0,0,0,0,0,0};
        for (int i = 0; i < 6 && 4 + i < argc; i++) args[i] = (long)parse_hex(argv[4 + i]);
        int r = 0;
        if (sys4(SYS_ptrace, PTRACE_SEIZE, pid, 0, 0) < 0) { puts_("seize failed\n"); return 1; }
        sys4(SYS_ptrace, PTRACE_INTERRUPT, pid, 0, 0);
        int status = 0; sys4(SYS_wait4, pid, &status, 0, 0);
        if (op == 5) {
            /* argv: --read PID ADDR LEN : stream raw bytes of target memory to stdout */
            unsigned long addr = parse_hex(argv[3]);
            unsigned long len = parse_hex(argv[4]);
            uint8_t *buf = sys_mmap_raw(NULL, 1 << 20, 1 | 2, 0x02 | 0x20, -1, 0);
            while (len) {
                unsigned long chunk = len > (1 << 20) ? (1 << 20) : len;
                long r = vm_read(pid, addr, buf, chunk);
                if (r <= 0) break;
                sys3(SYS_write, 1, buf, r);
                addr += r; len -= (unsigned long)r;
            }
            return 0;
        }
        if (op == 4) {
            /* argv: --find PID VALUE  -> scan rw-p mappings for VALUE (8 bytes), print hits */
            unsigned long want = parse_hex(argv[3]);
            long len = read_all("/proc/self/maps", g_scan, sizeof(g_scan));  /* placeholder */
            (void)len;
            char mp[64]; char *q = mp; const char *pre = "/proc/"; while (*pre) *q++ = *pre++;
            char t2[12]; int n2 = 0; int v2 = pid; if (!v2) t2[n2++] = '0'; while (v2) { t2[n2++] = (char)('0' + v2 % 10); v2 /= 10; }
            while (n2) *q++ = t2[--n2];
            const char *suf = "/maps"; while (*suf) *q++ = *suf++; *q = 0;
            long ml = read_all(mp, g_maps, sizeof(g_maps));
            if (ml <= 0) { puts_("maps read failed\n"); return 1; }
            long fd = sys4(SYS_openat, AT_FDCWD, "/proc/self/mem", O_RDONLY, 0);
            char mempath[64]; q = mempath; pre = "/proc/"; while (*pre) *q++ = *pre++;
            n2 = 0; v2 = pid; if (!v2) t2[n2++] = '0'; while (v2) { t2[n2++] = (char)('0' + v2 % 10); v2 /= 10; }
            while (n2) *q++ = t2[--n2]; suf = "/mem"; while (*suf) *q++ = *suf++; *q = 0;
            fd = sys4(SYS_openat, AT_FDCWD, mempath, O_RDONLY, 0);
            if (fd < 0) { puts_("open mem failed\n"); return 1; }
            int hits = 0;
            char *line = (char *)g_maps;
            while (*line && hits < 16) {
                char *e = line; while (*e && *e != '\n') e++;
                char save = *e; *e = 0;
                unsigned long start = 0, end = 0;
                char *c = line;
                while (*c && *c != '-') { int d = *c++; if (d>='0'&&d<='9') start = start*16+(unsigned)(d-'0'); else if (d>='a'&&d<='f') start = start*16+(unsigned)(d-'a'+10); }
                if (*c == '-') c++;
                while (*c && *c != ' ') { int d = *c++; if (d>='0'&&d<='9') end = end*16+(unsigned)(d-'0'); else if (d>='a'&&d<='f') end = end*16+(unsigned)(d-'a'+10); }
                /* perms */
                while (*c == ' ') c++;
                int w = (c[1] == 'w');
                unsigned long sz = end - start;
                if (w && sz >= 0x1000 && sz <= (64UL << 20)) {
                    unsigned long off = 0;
                    while (off < sz && hits < 16) {
                        unsigned long chunk = sz - off; if (chunk > sizeof(g_scan)) chunk = sizeof(g_scan);
                        long r = sys4(SYS_pread64, fd, g_scan, chunk, start + off);
                        if (r <= 0) break;
                        for (long i = 0; i + 8 <= r; i += 8) {
                            unsigned long v = *(unsigned long *)(g_scan + i);
                            if (v == want) { puts_("hit "); hex_(start + off + i); hits++; if (hits >= 16) break; }
                        }
                        off += r;
                    }
                }
                *e = save; line = *e ? e + 1 : e;
            }
            sys1(SYS_close, fd);
            return 0;
        }
        if (op == 3) {
            /* argv: --sym PID NAME  -> remote dlsym(RTLD_DEFAULT, name) */
            const char *name = argv[3];
            unsigned long libc_base = map_base(pid, "libc.so");
            unsigned long libdl_base = map_base(pid, "libdl.so");
            long page = remote_call(pid, libc_base + LIBC_MMAP_OFF, 0, 0x2000, 3, 0x22, -1, 0);
            if (page <= 0) { puts_("mmap failed\n"); return 1; }
            long n = 0; while (name[n]) n++;
            for (long i = 0; i <= n; i += 8) {
                uint64_t word = 0;
                for (int k = 0; k < 8; k++) word |= (uint64_t)(uint8_t)(i + k <= n ? name[i + k] : 0) << (8 * k);
                sys4(SYS_ptrace, PTRACE_POKEDATA, pid, (void *)(page + i), (void *)word);
            }
            long h = remote_call(pid, libdl_base + 0xf24 /*dlsym*/, 0, page, 0, 0, 0, 0);
            puts_("dlsym="); hex_((unsigned long)h);
            sys4(SYS_ptrace, PTRACE_DETACH, pid, 0, 0);
            return h ? 0 : 1;
        }
        if (op == 1) {
            unsigned long fn = parse_hex(argv[3]);
            long ret = remote_call(pid, fn, args[0], args[1], args[2], args[3], args[4], args[5]);
            puts_("call ret="); hex_((unsigned long)ret);
        } else {
            unsigned long addr = parse_hex(argv[3]);
            unsigned long n = parse_hex(argv[4]);
            if (!n) n = 64;
            uint64_t words[64];
            unsigned long want = n > sizeof words ? sizeof words : n;
            long got = vm_read(pid, addr, words, want);
            if (got <= 0) { puts_("vm_read failed\n"); }
            else {
                for (long i = 0; i < got / 8; i++) {
                    puts_("["); hex_(addr + i * 8); puts_("] ");
                    hex_(words[i]);
                }
            }
        }
        sys4(SYS_ptrace, PTRACE_DETACH, pid, 0, 0);
        return 0;
    }
    if (argc < 3) { puts_("usage: g3inject PID PATH.so | --call PID FN a0..a5 | --dump PID ADDR LEN\n"); return 2; }
    int pid = atoi_(argv[1]);
    const char *path = argv[2];
    long l = 0; while (path[l] && l < 250) { g_path[l] = path[l]; l++; } g_path[l] = 0;

    unsigned long libc_base = map_base(pid, "libc.so");
    unsigned long libdl_base = map_base(pid, "libdl.so");
    puts_("libc_base="); hex_(libc_base);
    puts_("libdl_base="); hex_(libdl_base);
    if (!libc_base || !libdl_base) { puts_("failed to locate libc/libdl\n"); return 1; }

    /* attach */
    if (sys4(SYS_ptrace, PTRACE_SEIZE, pid, 0, 0) < 0) { puts_("PTRACE_SEIZE failed\n"); return 1; }
    if (sys4(SYS_ptrace, PTRACE_INTERRUPT, pid, 0, 0) < 0) { puts_("PTRACE_INTERRUPT failed\n"); return 1; }
    int status = 0;
    sys4(SYS_wait4, pid, &status, 0, 0);
    puts_("seized+sig="); num_((status >> 8) & 0xff);

    puts_("peek libc base: "); hex_(peek(pid, libc_base));
    puts_("peek mmap fn:   "); hex_(peek(pid, libc_base + LIBC_MMAP_OFF));
    long gp = remote_call(pid, libc_base + 0x260c4UL, 0, 0, 0, 0, 0, 0);
    puts_("remote getpid="); num_(gp);

    unsigned long mmap_fn = libc_base + LIBC_MMAP_OFF;
    unsigned long dlopen_fn = libdl_base + LIBDL_DLOPEN_OFF;

    long page = remote_call(pid, mmap_fn, 0, 0x2000, 3 /*RW*/, 0x22 /*PRIVATE|ANON*/, -1, 0);
    puts_("mmap="); hex_((unsigned long)page);
    if (page <= 0) { sys4(SYS_ptrace, PTRACE_DETACH, pid, 0, 0); return 1; }

    /* write the path with PTRACE_POKEDATA (one word at a time) */
    for (long i = 0; i < (long)l + 1; i += 8) {
        uint64_t word = 0;
        for (int k = 0; k < 8; k++) { uint8_t c = (i + k <= l) ? (uint8_t)g_path[i + k] : 0; word |= (uint64_t)c << (8 * k); }
        if (sys4(SYS_ptrace, PTRACE_POKEDATA, pid, (void *)(page + i), (void *)word) < 0) {
            puts_("POKEDATA failed\n"); sys4(SYS_ptrace, PTRACE_DETACH, pid, 0, 0); return 1;
        }
    }
    puts_("path written\n");

    long handle = remote_call(pid, dlopen_fn, page, 2 /*RTLD_NOW*/, 0, 0, 0, 0);
    puts_("dlopen handle="); hex_((unsigned long)handle);

    sys4(SYS_ptrace, PTRACE_DETACH, pid, 0, 0);
    puts_("detached, done\n");
    return handle ? 0 : 1;
}

__attribute__((naked)) void _start(void)
{
    __asm__ volatile("ldr x0,[sp]\n\tadd x1,sp,#8\n\tbl main\n\tmov x8,#94\n\tsvc #0\n\t");
}
