#include "../android/host/game_profile.h"
#include <assert.h>
#include <stdio.h>
#include <sys/mman.h>

static int saves, stamp = 1234, fail_commit, load_blocked;
int void_files_profile_save_allowed(void) { return !load_blocked; }
static uint64_t commits;
uint64_t void_files_cfg_commits(void) { return commits; }
static uint32_t unreadable;
void void_log(const char *format, ...) { (void)format; }
int void_vm_readable(uint32_t address, uint32_t size)
{ return address != unreadable && address >= 0x400000 && (uint64_t)address + size <= 0x4000000; }
void void_regs_save(void_regs *r) { memset(r, 0, sizeof *r); r->eax = stamp; }
void void_regs_load(const void_regs *r) { stamp = r->eax; }
uint32_t void_call_guest(uint32_t fn, int count, const uint32_t *args, int pops)
{ assert(fn == PROFILE_SAVE && !count && !args && !pops); ++saves; if (!fail_commit && !load_blocked) ++commits; stamp = 0; return 0; }

int main(void)
{
    assert(mmap(GPTR(0x400000), 0x3c00000, PROT_READ | PROT_WRITE,
        MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) != MAP_FAILED);
    const uint32_t startup[] = {0, 3, 40, 48
#ifndef STRONGHOLD_ORIGINAL
        , 26
#endif
    };
    MEM16(PROFILE_NAME) = 0x65E5; MEM16(PROFILE_NAME + 2) = 0x672C;
    for (size_t i = 0; i < sizeof startup / sizeof startup[0]; ++i) stronghold_profile_frame(startup[i], 0);
    stronghold_profile_frame(41, 0); assert(!saves && !profile_ready);
    stronghold_profile_frame(41, 1); assert(saves == 1 && stamp == 1234);
    stronghold_profile_frame(41, 1); assert(saves == 1);
#ifdef STRONGHOLD_ORIGINAL
    /* The original military next-mission screen is state 26. */
    ++MEM8(PROFILE_GAME + 0x3c); stronghold_profile_frame(26, 0); assert(saves == 2);
    --saves;
#endif
    /* A battle/menu transition alone must not write the profile. */
    stronghold_profile_frame(14, 0); stronghold_profile_frame(37, 0); assert(saves == 1);
    size_t bytes = 0;
    for (size_t i = 0; i < sizeof profile_fields / sizeof profile_fields[0]; ++i) {
        uint32_t address = PROFILE_GAME + profile_fields[i].offset, count = profile_fields[i].size;
        bytes += count; assert(bytes <= sizeof profile_progress);
        printf("field %08X %u\n", address, count);
        /* Both ends matter: best times and the last unlocked stage must persist. */
        const uint32_t ends[] = {address, address + count - 1};
        for (size_t k = 0; k < 2; ++k) {
            int before = saves; ++MEM8(ends[k]);
            unreadable = address; stronghold_profile_frame(37, 0); assert(saves == before);
            unreadable = 0; stronghold_profile_frame(37, 0); assert(saves == before + 1 && stamp == 1234);
            stronghold_profile_frame(37, 0); assert(saves == before + 1);
        }
    }
#ifdef STRONGHOLD_ORIGINAL
    assert(bytes == 36);
#else
    assert(bytes == 512);
#endif
    int before = saves;
    ++MEM8(PROFILE_GAME + profile_fields[0].offset);
    stronghold_profile_frame(40, 0); stronghold_profile_frame(41, 0); assert(saves == before);
    stronghold_profile_frame(41, 1); assert(saves == before + 1);
    before = saves; MEM16(PROFILE_NAME + 4) = 'A';
    stronghold_profile_frame(14, 0); assert(saves == before);
    stronghold_profile_frame(41, 1); assert(saves == before + 1 && stamp == 1234);
    stronghold_profile_frame(41, 1); assert(saves == before + 1);
    /* Failure must retain both snapshots, suppress the retry for 2 seconds,
     * then retry even though the in-memory fields have not changed again. */
    before = saves; ++MEM8(PROFILE_GAME + profile_fields[0].offset); fail_commit = 1;
    stronghold_profile_frame(37, 0); assert(saves == before + 1 && profile_failure_streak);
    stronghold_profile_frame(37, 0); assert(saves == before + 1);
    profile_retry_after = 0; fail_commit = 0;
    stronghold_profile_frame(37, 0); assert(saves == before + 2 && !profile_failure_streak);
    /* A first frame that already includes progress must not absorb it. */
    profile_ready = 0; before = saves; stronghold_profile_frame(37, 0);
    assert(saves == before + 1 && profile_ready);
    /* A failed name-only commit remains dirty after accept_name drops. */
    before = saves; MEM16(PROFILE_NAME + 6) = 'B'; fail_commit = 1;
    stronghold_profile_frame(41, 1); assert(saves == before + 1 && profile_name_pending);
    fail_commit = 0; profile_retry_after = 0;
    stronghold_profile_frame(37, 0);
    assert(saves == before + 2 && !profile_name_pending && profile_name[3] == 'B');
    /* Existing cfg load failure must not absorb a name or progress checkpoint. */
    load_blocked = 1; before = saves; MEM16(PROFILE_NAME + 8) = 'C';
    stronghold_profile_frame(41, 1); assert(saves == before + 1 && profile_name_pending);
    stronghold_profile_frame(37, 0); assert(saves == before + 1);
    load_blocked = 0; profile_retry_after = 0; stronghold_profile_frame(37, 0);
    assert(saves == before + 2 && profile_name[4] == 'C');
    /* The latest acceptance supersedes an uncommitted name, including a revert. */
    before = saves; MEM16(PROFILE_NAME + 8) = 'D'; fail_commit = 1;
    stronghold_profile_frame(41, 1); assert(saves == before + 1 && profile_name_pending);
    MEM16(PROFILE_NAME + 8) = 'C'; stronghold_profile_frame(41, 1);
    assert(saves == before + 1 && profile_pending_name[4] == 'C');
    fail_commit = 0; profile_retry_after = 0; stronghold_profile_frame(37, 0);
    assert(saves == before + 2 && profile_name[4] == 'C' && !profile_name_pending);
    puts("profile: accepted UTF16 name, every campaign/trail field, startup/dialog guards, unchanged frames and registers PASS");
    return 0;
}
