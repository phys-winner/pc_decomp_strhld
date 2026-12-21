/* Real files.c, with the same guest/handle harness as files_selfcheck.c.
 * Desktop: see tools/test_save_transactions.py (WSL clang).
 * Android: NDK clang --target=aarch64-linux-android26 -O2 -DSTRONGHOLD_KILL_TEST
 * -Iandroid/runtime -Iandroid/host -ffunction-sections -fdata-sections
 * tests/save_transaction_selfcheck.c -Wl,--gc-sections -o selfcheck
 * Add -DSTRONGHOLD_ORIGINAL or -DSTRONGHOLD_CLASSIC; default is Extreme.
 * Run: selfcheck DIRECTORY (creates a unique test-only subtree there).
 */
#ifndef STRONGHOLD_KILL_TEST
#error "Build this test with STRONGHOLD_KILL_TEST"
#endif
#define _GNU_SOURCE
#include <unistd.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <stdarg.h>
static int injected_fd = -1, interrupt_io, short_io, fail_sync, fail_close, fail_rename;
static int fail_read_fd = -1, fail_read_mode, fail_copy_io;
static char fail_read_path[2048];
static uint32_t close_on_read;
static void close_during_read(void);
static size_t injected_left;
static int inject_io(int fd, size_t *count)
{
    if (fd != injected_fd) return 0;
    if (interrupt_io) { --interrupt_io; errno = EINTR; return -1; }
    if (!injected_left) { errno = ENOSPC; return -1; }
    if (*count > injected_left) *count = injected_left;
    if (short_io && *count > 17) *count = 17;
    injected_left -= *count;
    return 0;
}
static ssize_t transaction_write(int fd, const void *buf, size_t count)
{ if (fail_copy_io) { errno = ENOSPC; return -1; } if (inject_io(fd, &count)) return -1; return write(fd, buf, count); }
static ssize_t transaction_pwrite(int fd, const void *buf, size_t count, off_t offset)
{ if (inject_io(fd, &count)) return -1; return pwrite(fd, buf, count, offset); }
static int transaction_fsync(int fd)
{ if (fd == injected_fd && fail_sync) { --fail_sync; errno = EIO; return -1; } return fsync(fd); }
static int transaction_close(int fd)
{ if (fd == fail_read_fd) fail_read_fd = -1; int r = close(fd); if (fd == injected_fd && fail_close) { --fail_close; errno = EIO; return -1; } return r; }
static int transaction_rename(const char *from, const char *to)
{ if (fail_rename) { --fail_rename; errno = EIO; return -1; } return rename(from, to); }
static char fail_stat_path[2048], fail_open_path[2048];
static int fail_stat_error, fail_unlink, unlink_calls;
static int fail_stat_remaining = -1, stat_failures, fail_open_remaining = -1;
static int transaction_stat(const char *path, struct stat *st)
{
    if (fail_stat_error && fail_stat_remaining && !strcmp(path, fail_stat_path)) {
        if (fail_stat_remaining > 0) --fail_stat_remaining;
        ++stat_failures; errno = fail_stat_error; return -1;
    }
    return stat(path, st);
}
static int transaction_open(const char *path, int flags, ...)
{
    mode_t mode = 0;
    if (flags & O_CREAT) { va_list args; va_start(args, flags); mode = va_arg(args, int); va_end(args); }
    if (fail_open_path[0] && fail_open_remaining && !strcmp(path, fail_open_path)) {
        if (fail_open_remaining > 0) --fail_open_remaining;
        errno = EACCES; return -1;
    }
    int fd = open(path, flags, mode);
    if (fd >= 0 && fail_read_path[0] && !strcmp(path, fail_read_path)) fail_read_fd = fd;
    return fd;
}
static ssize_t transaction_read(int fd, void *buffer, size_t count)
{
    if (close_on_read) close_during_read();
    if (fd == fail_read_fd) {
        if (fail_read_mode == 1) { errno = EIO; return -1; }
        if (fail_read_mode == 2) return 0;
    }
    return read(fd, buffer, count);
}
static int transaction_unlink(const char *path)
{
    ++unlink_calls;
    if (fail_unlink) { errno = EACCES; return -1; }
    return unlink(path);
}
#define stat(path, st) transaction_stat(path, st)
#define open transaction_open
#define read transaction_read
#define unlink transaction_unlink
#define write transaction_write
#define pwrite transaction_pwrite
#define fsync transaction_fsync
#define close transaction_close
#define rename transaction_rename
#define main files_existing_main
#include "files_selfcheck.c"
#undef main
#undef write
#undef pwrite
#undef fsync
#undef close
#undef rename
#undef stat
#undef open
#undef read
#undef unlink
#include <sys/wait.h>
#include <sys/resource.h>

