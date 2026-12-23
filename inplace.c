#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <sys/random.h>

// One active CLI operand. Pin parent directories so replacing an intermediate
// symlink during the edit cannot redirect a rename or cleanup to another tree.
typedef struct {
    int dir;
    char name[PATH_MAX];
} Entry;
static Entry source = { .dir = -1 }, backup = { .dir = -1 };
static int input = -1, output = -1;
static struct stat original, created;
static char temp[32];
static int error_stage = 0;

// Stage of the most recent start failure, for caller diagnostics.
// 1 source/pin, 3 not regular, 5 backup pin, 6 temp create.
int32_t bsed_inplace_stage(void) { return error_stage; }

static int fail_with(int code) {
    errno = code;
    return -1;
}

// Resolve the final component through symlink chains without modifying the
// original operand. Only the last component is replaced (like GNU sed's
// follow_symlink); relative targets are resolved against that component's
// lexical directory. The resolved path is then pinned and verified in start().
int32_t bsed_inplace_resolve(const char *bytes, size_t len, char *out, size_t cap) {
    char path[PATH_MAX];
    if (len >= sizeof path) return fail_with(ENAMETOOLONG);
    if (!len || memchr(bytes, 0, len)) return fail_with(EINVAL);
    memcpy(path, bytes, len);
    path[len] = 0;
    for (unsigned links = 0; ; ++links) {
        char target[PATH_MAX];
        ssize_t n = readlink(path, target, sizeof target);
        if (n < 0) {
            if (errno != EINVAL) return -1;
            if (len > cap) return fail_with(ENAMETOOLONG);
            memcpy(out, path, len);
            return (int32_t)len;
        }
        if (links >= 40) return fail_with(ELOOP);
        char *slash = strrchr(path, '/');
        size_t dirlen = target[0] != '/' && slash ? (size_t)(slash + 1 - path) : 0;
        len = dirlen + (size_t)n;
        if (len >= sizeof path) return fail_with(ENAMETOOLONG);
        memcpy(path + dirlen, target, (size_t)n);
        path[len] = 0;
    }
}

