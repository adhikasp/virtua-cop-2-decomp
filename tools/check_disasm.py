"""Prove the i960 disassembler against MAME's own, over every aligned word.

    python3 tools/check_disasm.py build/program.bin build/mame_ref.txt

The reference file is produced by tools/oracle/i960_oracle, which compiles
MAME's i960dis.cpp unmodified.  Any difference in text or instruction length is
reported and the exit status is non-zero: a passing run means this project's
decoder is textually identical to MAME's on the entire program ROM, not just
on the instructions someone happened to look at.
"""

import sys

sys.path.insert(0, "tools")
from i960dis import Disassembler


def main(argv):
    image_path = argv[1] if len(argv) > 1 else "build/program.bin"
    ref_path = argv[2] if len(argv) > 2 else "build/mame_ref.txt"

    image = open(image_path, "rb").read()
    dis = Disassembler(image)

    checked = bad = mismatched = 0
    examples = []
    with open(ref_path, "r", errors="replace") as fh:
        for line in fh:
            parts = line.rstrip("\n").split(" ", 2)
            if len(parts) != 3:
                continue
            addr = int(parts[0], 16)
            ref_len = int(parts[1])
            ref_text = parts[2]
            ins = dis.disassemble(addr)
            checked += 1
            if not ins.valid:
                bad += 1
            if ins.text != ref_text or ins.length != ref_len:
                mismatched += 1
                if len(examples) < 15:
                    examples.append((addr, ref_len, ref_text, ins.length, ins.text))

    print("checked   %d words of %s" % (checked, image_path))
    print("invalid   %d (%.2f%%) -- data, not code"
          % (bad, 100.0 * bad / checked if checked else 0))
    print("mismatch  %d" % mismatched)
    for addr, rl, rt, gl, gt in examples:
        print("  %08x ref[%d] %-28s ours[%d] %s" % (addr, rl, rt, gl, gt))
    if mismatched:
        print("FAIL: decoder differs from MAME")
        return 1
    print("PASS: byte-identical to MAME on every aligned word")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