static void close_during_read(void)
{
    assert(!owned); assert(!pthread_mutex_lock(&machine)); owned = 1;
    uint32_t h = close_on_read; close_on_read = 0; assert(void_handle_close(h));
    owned = 0; assert(!pthread_mutex_unlock(&machine));
}
static char test_game[1400], test_data[1400], final[1600], guest[600];
static unsigned char old_bytes[8192], new_bytes[8192];
static size_t payload;
static void raw_fixture(const char *path, const void *buf, size_t size)
{
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600); assert(fd >= 0);
    assert(write(fd, buf, size) == (ssize_t)size); assert(!close(fd));
}
static int exact(const char *path, const void *buf, size_t size)
{
    unsigned char data[16384]; int fd = open(path, O_RDONLY); if (fd < 0) return 0;
    ssize_t n = read(fd, data, sizeof data); close(fd);
    return n == (ssize_t)size && !memcmp(data, buf, size);
}
static void no_temps(const char *dir)
{
    DIR *d = opendir(dir); assert(d); struct dirent *entry;
    while ((entry = readdir(d))) assert(!suffix(entry->d_name, ".shtmp"));
    closedir(d);
}
static void recover_check(void)
{
    assert(void_files_init(test_game, test_data));
    assert(exact(final, old_bytes, payload) || exact(final, new_bytes, payload));
    char dir[1600]; strcpy(dir, final); *strrchr(dir, '/') = 0; no_temps(dir);
}
static uint32_t write_piece(uint32_t h, size_t offset, size_t count)
{
    memcpy(GPTR(0x2000), new_bytes + offset, count);
    ARG(0) = h; ARG(1) = 0x2000; ARG(2) = count; ARG(3) = 0x1000; ARG(4) = 0;
    return WriteFile_impl();
}
static void writer(int pause_writes)
{
    uint32_t h = create_file(guest, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(h != WIN_INVALID_HANDLE);
    for (size_t i = 0; i < payload;) {
        size_t count = payload / 4; if (count > payload - i) count = payload - i;
        assert(write_piece(h, i, count)); i += count;
        if (pause_writes) usleep(200);
    }
    assert(void_handle_close(h));
}
static unsigned point_count(void)
{
    char path[1600], line[4096]; snprintf(path, sizeof path, "%s/kill-points.log", test_data);
    FILE *f = fopen(path, "r"); assert(f); unsigned count = 0;
    while (fgets(line, sizeof line, f)) ++count;
    fclose(f); return count;
}
static void kill_cases(const char *extension, const char *host_dir, const char *win_dir)
{
    snprintf(final, sizeof final, "%s/test.%s", host_dir, extension);
    snprintf(guest, sizeof guest, "%s\\test.%s", win_dir, extension);
    payload = !strcmp(extension, "cfg") ? CFG_MODERN_SIZE : 8192;
    raw_fixture(final, old_bytes, payload);
    char log[1600], trigger[1600];
    snprintf(log, sizeof log, "%s/kill-points.log", test_data);
    snprintf(trigger, sizeof trigger, "%s/kill-point", test_data);
    raw_fixture(log, "", 0);
    pid_t pid = fork(); assert(pid >= 0);
    if (!pid) { kill_test_calls = 0; writer(0); _exit(0); }
    int status; assert(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && !WEXITSTATUS(status));
    unsigned points = point_count(); assert(points >= 12);
    for (unsigned n = 1; n <= points; ++n) {
        raw_fixture(final, old_bytes, payload);
        char value[80]; int len = snprintf(value, sizeof value, "%u %s", n, extension);
        raw_fixture(trigger, value, len);
        pid = fork(); assert(pid >= 0);
        if (!pid) { kill_test_calls = 0; writer(0); _exit(0); }
        assert(waitpid(pid, &status, 0) == pid && WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL);
        assert(access(trigger, F_OK) < 0);
        recover_check();
    }
    unsigned random_kills = 0;
    for (int n = 0; n < 300; ++n) {
        raw_fixture(final, old_bytes, payload);
        int ready[2]; assert(!pipe(ready)); pid = fork(); assert(pid >= 0);
        if (!pid) { close(ready[0]); kill_test_calls = 0;
            assert(write(ready[1], "x", 1) == 1); close(ready[1]); writer(1); _exit(0); }
        close(ready[1]); char byte; assert(read(ready[0], &byte, 1) == 1); close(ready[0]);
        usleep((unsigned)rand() % 6000); kill(pid, SIGKILL);
        assert(waitpid(pid, &status, 0) == pid);
        assert((WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL) || (WIFEXITED(status) && !WEXITSTATUS(status)));
        random_kills += WIFSIGNALED(status); recover_check();
    }
    printf("%s: %u deterministic kill points, 300 random timings (%u SIGKILL) PASS\n", extension, points, random_kills);
}
static void failure_and_visibility(const char *profile)
{
    snprintf(final, sizeof final, "%s/error.sav", profile);
    snprintf(guest, sizeof guest, "C:\\Users\\Player\\Documents\\" GAME_PROFILE "\\error.sav");
    payload = 8192; raw_fixture(final, old_bytes, payload);
    uint32_t h = create_file(guest, GENERIC_READ_ | GENERIC_WRITE_, TRUNCATE_EXISTING_, 0); assert(h != WIN_INVALID_HANDLE);
    uint32_t duplicate = void_handle_new(objects[h]); ++objects[h]->refs;
    assert(write_piece(h, 0, payload));
    ARG(0) = h; ARG(1) = ARG(2) = ARG(3) = 0; assert(SetFilePointer_impl() == 0);
    ARG(0) = h; ARG(1) = 0x6000; ARG(2) = payload; ARG(3) = 0x1000; ARG(4) = 0;
    assert(ReadFile_impl() && MEM32(0x1000) == payload && !memcmp(GPTR(0x6000), new_bytes, payload));
    ARG(0) = h; ARG(1) = payload / 2; ARG(2) = ARG(3) = 0; assert(SetFilePointer_impl() == payload / 2);
    ARG(0) = h; assert(SetEndOfFile_impl());
    assert(exact(final, old_bytes, payload));
    assert(write_piece(h, payload / 2, payload / 2));
    assert(exact(final, old_bytes, payload));
    uint32_t reader = create_file(guest, GENERIC_READ_, OPEN_EXISTING_, 0); assert(reader != WIN_INVALID_HANDLE);
    unsigned char buffer[8192]; assert(read(void_file_host_fd(reader), buffer, sizeof buffer) == sizeof buffer);
    assert(!memcmp(buffer, old_bytes, sizeof buffer)); assert(void_handle_close(reader));
    char pattern[700]; snprintf(pattern, sizeof pattern, "C:\\Users\\Player\\Documents\\" GAME_PROFILE "\\*");
    uint32_t find = find_first(pattern, 0x4000, 0); assert(find != WIN_INVALID_HANDLE);
    do { assert(!private_save_name((char *)GPTR(0x4000 + 44))); } while (find_next(find, 0x4000, 0));
    assert(void_handle_close(find));
    assert(void_handle_close(h)); assert(exact(final, old_bytes, payload));
    ARG(0) = duplicate; assert(FlushFileBuffers_impl());
    assert(void_handle_close(duplicate)); assert(exact(final, new_bytes, payload));
    raw_fixture(final, old_bytes, payload);
    pid_t pid = fork(); assert(pid >= 0);
    if (!pid) {
        struct rlimit limit = {1024, 1024}; assert(!setrlimit(RLIMIT_FSIZE, &limit)); signal(SIGXFSZ, SIG_IGN);
        uint32_t file = create_file(guest, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
        injected_fd = void_file_host_fd(file); injected_left = 1024;
        assert(!write_piece(file, 0, payload) && last_error == 112);
        assert(!void_handle_close(file) && last_error == 112 && void_files_transaction_failures()); _exit(0);
    }
    int status; assert(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && !WEXITSTATUS(status)); recover_check();
    assert(exact(final, old_bytes, payload));
    for (int fault = 0; fault < 4; ++fault) {
        raw_fixture(final, old_bytes, payload);
        uint32_t file = create_file(guest, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
        assert(write_piece(file, 0, payload));
        injected_fd = void_file_host_fd(file);
        if (fault == 0) fail_sync = 1;
        if (fault == 1) fail_close = 1;
        if (fault == 2) fail_rename = 1;
        if (fault == 3) { fail_sync = 1; ARG(0) = file; assert(!FlushFileBuffers_impl()); }
        assert(!void_handle_close(file)); injected_fd = -1;
        assert(exact(final, old_bytes, payload));
    }
    /* Both write and pwrite must finish after EINTR and positive short results. */
    h = create_file(guest, GENERIC_READ_ | GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(h != WIN_INVALID_HANDLE);
    injected_fd = void_file_host_fd(h); injected_left = payload * 2; short_io = 1; interrupt_io = 1;
    assert(write_piece(h, 0, payload));
    memcpy(GPTR(0x2000), new_bytes, payload); interrupt_io = 1;
    memset(GPTR(0x1800), 0, 20); ARG(0) = h; ARG(1) = 0x2000; ARG(2) = payload; ARG(3) = 0x1000; ARG(4) = 0x1800;
    assert(WriteFile_impl() && MEM32(0x1000) == payload && MEM32(0x1804) == payload);
    injected_fd = -1; short_io = 0; assert(void_handle_close(h)); assert(exact(final, new_bytes, payload));
    assert(create_file(guest, GENERIC_WRITE_, CREATE_NEW_, 0) == WIN_INVALID_HANDLE && last_error == ERROR_FILE_EXISTS_);
    char missing[700]; snprintf(missing, sizeof missing, "%s.missing.sav", guest);
    assert(create_file(missing, GENERIC_WRITE_, TRUNCATE_EXISTING_, 0) == WIN_INVALID_HANDLE && last_error == ERROR_FILE_NOT_FOUND_);
    h = create_file(missing, GENERIC_WRITE_, CREATE_NEW_, 0); assert(h != WIN_INVALID_HANDLE && file_get(h)->temp_path);
    assert(create_file(missing, GENERIC_READ_, OPEN_EXISTING_, 0) == WIN_INVALID_HANDLE);
    assert(attributes_of(missing) == 0xFFFFFFFFu && !delete_file(missing));
    char moved[750]; snprintf(moved, sizeof moved, "%s.moved", missing);
    assert(!move_file(missing, moved));
    assert(write_piece(h, 0, 20)); assert(void_handle_close(h));
    h = create_file(guest, GENERIC_WRITE_, CREATE_ALWAYS_, FILE_FLAG_DELETE_ON_CLOSE_);
    assert(h != WIN_INVALID_HANDLE && !file_get(h)->temp_path); assert(void_handle_close(h)); assert(access(final, F_OK));
    puts("reader isolation, last duplicate close, real flush, EINTR/short write/pwrite, ENOSPC/fsync/close/rename failures and dispositions PASS");
}
static void recovery_cases(const char *profile)
{
    char cfg[1600], bak[1700], damaged[1700];
    snprintf(cfg, sizeof cfg, "%s/" CFG_NAME, profile); snprintf(bak, sizeof bak, "%s.bak", cfg);
    snprintf(damaged, sizeof damaged, "%s.damaged", cfg);
    raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE); raw_fixture(bak, new_bytes, CFG_MODERN_SIZE);
    assert(void_files_init(test_game, test_data)); assert(exact(cfg, old_bytes, CFG_MODERN_SIZE));
    raw_fixture(cfg, old_bytes, 17); assert(void_files_init(test_game, test_data));
    assert(exact(cfg, new_bytes, CFG_MODERN_SIZE) && exact(damaged, old_bytes, 17));
    raw_fixture(cfg, old_bytes, CFG_LEGACY_SIZE); assert(void_files_init(test_game, test_data));
    assert(exact(cfg, old_bytes, CFG_LEGACY_SIZE));
    assert(!unlink(cfg)); assert(void_files_init(test_game, test_data)); assert(exact(cfg, new_bytes, CFG_MODERN_SIZE));
    assert(!unlink(bak)); raw_fixture(cfg, old_bytes, 13); assert(void_files_init(test_game, test_data));
    assert(exact(cfg, old_bytes, 13) && exact(damaged, old_bytes, 17));
    raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE);
    char path[700]; snprintf(path, sizeof path, "C:\\Users\\Player\\Documents\\" GAME_PROFILE "\\" CFG_NAME);
    uint64_t before = void_files_cfg_commits();
    uint32_t file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(write_piece(file, 0, CFG_MODERN_SIZE)); fail_rename = 1;
    assert(!void_handle_close(file) && void_files_cfg_commits() == before);
    assert(exact(cfg, old_bytes, CFG_MODERN_SIZE));
    file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(write_piece(file, 0, CFG_MODERN_SIZE) && void_handle_close(file));
    assert(exact(cfg, new_bytes, CFG_MODERN_SIZE) && exact(bak, old_bytes, CFG_MODERN_SIZE));
    assert(void_files_cfg_commits() == before + 1);
    puts("modern cfg unchanged, damaged/missing cfg recovery, legacy unchanged, one-time damaged evidence PASS");
}
static void stale_cases(const char *profile)
{
    pid_t dead = fork(); assert(dead >= 0); if (!dead) _exit(0);
    int status; assert(waitpid(dead, &status, 0) == dead);
    char ours[1700], expired[1700], live[1700], unrelated[1700];
    snprintf(ours, sizeof ours, "%s/.sh-%ld-900.shtmp", profile, (long)getpid());
    snprintf(expired, sizeof expired, "%s/.sh-%ld-901.shtmp", profile, (long)dead);
    snprintf(live, sizeof live, "%s/.sh-%ld-902.shtmp", profile, (long)getppid());
    snprintf(unrelated, sizeof unrelated, "%s/unrelated.shtmp", profile);
    raw_fixture(ours, "x", 1); raw_fixture(expired, "x", 1);
    raw_fixture(live, "x", 1); raw_fixture(unrelated, "x", 1);
    assert(void_files_init(test_game, test_data));
    assert(!access(ours, F_OK) && access(expired, F_OK));
    assert(!access(live, F_OK) && !access(unrelated, F_OK));
    assert(!unlink(ours) && !unlink(live) && !unlink(unrelated));
    puts("stale temps: only exact generated dead pid removed; own/live pid and unrelated names retained PASS");
}
static void review_cases(const char *profile)
{
    char cfg[1600], bak[1700], damaged[1700], path[700];
    snprintf(cfg, sizeof cfg, "%s/" CFG_NAME, profile);
    snprintf(bak, sizeof bak, "%s.bak", cfg); snprintf(damaged, sizeof damaged, "%s.damaged", cfg);
    snprintf(path, sizeof path, CFG_WINDOWS_ROOT CFG_NAME);
    raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE); raw_fixture(bak, new_bytes, CFG_MODERN_SIZE);
    const size_t valid[] = {CFG_LEGACY_SIZE, CFG_LEGACY_SIZE + 1, CFG_MODERN_BRANCH - 1,
        CFG_MODERN_SIZE, CFG_MODERN_SIZE + 1, CFG_MODERN_SIZE + 50};
    for (size_t n = 0; n < sizeof valid / sizeof valid[0]; ++n) {
        raw_fixture(cfg, old_bytes, valid[n]); assert(void_files_init(test_game, test_data));
        assert(exact(cfg, old_bytes, valid[n]));
    }
    assert(!cfg_valid_size(CFG_LEGACY_SIZE - 1) && !cfg_valid_size(CFG_MODERN_BRANCH) &&
        !cfg_valid_size(CFG_MODERN_SIZE - 1));
    raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE);
    /* Metadata and ordinary reads never change the startup decision. */
    assert(open_file(path, 0x1000, 0x4000) == 0 && void_files_profile_save_allowed());
    uint32_t file = create_file(path, GENERIC_READ_, OPEN_EXISTING_, 0); assert(file != WIN_INVALID_HANDLE);
    fail_read_fd = void_file_host_fd(file); fail_read_mode = 1;
    ARG(0) = file; ARG(1) = 0x6000; ARG(2) = 16; ARG(3) = 0x1000; ARG(4) = 0;
    assert(!ReadFile_impl()); fail_read_mode = 0; fail_read_fd = -1;
    assert(void_handle_close(file) && void_files_profile_save_allowed());
    assert(!unlink(cfg) && !unlink(bak));
    assert(void_files_init(test_game, test_data) && void_files_profile_save_allowed());
    assert(create_file(path, GENERIC_READ_, OPEN_EXISTING_, 0) == WIN_INVALID_HANDLE);
    assert(void_files_profile_save_allowed());
    file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(write_piece(file, 0, CFG_MODERN_SIZE) && void_handle_close(file));
    /* Resolve main and backup independently, including exact-first ambiguity. */
    char mixed_cfg[1600], mixed_bak[1700];
    char *slash = strrchr(cfg, '/');
    snprintf(mixed_cfg, sizeof mixed_cfg, "%s/%s", profile, CFG_NAME);
    for (char *p = strrchr(mixed_cfg, '/') + 1; *p; ++p) if (*p >= 'a' && *p <= 'z') *p -= 32;
    snprintf(mixed_bak, sizeof mixed_bak, "%s.BaK", cfg);
    assert(!rename(cfg, mixed_cfg)); raw_fixture(mixed_cfg, old_bytes, 17);
    raw_fixture(mixed_bak, new_bytes, CFG_MODERN_SIZE);
    assert(void_files_init(test_game, test_data) && exact(mixed_cfg, new_bytes, CFG_MODERN_SIZE));
    struct stat lower, upper;
    int aliases = !stat(cfg, &lower) && !stat(mixed_cfg, &upper) &&
        lower.st_dev == upper.st_dev && lower.st_ino == upper.st_ino;
    if (!aliases) {
        raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE + 1);
        raw_fixture(mixed_cfg, new_bytes, 13); assert(void_files_init(test_game, test_data));
        assert(exact(cfg, old_bytes, CFG_MODERN_SIZE + 1) && exact(mixed_cfg, new_bytes, 13));
    } else puts("case-insensitive storage: only distinct-name collision assertions SKIP");
    raw_fixture(cfg, old_bytes, 17); raw_fixture(bak, old_bytes, CFG_MODERN_SIZE);
    assert(void_files_init(test_game, test_data) && exact(cfg, old_bytes, CFG_MODERN_SIZE));
    /* No-write truncate requests must fail without touching the old inode. */
    snprintf(path, sizeof path, CFG_WINDOWS_ROOT "access.sav");
    char target[1600]; snprintf(target, sizeof target, "%s/access.sav", profile);
    raw_fixture(target, old_bytes, 100);
    for (uint32_t mode = CREATE_ALWAYS_; mode <= TRUNCATE_EXISTING_; mode += 3) {
        assert(create_file(path, GENERIC_READ_, mode, 0) == WIN_INVALID_HANDLE);
        assert(exact(target, old_bytes, 100));
    }
    /* CREATE_NEW opened while missing must not overwrite a later publication. */
    snprintf(path, sizeof path, CFG_WINDOWS_ROOT "exclusive.sav");
    snprintf(target, sizeof target, "%s/exclusive.sav", profile);
    file = create_file(path, GENERIC_WRITE_, CREATE_NEW_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(write_piece(file, 0, 100)); raw_fixture(target, old_bytes, 100);
    assert(!void_handle_close(file) && last_error == ERROR_FILE_EXISTS_ && exact(target, old_bytes, 100));
    /* NAME_MAX applies to the final basename, not to an appended temporary suffix. */
    char name[256]; memset(name, 'n', 251); memcpy(name + 251, ".sav", 5);
    snprintf(path, sizeof path, CFG_WINDOWS_ROOT "%s", name);
    snprintf(target, sizeof target, "%s/%s", profile, name);
    file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(strlen(strrchr(file_get(file)->temp_path, '/') + 1) < 80);
    assert(write_piece(file, 0, 100) && void_handle_close(file) && exact(target, new_bytes, 100));
    /* Dead temps in case-varied map directories use the normal resolver. */
    pid_t dead = fork(); assert(dead >= 0); if (!dead) _exit(0);
    int status; assert(waitpid(dead, &status, 0) == dead);
    const char *map_dirs[] = {"MaPs", "MaPsExTrEmE"};
    for (size_t n = 0; n < 4; ++n) {
        char dir[1600], temp[1700], foreign[1700];
        snprintf(dir, sizeof dir, "%s/%s", n < 2 ? test_game : profile, map_dirs[n % 2]); mkdirs(dir);
        snprintf(temp, sizeof temp, "%s/.sh-%ld-991.shtmp", dir, (long)dead);
        snprintf(foreign, sizeof foreign, "%s/foreign.%ld-991.shtmp", dir, (long)dead);
        raw_fixture(temp, "x", 1); raw_fixture(foreign, "x", 1);
        assert(void_files_init(test_game, test_data)); assert(access(temp, F_OK) && !access(foreign, F_OK));
    }
    /* Failed unlink is scoped to its directory; recovery copies are exempt. */
    char *temp = NULL; int fd = temp_open(target, &temp, O_WRONLY); assert(fd >= 0); assert(!close(fd));
    fail_unlink = 1; int calls = unlink_calls; remove_temp(temp);
    assert(cleanup_backoff(temp) && unlink_calls == calls + 1);
    remove_temp(temp); assert(unlink_calls == calls + 1);
    char *another = NULL; assert(temp_open(target, &another, O_WRONLY) < 0 && !another);
    char separate[1700]; snprintf(separate, sizeof separate, "%s/separate/save.sav", test_data);
    char dir[1700]; snprintf(dir, sizeof dir, "%s/separate", test_data); mkdirs(dir);
    fd = temp_open(separate, &another, O_WRONLY); assert(fd >= 0); assert(!close(fd));
    fail_unlink = 0;
    pthread_mutex_lock(&cleanup_lock); cleanup_dirs[cleanup_slot(temp)].retry_after = 0; pthread_mutex_unlock(&cleanup_lock);
    remove_temp(temp); remove_temp(another); free(temp); free(another);
    puts("review: trailing layouts, metadata/read independence, access, no-replace, NAME_MAX, installation/profile maps, case aliases and per-directory backoff PASS");
}
static void startup_probe_cases(void)
{
    char saved_data[1400]; strcpy(saved_data, test_data);
    snprintf(test_data, sizeof test_data, "%s/probe-tests", saved_data);
    assert(void_files_init(test_game, test_data));
    char profile[1600], cfg[1700], bak[1800];
    snprintf(profile, sizeof profile, "%s/Documents/" GAME_PROFILE, test_data);
    snprintf(cfg, sizeof cfg, "%s/" CFG_NAME, profile); snprintf(bak, sizeof bak, "%s.bak", cfg);
    const char *path = CFG_WINDOWS_ROOT CFG_NAME;
    raw_fixture(cfg, old_bytes, CFG_MODERN_SIZE); raw_fixture(bak, new_bytes, CFG_MODERN_SIZE);
    strcpy(fail_stat_path, cfg); fail_stat_error = EACCES; fail_stat_remaining = 3; stat_failures = 0;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_OK && stat_failures == 3);
    fail_stat_error = EIO; fail_stat_remaining = -1; stat_failures = 0;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_UNKNOWN && stat_failures == 10);
    fail_stat_error = 0;
    assert(create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0) == WIN_INVALID_HANDLE);
    assert(exact(cfg, old_bytes, CFG_MODERN_SIZE) && exact(bak, new_bytes, CFG_MODERN_SIZE));
    assert(void_files_init(test_game, test_data) && void_files_profile_save_allowed());
    strcpy(fail_open_path, cfg); fail_open_remaining = -1;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_UNKNOWN);
    fail_open_path[0] = 0; assert(!void_files_profile_save_allowed());
    assert(!unlink(cfg) && !unlink(bak));
    uint32_t file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
    assert(write_piece(file, 0, CFG_MODERN_SIZE) && void_handle_close(file));
    for (int backup = 0; backup < 2; ++backup) for (int mode = 1; mode <= 2; ++mode) {
        raw_fixture(cfg, old_bytes, backup ? 17 : CFG_MODERN_SIZE); raw_fixture(bak, new_bytes, CFG_MODERN_SIZE);
        strcpy(fail_read_path, backup ? bak : cfg); fail_read_mode = mode;
        assert(void_files_init(test_game, test_data) && cfg_state == CFG_UNKNOWN);
        fail_read_path[0] = 0; fail_read_mode = 0; fail_read_fd = -1;
        assert(exact(cfg, old_bytes, backup ? 17 : CFG_MODERN_SIZE) && exact(bak, new_bytes, CFG_MODERN_SIZE));
        assert(create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0) == WIN_INVALID_HANDLE);
        assert(void_files_init(test_game, test_data) && void_files_profile_save_allowed());
    }
    assert(!unlink(cfg)); strcpy(fail_stat_path, bak); fail_stat_error = EACCES; fail_stat_remaining = -1;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_UNKNOWN);
    assert(access(cfg, F_OK) && exact(bak, new_bytes, CFG_MODERN_SIZE)); fail_stat_error = 0;
    assert(create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0) == WIN_INVALID_HANDLE);
    assert(exact(cfg, new_bytes, CFG_MODERN_SIZE)); /* Disk recovered; RAM still default. */
    assert(void_files_init(test_game, test_data) && void_files_profile_save_allowed());
    pid_t dead = fork(); assert(dead >= 0); if (!dead) _exit(0);
    int status; assert(waitpid(dead, &status, 0) == dead);
    char stale[1800]; snprintf(stale, sizeof stale, "%s/.sh-%ld-998.shtmp", profile, (long)dead);
    raw_fixture(stale, "x", 1); assert(!unlink(cfg)); fail_unlink = 1;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_OK && exact(cfg, new_bytes, CFG_MODERN_SIZE));
    fail_unlink = 0;
    pthread_mutex_lock(&cleanup_lock); cleanup_dirs[cleanup_slot(stale)].retry_after = 0; pthread_mutex_unlock(&cleanup_lock);
    remove_temp(stale);
    assert(!unlink(cfg)); fail_copy_io = 1;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_UNKNOWN && access(cfg, F_OK)); fail_copy_io = 0;
    assert(void_files_init(test_game, test_data) && cfg_state == CFG_OK && exact(cfg, new_bytes, CFG_MODERN_SIZE));
    char large[1700]; snprintf(large, sizeof large, "%s/large.bin", profile);
    int fd = open(large, O_WRONLY | O_CREAT | O_TRUNC, 0600); assert(fd >= 0);
    for (int i = 0; i < 8; ++i) assert(write(fd, old_bytes, sizeof old_bytes) == sizeof old_bytes);
    assert(!close(fd));
    file = create_file(CFG_WINDOWS_ROOT "large.bin", GENERIC_READ_, OPEN_EXISTING_, 0); assert(file != WIN_INVALID_HANDLE);
    close_on_read = file; ARG(0) = file; ARG(1) = 0; ARG(2) = 65536; ARG(3) = ARG(4) = 0;
    assert(ReadFile_impl() && !close_on_read && !memcmp(GPTR(0), old_bytes, sizeof old_bytes));
    strcpy(test_data, saved_data); assert(void_files_init(test_game, test_data));
    puts("startup probe: bounded retries, UNKNOWN/default RAM latch, main/backup errors and shorts, absence, recovery failures/exemption, yielded read close PASS");
}

