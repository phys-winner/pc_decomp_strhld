"""Verify HD campaign unlock mutations and next-screen ids on the pinned original EXE.
Only filesystem/config, map-existence and audiovisual state-transition leaves are
stubbed; the original military/economic unlock decision instructions execute.
"""
import json
import capstone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from test_game_text import Editor
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP


def main():
    result = []
    # Signed reader branch limits from the same hash-pinned original binaries.
    # The complete legacy/modern fread totals are 455/826 and 957/1328.
    branches = []
    for edition, compare, branch, limit in (
        ("stronghold", 0x47EC47, 0x47EC50, 500),
        ("classic", 0x49649F, 0x4964A8, 1000),
        ("extreme", 0x49662D, 0x496636, 1000),
    ):
        image = Editor(edition)
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        compare_insn = next(md.disasm(bytes(image.u.mem_read(compare, 8)), compare))
        branch_insn = next(md.disasm(bytes(image.u.mem_read(branch, 8)), branch))
        assert compare_insn.mnemonic == "cmp" and compare_insn.op_str == f"edi, {hex(limit)}"
        assert branch_insn.mnemonic == "jge"
        branches.append(dict(edition=edition, sha256=image.sha, compare=hex(compare),
                             legacy_upper_exclusive=limit, modern_branch=branch_insn.op_str))
    game = 0x1503D30
    for label, fn, offset, mission in (("military", 0x460960, 0x3C, 1), ("economic", 0x460A40, 0x40, 22)):
        for map_exists in (0, 1):
            e = Editor("stronghold")
            e.w(game + 0x38, mission)
            e.w(game + offset, mission)
            e.w(game + 0x44, 0)
            e.w(game + 0x60, 1)  # skip an optional narrative scene
            e.w(0x1008144, 1)
            events = []

            def ret(value=0, pop=0):
                sp = e.u.reg_read(UC_X86_REG_ESP)
                e.u.reg_write(UC_X86_REG_EAX, value)
                e.u.reg_write(UC_X86_REG_EIP, e.r(sp))
                e.u.reg_write(UC_X86_REG_ESP, sp + 4 + pop)

            def hook(pc):
                sp = e.u.reg_read(UC_X86_REG_ESP)
                if pc == 0x47F2C0:
                    events.append({"original_cfg_save": e.r(game + offset)})
                    ret()
                elif pc == 0x496180:
                    ret(map_exists, 4)
                elif pc == 0x45BEB0:
                    state = e.r(sp + 4)
                    events.append({"next_state": state})
                    ret(pop=8)

            e.run(fn, this=game, hook=hook)
            assert e.u.reg_read(UC_X86_REG_EIP) == e.end
            assert e.r(game + offset) == mission + 1
            state = events[-1]["next_state"]
            assert state in (26, 28, 29)
            # This is the exact production filter; HD's 26 must be eligible.
            assert state not in (0, 3, 40, 48, 41)
            result.append(dict(campaign=label, sha256=e.sha, function=hex(fn), watched_offset=hex(offset),
                               before=mission, after=e.r(game + offset), map_exists=map_exists, events=events))
    out = ROOT / "build/qa-20261220/savefix/hd-profile-proof.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    out.with_name("cfg-reader-branches.json").write_text(json.dumps(branches, indent=2) + "\n")
    print("HD/Crusader original cfg reader branch limits 500/1000 PASS")
    print("HD military/economic watched unlock mutations and eligible next-mission states PASS")


if __name__ == "__main__":
    main()
