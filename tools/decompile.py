"""End-to-end driver: ROM set in, verified source tree out.

    python3 tools/decompile.py [--roms roms/vcop2.zip] [--out build]

Steps, each of which can fail loudly:

  1. load the ROM set and interleave the i960 program image
  2. prove the decoder against MAME's own (tools/check_disasm.py)
  3. recover functions and blocks (tools/analysis.py)
  4. prove the listing is lossless (tools/check_roundtrip.py)
  5. write listings, per-function files and symbols

The order matters: the output is only written after parity has been re-proved
on this exact image, so a generated tree can never quietly stop matching the ROM.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import check_disasm
import check_roundtrip
import emit
import romload
from analysis import Analysis
from i960dis import Disassembler


def run(cmd, **kw):
    print("$ " + " ".join(cmd))
    return subprocess.call(cmd, cwd=ROOT, **kw)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--roms", default=os.path.join(ROOT, "roms", "vcop2.zip"))
    ap.add_argument("--out", default=os.path.join(ROOT, "build"))
    ap.add_argument("--skip-oracle", action="store_true",
                    help="skip the MAME reference comparison (needs the oracle built)")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    image_path = os.path.join(args.out, "program.bin")

    print("== 1. build the i960 program image from the ROM set")
    roms = romload.load_roms(args.roms)
    image = romload.build_program_image(roms)
    with open(image_path, "wb") as fh:
        fh.write(image)
    print("   %d bytes, sha1 %s"
          % (len(image), romload.hashlib.sha1(image).hexdigest()))

    print("== 2. prove the decoder against MAME's own disassembler")
    oracle = os.path.join(HERE, "oracle", "i960_oracle")
    if args.skip_oracle:
        print("   skipped by request")
    else:
        if not os.path.exists(oracle):
            print("   building the oracle")
            if run(["g++", "-O2", "-std=c++17", "-o", oracle,
                    os.path.join(HERE, "oracle", "i960_oracle.cpp"),
                    os.path.join(HERE, "oracle", "upstream/i960dis.cpp")]) != 0:
                print("   could not build the oracle; re-run with --skip-oracle")
                return 1
        ref = os.path.join(args.out, "mame_ref.txt")
        with open(ref, "w") as fh:
            if subprocess.call([oracle, image_path], stdout=fh, cwd=ROOT) != 0:
                print("   oracle failed")
                return 1
        if check_disasm.main([sys.argv[0], image_path, ref]) != 0:
            return 1

    print("== 3. recover functions and basic blocks")
    analysis = Analysis(image, Disassembler(image)).run()
    stats = analysis.stats()
    covered = len(analysis.claim) * 4
    print("   %(instructions)d instructions, %(functions)d functions, "
          "%(labels)d labels, %(overlaps)d overlaps, %(conflicts)d conflicts"
          % stats)
    if stats["undecoded_entries"]:
        print("   %d entries named an address that does not decode: %s"
              % (stats["undecoded_entries"],
                 ", ".join("0x%08x" % a
                           for a in analysis.undecoded_entries()[:8])))
    print("   %d bytes covered (%.1f%% of the 0x5d480-byte code region)"
          % (covered, 100.0 * covered / 0x5d480))
    if stats["overlaps"]:
        print("   refusing to emit: the analysis produced overlapping instructions")
        return 1

    print("== 4. prove the listing reassembles byte-exactly")
    if check_roundtrip.main([sys.argv[0], image_path]) != 0:
        return 1

    print("== 5. write the source tree")
    emitter = emit.Emitter(analysis, image)
    src = os.path.join(args.out, "src")
    sym = emitter.write_symbols(src)
    segs = emitter.write_segments(os.path.join(src, "listings"))
    funcs = emitter.write_functions(os.path.join(src, "functions"))
    print("   %s" % sym)
    print("   %d segment listings in %s" % (len(segs), os.path.join(src, "listings")))
    print("   %d function files in %s" % (len(funcs), os.path.join(src, "functions")))
    print("\nDone. Parity verified; tree at %s" % src)
    return 0


if __name__ == "__main__":
    sys.exit(main())
