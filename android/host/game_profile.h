#ifndef STRONGHOLD_GAME_PROFILE_H
#define STRONGHOLD_GAME_PROFILE_H
#include "host.h"
#include "edition.h"
#include <string.h>
#include <time.h>

/* Only persistent campaign fields from the original config writer, not live match timers. */
#ifdef STRONGHOLD_ORIGINAL
#define PROFILE_GAME 0x1503D30u
#define PROFILE_NAME (0xEC64F0u + 336)
#define PROFILE_SAVE 0x47F2C0u
static const struct { uint32_t offset, size; } profile_fields[] = {
    {0x3c, 8}, {0x48, 4}, {0xc8, 24}
};
#else
#ifdef STRONGHOLD_CLASSIC
#define PROFILE_GAME 0x21259A0u
#define PROFILE_NAME (0x17893D0u + 336)
#define PROFILE_SAVE 0x496C20u
#else
#define PROFILE_GAME 0x2BB8E80u
#define PROFILE_NAME (0x20BC3F8u + 336)
#define PROFILE_SAVE 0x496DB0u
#endif
static const struct { uint32_t offset, size; } profile_fields[] = {
    {0x44, 20}, {0x5c, 4}, {0xe0, 24},
    {0x29b0, 204}, {0x2b50, 4}, {0x2b58, 124},
    {0x2cf8, 8}, {0x2d00, 120}, {0x2e9c, 4}
};
#endif
static uint8_t profile_progress[512];
static uint16_t profile_name[250], profile_pending_name[250];
static int profile_name_pending;
static int profile_ready, profile_failure_streak;
static uint64_t profile_retry_after;
static uint64_t profile_now(void)
{
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + t.tv_nsec;
}

/* Called on the guest thread: Android can kill the process without the original Exit callback. */
static void stronghold_profile_frame(uint32_t state, int accept_name)
{
    /* HD 460960 selects state 26 after military completion; 460A40 selects
     * 28/29 after economic completion. State 26 is NOT startup in HD. */
    if (state == 0 || state == 3 || state == 40 || state == 48 ||
#ifndef STRONGHOLD_ORIGINAL
        state == 26 ||
#endif
        (state == 41 && !accept_name)) return;
    uint8_t progress[sizeof profile_progress];
    size_t size = 0;
    for (size_t i = 0; i < sizeof profile_fields / sizeof profile_fields[0]; ++i) {
        uint32_t address = PROFILE_GAME + profile_fields[i].offset, count = profile_fields[i].size;
        if (!void_vm_readable(address, count)) return;
        memcpy(progress + size, GPTR(address), count);
        size += count;
    }
    /* The first eligible frame must persist, too: a first observation can already
     * contain a win. Absorbing it as a clean baseline loses that checkpoint. */
    int dirty = !profile_ready || memcmp(progress, profile_progress, size);
    uint16_t name[250] = {0};
    if (accept_name) {
        if (!void_vm_readable(PROFILE_NAME, sizeof name)) return;
        memcpy(name, GPTR(PROFILE_NAME), sizeof name); name[249] = 0;
        if (name[0] && (profile_name_pending || memcmp(name, profile_name, sizeof name))) {
            memcpy(profile_pending_name, name, sizeof name); profile_name_pending = 1;
        }
    }
    dirty |= profile_name_pending;
    if (!dirty || profile_now() < profile_retry_after) return;
    uint64_t before = void_files_cfg_commits();
    void_regs saved; void_regs_save(&saved);
    void_call_guest(PROFILE_SAVE, 0, NULL, 0);
    void_regs_load(&saved);
    if (void_files_cfg_commits() == before) {
        if (!profile_failure_streak) void_log("[profile] config commit failed; retaining dirty progress for retry");
        profile_failure_streak = 1;
        profile_retry_after = profile_now() + 2000000000ull;
        return;
    }
    memcpy(profile_progress, progress, size);
    if (profile_name_pending) memcpy(profile_name, profile_pending_name, sizeof profile_name);
    profile_name_pending = 0;
    profile_ready = 1;
    profile_failure_streak = 0;
    profile_retry_after = 0;
    void_log("[profile] saved player name/campaign progress");
}
#endif
