"""Reproducible PC/NDK transaction selfchecks; never accesses adb or a device.

Windows: python tools/test_save_transactions.py --pc --arm64
Linux:   python tools/test_save_transactions.py --pc
The NDK binaries accept a directory, e.g. /sdcard, and retain only their own
mkdtemp subtree. Kill-enabled game builds use build_android.py --kill-test;
that option appends -killtest to STRONGHOLD_BUILD_DIR (or build/arm64).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/qa-20261220/savefix"
EDITIONS = {"extreme": [], "classic": ["-DSTRONGHOLD_CLASSIC"], "stronghold": ["-DSTRONGHOLD_ORIGINAL"]}


def pc_command(args):
    if sys.platform == "win32":
        folder = "/mnt/" + ROOT.drive[0].lower() + ROOT.as_posix()[2:]
        return ["wsl", "sh", "-lc", "cd " + shlex.quote(folder) + " && " + shlex.join(args)]
    return args


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pc", action="store_true")
    parser.add_argument("--arm64", action="store_true")
    parser.add_argument("--only", choices=("files", "game_profile", "win32", "threads", "save_transaction"))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    flags = ["-O2", "-std=gnu11", "-Iandroid/runtime", "-Iandroid/host", "-ffunction-sections", "-fdata-sections"]
    link = ["-Wl,--gc-sections", "-pthread", "-lm"]
    if args.arm64:
        from build_android import CLANG, TARGET
        (OUT / "arm64").mkdir(exist_ok=True)
        for edition, defines in EDITIONS.items():
            target = OUT / "arm64" / ("save-transactions-" + edition)
            subprocess.run([str(CLANG), "--target=" + TARGET, *flags, *defines, "-DSTRONGHOLD_KILL_TEST",
                            "tests/save_transaction_selfcheck.c", *link, "-o", str(target)], cwd=ROOT, check=True)
            print("ARM64 built:", target.name, flush=True)
    if args.pc:
        (OUT / "pc").mkdir(exist_ok=True)
        # WSL1 lacks MAP_FIXED_NOREPLACE. These tests reserve only known test VAs.
        # No production runtime header is altered; __aarch64__ selects its C ABI.
        compat = OUT / "pc-compat.h"
        compat.write_text("#include <sys/mman.h>\n#undef MAP_FIXED_NOREPLACE\n#define MAP_FIXED_NOREPLACE MAP_FIXED\n")
        common = ["clang", *flags, "-D_GNU_SOURCE", "-D__aarch64__", "-DVOID_GUEST_BASE=0x10000000ull"]

        kernel = subprocess.check_output(pc_command(["uname", "-r"]), cwd=ROOT, text=True)
        wsl1 = "Microsoft" in kernel and "WSL2" not in kernel.upper()

        def run(edition):
            defines = EDITIONS[edition]
            for test in ([args.only] if args.only else ("files", "game_profile", "win32", "threads", "save_transaction")):
                output = f"build/qa-20261220/savefix/pc/{test}-{edition}"
                command = [*common, *([] if test == "threads" else ["-include", "build/qa-20261220/savefix/pc-compat.h"]),
                           *defines, *(["-DSTRONGHOLD_SELFCHECK_WSL1"] if test == "threads" and wsl1 else []),
                           *(["-DSTRONGHOLD_KILL_TEST"] if test == "save_transaction" else []),
                           f"tests/{test}_selfcheck.c", *link, "-o", output]
                compiled = subprocess.run(pc_command(command), cwd=ROOT, capture_output=True, text=True)
                if compiled.returncode:
                    raise RuntimeError(f"{test}-{edition} compile failed:\n{compiled.stdout}\n{compiled.stderr}")
                command = [output, "/tmp"] if test == "save_transaction" else [output]
                result = subprocess.run(pc_command(command), cwd=ROOT, capture_output=True, text=True)
                (OUT / f"{test}-{edition}.log").write_text(result.stdout + result.stderr)
                if result.returncode:
                    raise RuntimeError(f"{test}-{edition}: {result.returncode}\n{result.stdout}\n{result.stderr}")
                print(f"{test}-{edition}: PASS", flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(run, EDITIONS))
        if not args.only or args.only == "save_transaction":
            cross = r'''import pathlib, subprocess, tempfile, time
root = pathlib.Path(tempfile.mkdtemp(prefix="stronghold-shared-scores-"))
game = root / "game"
(game / "scores").mkdir(parents=True)
score = game / "scores/shared.sco"
allowed = {bytes([value]) * 8192 for value in (17, 91, 165)}
score.write_bytes(bytes([17]) * 8192)
processes = [subprocess.Popen(["build/qa-20261220/savefix/pc/save_transaction-" + edition,
    "--score-writer", str(game), str(root / edition), str(value)])
    for edition, value in (("classic", 91), ("extreme", 165))]
reads = 0
while any(p.poll() is None for p in processes):
    assert score.read_bytes() in allowed
    reads += 1
    time.sleep(0.0005)
assert all(p.wait() == 0 for p in processes)
assert score.read_bytes() in allowed and not list(game.rglob("*.shtmp"))
print("classic/extreme concurrent shared scores:", reads, "atomic reader snapshots PASS")
'''
            checked = subprocess.run(pc_command(["python3", "-c", cross]), cwd=ROOT, capture_output=True, text=True)
            (OUT / "shared-scores.log").write_text(checked.stdout + checked.stderr)
            if checked.returncode:
                raise RuntimeError(checked.stdout + checked.stderr)
            print(checked.stdout.strip(), flush=True)


if __name__ == "__main__":
    main()