int main(int argc, char **argv)
{
    assert(argc == 2 || (argc == 5 && !strcmp(argv[1], "--score-writer")));
    assert(mmap((void *)(uintptr_t)VOID_GUEST_BASE, 0x10000, PROT_READ | PROT_WRITE,
        MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) == (void *)(uintptr_t)VOID_GUEST_BASE);
    if (argc == 5) {
        snprintf(test_game, sizeof test_game, "%s", argv[2]);
        snprintf(test_data, sizeof test_data, "%s", argv[3]);
        mkdirs(test_game); mkdirs(test_data); assert(void_files_init(test_game, test_data));
        char scores[1600]; snprintf(scores, sizeof scores, "%s/scores", test_game); mkdirs(scores);
        snprintf(final, sizeof final, "%s/shared.sco", scores);
        snprintf(guest, sizeof guest, GAME_INSTALL "\\scores\\shared.sco");
        memset(new_bytes, atoi(argv[4]), sizeof new_bytes); payload = sizeof new_bytes;
        assert(!pthread_mutex_lock(&machine)); owned = 1; g_esp = 0xF000;
        for (int n = 0; n < 20; ++n) writer(1);
        return 0;
    }
    char root[1400]; snprintf(root, sizeof root, "%s/stronghold-savecheck-XXXXXX", argv[1]); assert(mkdtemp(root));
    snprintf(test_game, sizeof test_game, "%s/game", root); mkdirs(test_game);
    snprintf(test_data, sizeof test_data, "%s/data", root); assert(void_files_init(test_game, test_data));
    assert(!pthread_mutex_lock(&machine)); owned = 1; g_esp = 0xF000;
    for (size_t i = 0; i < sizeof old_bytes; ++i) { old_bytes[i] = (i * 13 + 19) & 255; new_bytes[i] = (i * 7 + 37) & 255; }
    char profile[1600], saves[1700], scores[1600];
    snprintf(profile, sizeof profile, "%s/Documents/" GAME_PROFILE, test_data);
    snprintf(saves, sizeof saves, "%s/" GAME_SAVES, profile); snprintf(scores, sizeof scores, "%s/scores", test_game); mkdirs(scores);
    const char *extensions[] = {"cfg", "sav", "msv", "sco", "dat", "map", "tmp", "txt"};
    for (size_t n = 0; n < sizeof extensions / sizeof extensions[0]; ++n) {
        char path[700]; snprintf(path, sizeof path, "C:\\Users\\Player\\Documents\\" GAME_PROFILE "\\extension.%s", extensions[n]);
        uint32_t file = create_file(path, GENERIC_WRITE_, CREATE_ALWAYS_, 0); assert(file != WIN_INVALID_HANDLE);
        assert(!!file_get(file)->temp_path == (n != 7));
        assert(void_handle_close(file));
    }
    srand(0x5A17);
    kill_cases("sav", saves, "C:\\Users\\Player\\Documents\\" GAME_PROFILE "\\" GAME_SAVES);
    kill_cases("cfg", profile, "C:\\Users\\Player\\Documents\\" GAME_PROFILE);
    kill_cases("sco", scores, GAME_INSTALL "\\scores");
    failure_and_visibility(profile); recovery_cases(profile); stale_cases(profile); review_cases(profile); startup_probe_cases();
    printf("save transactions PASS; fixtures retained in %s\n", root); return 0;
}