static int pin(Entry *entry, const char *bytes, size_t len) {
    if (len >= PATH_MAX) return fail_with(ENAMETOOLONG);
    if (!len || memchr(bytes, 0, len) || bytes[len-1] == '/') return fail_with(EINVAL);
    char path[PATH_MAX];
    memcpy(path, bytes, len);
    path[len] = 0;
    char *slash = strrchr(path, '/');
    strcpy(entry->name, slash ? slash + 1 : path);
    if (slash) slash[1] = 0;
    entry->dir = open(slash ? path : ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    return entry->dir;
}

static int random_name(char name[32]) {
    uint64_t nonce;
    if (getentropy(&nonce, sizeof nonce) < 0) return -1;
    snprintf(name, 32, ".bsed-%016llx", (unsigned long long)nonce);
    return 0;
}

static bool same(const struct stat *a, const struct stat *b) {
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
}

static int verify(const char *name, const struct stat *expected) {
    struct stat current;
    if (fstatat(source.dir, name, &current, AT_SYMLINK_NOFOLLOW) < 0) return -1;
    return same(&current, expected) ? 0 : fail_with(EBUSY);
}

static void reset(void) {
    if (input >= 0) close(input);
    if (output >= 0) close(output);
    if (backup.dir >= 0) close(backup.dir);
    if (source.dir >= 0) close(source.dir);
    input = output = backup.dir = source.dir = -1;
}

int32_t bsed_inplace_start(const char *path, size_t len, const char *dest, size_t n) {
    int saved;
    error_stage = 0;
    if (output >= 0) return fail_with(EBUSY);
    if (pin(&source, path, len) < 0) { error_stage = 1; goto fail; }
    if (fstatat(source.dir, source.name, &original, AT_SYMLINK_NOFOLLOW) < 0) { error_stage = 1; goto fail; }
    error_stage = 3;
    if (!S_ISREG(original.st_mode)) {
        errno = S_ISLNK(original.st_mode) ? ELOOP : EINVAL;
        goto fail;
    }
    error_stage = 1;
    input = openat(source.dir, source.name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    struct stat opened;
    if (input < 0) { error_stage = 1; goto fail; }
    if (fstat(input, &opened) < 0) { error_stage = 1; goto fail; }
    if (!same(&opened, &original)) { errno = EBUSY; goto fail; }
    if (n && pin(&backup, dest, n) < 0) { error_stage = 5; goto fail; }
    error_stage = 6;
    if (random_name(temp) < 0) goto fail;
    output = openat(source.dir, temp, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (output < 0) goto fail;
    if (fstat(output, &created) == 0) { error_stage = 0; return output; }
fail:
    saved = errno;
    if (output >= 0) unlinkat(source.dir, temp, 0);
    reset();
    return fail_with(saved);
}

int32_t bsed_inplace_take_input(void) {
    int fd = input;
    input = -1;
    return fd;
}

// Stage a hard link, never move the source aside. This requires hard-link
// support, but even if the final rename fails the original is still in place.
static int make_backup(void) {
    struct stat prior;
    if (fstatat(backup.dir, backup.name, &prior, AT_SYMLINK_NOFOLLOW) == 0) {
        if (same(&original, &prior)) return 0;
        if (same(&created, &prior) || (!S_ISREG(prior.st_mode) && !S_ISLNK(prior.st_mode)))
            return fail_with(EINVAL);
    } else if (errno != ENOENT) return -1;
    char stage[32];
    if (random_name(stage) < 0 || linkat(source.dir, source.name, source.dir, stage, 0) < 0)
        return -1;
    if (verify(stage, &original) == 0 && renameat(source.dir, stage, backup.dir, backup.name) == 0)
        return 0;
    int saved = errno;
    if (verify(stage, &original) == 0) unlinkat(source.dir, stage, 0);
    return fail_with(saved);
}

static int prepare(void) {
    struct stat current;
    if (fstatat(source.dir, source.name, &current, AT_SYMLINK_NOFOLLOW) < 0) return -1;
    // Refuse to overwrite a different version or restore stale permissions.
#ifdef __APPLE__
    bool changed = current.st_ctimespec.tv_nsec != original.st_ctimespec.tv_nsec;
#else
    bool changed = current.st_ctim.tv_nsec != original.st_ctim.tv_nsec;
#endif
    if (changed || !same(&current, &original) || current.st_ctime != original.st_ctime ||
        current.st_size != original.st_size || current.st_mode != original.st_mode)
        return fail_with(EBUSY);
    if (verify(temp, &created) < 0) return -1;
    if ((original.st_uid != created.st_uid || original.st_gid != created.st_gid) &&
        fchown(output, original.st_uid, original.st_gid) < 0) return -1;
    // Apply access bits only after writing; never elevate edited executables.
    if (fchmod(output, original.st_mode & 0777) < 0) return -1;
    return fsync(output);
}

static int install(void) {
    if (backup.dir >= 0 && make_backup() < 0) return -1;
    if (verify(source.name, &original) < 0 || verify(temp, &created) < 0) return -1;
    return renameat(source.dir, temp, source.dir, source.name);
}

int32_t bsed_inplace_finish(bool commit) {
    if (output < 0) return fail_with(EBADF);
    int saved = commit && prepare() < 0 ? errno : 0;
    if (close(output) < 0 && !saved) saved = errno;
    output = -1;
    if (commit && !saved && install() < 0) saved = errno;
    if (!commit || saved) {
        if ((verify(temp, &created) < 0 || unlinkat(source.dir, temp, 0) < 0) && !saved)
            saved = errno;
    }
    reset();
    return saved ? fail_with(saved) : 0;
}
