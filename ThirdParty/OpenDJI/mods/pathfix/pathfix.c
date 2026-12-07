/*
 * libodji_pathfix — redirect the ODJI runtime data directory for the
 * init-launched stock UI (dji_services SELinux domain).
 *
 * The existing mods hardcode /data/local/tmp/odji (shell_data_file).  The
 * stock dji_services domain may not be allowed to read/write shell_data_file,
 * while /data/dji (dji_data_file) is its own data area.  This preload
 * rewrites that prefix at the libc file-API boundary, so the mods need no
 * source changes.  It is only for the stock-UI LD_PRELOAD wrapper; the
 * custom su-domain UI keeps using /data/local/tmp/odji.
 *
 * MIT licensed, part of Goggles3-Toolkit.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <limits.h>
#include <dirent.h>
#include <sys/stat.h>

#define PF_OLD "/data/local/tmp/odji"
#define PF_NEW "/data/dji/odji"

static const char *pf_fix(const char *path, char *buf, size_t n)
{
    if (!path) return path;
    size_t olen = sizeof(PF_OLD) - 1;
    if (strncmp(path, PF_OLD, olen) != 0) return path;
    size_t need = (sizeof(PF_NEW) - 1) + strlen(path + olen) + 1;
    if (need > n) return path;
    memcpy(buf, PF_NEW, sizeof(PF_NEW) - 1);
    strcpy(buf + sizeof(PF_NEW) - 1, path + olen);
    return buf;
}

#define REAL(name, ret, args) \
    static ret (*real_##name) args; \
    if (!real_##name) real_##name = (ret (*)args)dlsym(RTLD_NEXT, #name);

__attribute__((visibility("default")))
int open(const char *path, int flags, ...)
{
    REAL(open, int, (const char *, int, ...));
    mode_t mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    char b[PATH_MAX];
    return real_open(pf_fix(path, b, sizeof b), flags, mode);
}

__attribute__((visibility("default")))
int open64(const char *path, int flags, ...)
{
    REAL(open64, int, (const char *, int, ...));
    mode_t mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    char b[PATH_MAX];
    return real_open64(pf_fix(path, b, sizeof b), flags, mode);
}

__attribute__((visibility("default")))
int openat(int dirfd, const char *path, int flags, ...)
{
    REAL(openat, int, (int, const char *, int, ...));
    mode_t mode = 0;
    if (flags & O_CREAT) { va_list ap; va_start(ap, flags); mode = va_arg(ap, int); va_end(ap); }
    char b[PATH_MAX];
    return real_openat(dirfd, pf_fix(path, b, sizeof b), flags, mode);
}

__attribute__((visibility("default")))
FILE *fopen(const char *path, const char *mode)
{
    REAL(fopen, FILE *, (const char *, const char *));
    char b[PATH_MAX];
    return real_fopen(pf_fix(path, b, sizeof b), mode);
}

__attribute__((visibility("default")))
FILE *fopen64(const char *path, const char *mode)
{
    REAL(fopen64, FILE *, (const char *, const char *));
    char b[PATH_MAX];
    return real_fopen64(pf_fix(path, b, sizeof b), mode);
}

__attribute__((visibility("default")))
int access(const char *path, int mode)
{
    REAL(access, int, (const char *, int));
    char b[PATH_MAX];
    return real_access(pf_fix(path, b, sizeof b), mode);
}

__attribute__((visibility("default")))
int stat(const char *path, struct stat *st)
{
    REAL(stat, int, (const char *, struct stat *));
    char b[PATH_MAX];
    return real_stat(pf_fix(path, b, sizeof b), st);
}

__attribute__((visibility("default")))
int lstat(const char *path, struct stat *st)
{
    REAL(lstat, int, (const char *, struct stat *));
    char b[PATH_MAX];
    return real_lstat(pf_fix(path, b, sizeof b), st);
}

__attribute__((visibility("default")))
int unlink(const char *path)
{
    REAL(unlink, int, (const char *));
    char b[PATH_MAX];
    return real_unlink(pf_fix(path, b, sizeof b));
}

__attribute__((visibility("default")))
int mkdir(const char *path, mode_t mode)
{
    REAL(mkdir, int, (const char *, mode_t));
    char b[PATH_MAX];
    return real_mkdir(pf_fix(path, b, sizeof b), mode);
}

__attribute__((visibility("default")))
DIR *opendir(const char *path)
{
    REAL(opendir, DIR *, (const char *));
    char b[PATH_MAX];
    return real_opendir(pf_fix(path, b, sizeof b));
}

__attribute__((visibility("default")))
int remove(const char *path)
{
    REAL(remove, int, (const char *));
    char b[PATH_MAX];
    return real_remove(pf_fix(path, b, sizeof b));
}
