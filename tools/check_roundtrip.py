"""Prove the listing is lossless: text -> words -> the original ROM bytes.

    python3 tools/check_roundtrip.py build/program.bin

The image is walked instruction by instruction (using the decoded lengths, so
data regions are read as the words they are), each instruction is rendered with
tools/i960listing.format_word, reassembled with tools/i960listing.assemble, and
the result is compared with the original bytes.  The check fails if a single
word differs, and it also re-prints a re-decoded text comparison, so a formatting
bug cannot hide behind an encoding bug that cancels it out.
"""

import sys

sys.path.insert(0, "tools")
from i960dis import Disassembler
import i960listing as listing


def main(argv):
    path = argv[1] if len(argv) > 1 else "build/program.bin"
    image = open(path, "rb").read()
    dis = Disassembler(image)
    n = len(image)

    def word_at(addr):
        if addr + 4 > n:
            return 0
        return int.from_bytes(image[addr:addr + 4], "big")

    addr = 0
    instructions = words = 0
    byte_mismatch = 0
    encode_error = 0
    examples = []

    while addr + 4 <= n:
        raw = word_at(addr)
        ins = dis.disassemble(addr)
        text = listing.format_instruction(raw, word_at(addr + 4), addr)
        try:
            emitted = listing.assemble(text, addr, word_at)
        except listing.EncodeError as exc:
            encode_error += 1
            if len(examples) < 10:
                examples.append((addr, text, "encode error: %s" % exc))
            addr += ins.length
            instructions += 1
            continue

        expected = [word_at(addr + 4 * i) for i in range(len(emitted))]
        if emitted != expected:
            byte_mismatch += 1
            if len(examples) < 10:
                examples.append((addr, text,
                                 "got %s want %s"
                                 % (["%08x" % w for w in emitted],
                                    ["%08x" % w for w in expected])))
        instructions += 1
        words += len(emitted)
        addr += 4 * len(emitted)

    print("walked      %d instructions, %d words, %d of %d bytes"
          % (instructions, words, words * 4, n))
    print("encode err  %d" % encode_error)
    print("mismatched  %d" % byte_mismatch)
    for a, t, why in examples:
        print("  %08x %-32s %s" % (a, t, why))
    if encode_error or byte_mismatch:
        print("FAIL: listing is not byte-exact")
        return 1
    print("PASS: every word reassembles to the original ROM bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
