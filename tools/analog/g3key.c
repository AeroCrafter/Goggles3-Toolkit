/*
 * g3key.c — synthetic input injector for DJI Goggles 3 (aarch64 freestanding).
 *
 * Creates a uinput keyboard device and posts key events. Used to navigate the
 * stock EW UI remotely (no touchscreen), e.g. to reach the video-source list.
 *
 * Build:
 *   clang --target=aarch64-linux-gnu -mcpu=cortex-a53 -O2 -ffreestanding \
 *         -fno-builtin -nostdlib -static g3key.c -o g3key
 *   (link with rust-lld -flavor gnu -static)
 *
 * Usage: g3key back | up | down | enter | longback | home
 */
#include <stdint.h>
#include <stddef.h>

#define SYS_openat 56
#define SYS_ioctl  29
#define SYS_write  64
#define SYS_close  57
#define SYS_nanosleep 101
#define AT_FDCWD (-100)
#define O_WRONLY 1
#define O_NONBLOCK 04000

static long sys_openat(int dirfd, const char *path, int flags, int mode) {
    register long x0 __asm__("x0") = dirfd; register long x1 __asm__("x1") = (long)path;
    register long x2 __asm__("x2") = flags; register long x3 __asm__("x3") = mode;
    register long x8 __asm__("x8") = SYS_openat;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory");
    return x0;
}
static long sys_ioctl(int fd, unsigned long req, unsigned long arg) {
    register long x0 __asm__("x0") = fd; register long x1 __asm__("x1") = req;
    register long x2 __asm__("x2") = arg; register long x8 __asm__("x8") = SYS_ioctl;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x8) : "memory");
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
static void sys_sleep_ms(int ms) {
    long ts[2] = { ms / 1000, (ms % 1000) * 1000000L };
    register long x0 __asm__("x0") = (long)ts; register long x1 __asm__("x1") = 0;
    register long x8 __asm__("x8") = SYS_nanosleep;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x8) : "memory");
}
static void print(const char *s, long n) { sys_write(1, s, n); }
static void println(const char *s) { long n = 0; while (s[n]) n++; print(s, n); print("\n", 1); }
static void num(long v) {
    char b[24]; int i = 22; b[23] = '\n';
    if (v == 0) { print("0\n", 2); return; }
    int neg = v < 0; if (neg) v = -v;
    while (v > 0) { b[i--] = (char)('0' + v % 10); v /= 10; }
    if (neg) b[i--] = '-';
    print(&b[i + 1], 22 - i);
}

/* uinput */
#define UINPUT_DEV "/dev/uinput"
#define UI_SET_EVBIT   0x40045564u
#define UI_SET_KEYBIT  0x40045565u
#define UI_DEV_CREATE  0x5501u
#define UI_DEV_DESTROY 0x5502u
/* _IOW('U', 3, struct uinput_setup); required by this kernel before CREATE. */
#define UI_DEV_SETUP   0x405c5503u

struct input_event {
    uint64_t tv_sec;
    uint64_t tv_usec;
    uint16_t type;
    uint16_t code;
    int32_t value;
} __attribute__((packed));

struct uinput_setup {
    uint16_t bustype;
    uint16_t vendor;
    uint16_t product;
    uint16_t version;
    char name[80];
    uint32_t ff_effects_max;
} __attribute__((packed));

#define EV_SYN 0
#define EV_KEY 1
#define KEY_ENTER   28
#define KEY_UP      103
#define KEY_LEFT    105
#define KEY_RIGHT   106
#define KEY_DOWN    108
#define KEY_BACK    158

static int g_fd = -1;

static void ev(uint16_t type, uint16_t code, int32_t value) {
    struct input_event e = { 0, 0, type, code, value };
    sys_write(g_fd, &e, sizeof e);
}
static void key(uint16_t code) { ev(EV_KEY, code, 1); ev(EV_SYN, 0, 0); }
static void key_up(uint16_t code) { ev(EV_KEY, code, 0); ev(EV_SYN, 0, 0); }

static void mem_zero(void *dst, long n) {
    char *d = (char *)dst;
    while (n-- > 0) *d++ = 0;
}
static void str_copy(char *dst, const char *src, long max) {
    long i = 0;
    while (src[i] && i < max - 1) { dst[i] = src[i]; i++; }
    dst[i] = 0;
}

static int emit(int fd) {
    g_fd = fd;
    if (sys_ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0) { println("ioctl EVBIT failed"); return -1; }
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_BACK);
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_ENTER);
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_UP);
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_DOWN);
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_LEFT);
    sys_ioctl(fd, UI_SET_KEYBIT, KEY_RIGHT);
    struct uinput_setup us;
    mem_zero(&us, sizeof us);
    us.bustype = 0x03; /* BUS_USB */
    us.vendor  = 0x2ca3;
    us.product = 0x0020;
    us.version = 1;
    str_copy(us.name, "g3key", sizeof us.name);
    if (sys_ioctl(fd, UI_DEV_SETUP, (unsigned long)&us) < 0) {
        println("UI_DEV_SETUP failed");
        return -1;
    }
    if (sys_ioctl(fd, UI_DEV_CREATE, 0) < 0) { println("UI_DEV_CREATE failed"); return -1; }
    sys_sleep_ms(300); /* let inputflinger pick the device up */
    return 0;
}

static int streq(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return *a == 0 && *b == 0;
}

int main(int argc, char **argv) {
    const char *cmd = argc > 1 ? argv[1] : "back";
    int fd = (int)sys_openat(AT_FDCWD, UINPUT_DEV, O_WRONLY | O_NONBLOCK, 0);
    if (fd < 0) { println("open /dev/uinput failed"); return 1; }
    if (emit(fd) != 0) { sys_close(fd); return 1; }

    if (streq(cmd, "back")) { key(KEY_BACK); sys_sleep_ms(80); key_up(KEY_BACK); }
    else if (streq(cmd, "longback")) { key(KEY_BACK); sys_sleep_ms(1500); key_up(KEY_BACK); }
    else if (streq(cmd, "enter")) { key(KEY_ENTER); sys_sleep_ms(80); key_up(KEY_ENTER); }
    else if (streq(cmd, "up")) { key(KEY_UP); sys_sleep_ms(80); key_up(KEY_UP); }
    else if (streq(cmd, "down")) { key(KEY_DOWN); sys_sleep_ms(80); key_up(KEY_DOWN); }
    else if (streq(cmd, "home")) {
        key(KEY_BACK); sys_sleep_ms(3000); key_up(KEY_BACK);
    } else println("unknown key");

    sys_sleep_ms(200);
    sys_ioctl(fd, UI_DEV_DESTROY, 0);
    sys_close(fd);
    return 0;
}

__attribute__((naked)) void _start(void) {
    __asm__ volatile(
        "ldr x0, [sp]\n\t"
        "add x1, sp, #8\n\t"
        "bl main\n\t"
        "mov x8, #94\n\t"
        "svc #0\n\t"
    );
}
