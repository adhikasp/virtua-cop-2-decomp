"""Tests for the parity claims this project makes.

Run with `make test` (or `python3 -m pytest tests` if pytest is installed).
Each test maps to one claim in the README:

  test_decoder_matches_mame          our disassembler == MAME's, word for word
  test_listing_roundtrips            text -> words -> the original ROM bytes
  test_no_overlapping_instructions   the analysis never decodes a word twice
  test_code_coverage_is_reported     coverage is measured and above a floor
  test_loader_rejects_wrong_roms     a bad ROM set fails loudly, not silently

If `roms/vcop2.zip` is absent the tests that need the image are skipped with a
clear message rather than passing vacuously.
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)

ROM_PATH = os.path.join(ROOT, "roms", "vcop2.zip")
BUILD = os.path.join(ROOT, "build")
IMAGE_PATH = os.path.join(BUILD, "program.bin")

import i960listing as listing
import romload
from analysis import Analysis
from i960dis import Disassembler


def _need_image():
    if not os.path.exists(IMAGE_PATH):
        if not os.path.exists(ROM_PATH):
            raise unittest.SkipTest("no ROM set at roms/vcop2.zip")
        os.makedirs(BUILD, exist_ok=True)
        roms = romload.load_roms(ROM_PATH)
        with open(IMAGE_PATH, "wb") as fh:
            fh.write(romload.build_program_image(roms))
    with open(IMAGE_PATH, "rb") as fh:
        return fh.read()


class ParityTest(unittest.TestCase):
    """The claims that make 'binary parity' mean something."""

    @classmethod
    def setUpClass(cls):
        cls.image = _need_image()
        cls.dis = Disassembler(cls.image)
        cls.analysis = Analysis(cls.image, cls.dis).run()

    def _word(self, addr):
        if addr + 4 > len(self.image):
            return 0
        return int.from_bytes(self.image[addr:addr + 4], "big")

    def test_decoder_matches_mame(self):
        """Every aligned word decodes exactly as MAME's own disassembler does."""
        oracle = os.path.join(TOOLS, "oracle", "i960_oracle")
        if not os.path.exists(oracle):
            self.skipTest("reference oracle not built; run `make oracle`")
        proc = subprocess.run([oracle, IMAGE_PATH], stdout=subprocess.PIPE,
                              check=True)
        mismatches = []
        for line in proc.stdout.decode("utf-8", "replace").splitlines():
            parts = line.split(" ", 2)
            if len(parts) != 3:
                continue
            addr, ref_len, ref_text = int(parts[0], 16), int(parts[1]), parts[2]
            ins = self.dis.disassemble(addr)
            if ins.text != ref_text or ins.length != ref_len:
                mismatches.append((addr, ref_text, ins.text))
        self.assertEqual(mismatches[:5], [],
                         "%d words differ from MAME" % len(mismatches))
        self.assertGreater(len(proc.stdout), 1000)

    def test_listing_roundtrips(self):
        """Reassembling the listing reproduces the ROM byte for byte."""
        n = len(self.image)
        addr = 0
        while addr + 4 <= n:
            ins = self.dis.disassemble(addr)
            text = listing.format_instruction(
                self._word(addr), self._word(addr + 4), addr)
            words = listing.assemble(text, addr, self._word)
            for i, w in enumerate(words):
                self.assertEqual(
                    w, self._word(addr + 4 * i),
                    "at 0x%08x: %r reassembled to 0x%08x, ROM has 0x%08x"
                    % (addr, text, w, self._word(addr + 4 * i)))
            addr += 4 * len(words)
        self.assertGreaterEqual(addr, n)

    def test_no_overlapping_instructions(self):
        """The analysis never claims the same byte as part of two instructions."""
        self.assertEqual(self.analysis.overlaps(), [])
        self.assertEqual(self.analysis.conflicts, [])

    def test_every_listed_entry_actually_decodes(self):
        """Nothing is reported as a function or label unless code is there.

        A symbol table entry is a claim that an instruction starts at that
        address.  A root or a zero-filled table slot can name an address where
        nothing decodes, and emitting that anyway produced a `fn_00000000.s`
        that did not exist while `symbols.csv` said it did.
        """
        listed = self.analysis.functions() + self.analysis.labels()
        self.assertNotEqual(listed, [])
        missing = [a for a in listed if a not in self.analysis.insns]
        self.assertEqual(missing, [],
                         "%d symbols name an address with no instruction"
                         % len(missing))
        self.assertEqual(self.analysis.undecoded_entries(), [],
                         "a root or call target named an address that does not "
                         "decode")

    def test_rom_header_matches_mame_quoted_code(self):
        """The image is the one MAME's driver quotes opcodes from.

        MAME's model2.cpp comments the exact words at 0x5A524 for this game; if
        the ROM interleave were wrong these would not match even though every
        other check could still pass.
        """
        quoted = [0x90803000, 0x005D05FC, 0x5CB01E01, 0x92B03000, 0x00E80004]
        for i, expected in enumerate(quoted):
            addr = 0x5A524 + 4 * i
            self.assertEqual(self._word(addr), expected,
                             "0x%08x does not match the word MAME quotes" % addr)

    def test_code_coverage_is_reported(self):
        """Coverage is measured, and stays above the recorded floor."""
        covered = len(self.analysis.claim) * 4
        fraction = covered / 0x5d480
        self.assertGreater(fraction, 0.85,
                           "coverage fell to %.1f%%" % (100 * fraction))
        self.assertGreater(len(self.analysis.functions()), 500)

    def test_loader_rejects_wrong_roms(self):
        """A ROM set that does not match the manifest fails loudly."""
        with self.assertRaises(SystemExit):
            romload.build_program_image({"0badc0de": b"\x00" * 16})


if __name__ == "__main__":
    unittest.main(verbosity=2)
