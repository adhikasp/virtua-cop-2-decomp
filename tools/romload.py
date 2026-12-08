"""Build the i960 program image of Virtua Cop 2 (Sega Model 2A-CRX) from vcop2.zip.

The program ROMs are four 512 KiB chips on a 32-bit-wide bus, loaded as
ROM_LOAD32_WORD: chip A holds the low 16-bit half-word, chip B the high half,
and each half-word is stored little-endian inside the chip.  Interleaving them
therefore yields big-endian 32-bit words, which is what the i960 fetches.

Nothing copyrighted lives in this repository: the images are built on the
user's own machine from the user's own ROM set.
"""

import hashlib
import os
import sys
import zipfile

# MAME src/mame/sega/model2.cpp, ROM_START( vcop2 ): name -> (crc, sha1, rom offset)
# The program bus is 32 bits wide and the four 512 KiB chips are loaded with
# ROM_LOAD32_WORD: each chip contributes one 16-bit half of every 32-bit word,
# stored byte-swapped inside the chip, so a chip pair interleaves into
# big-endian dwords -- the byte order the i960 fetches instructions in.
PROGRAM_ROMS = [
    ("epr-18524.12", "1858988b", "2979f8470cc31e6c5c32c6fec1a87dbd29b52309",
     0x000000, "hi"),
    ("epr-18525.13", "0c13df3f", "6b4188f04aad80b89f1826e8ca47cff763980410",
     0x000000, "lo"),
    ("epr-18518.14", "7842951b", "bed4ec9a5e59807d17e5e602bdaf3c68fcba08b6",
     0x100000, "hi"),
    ("epr-18519.15", "31a30edc", "caf3c2676508a2ed032d3657ac640a257f04bdd4",
     0x100000, "lo"),
]

ROM_SIZE = 0x080000
PROGRAM_SIZE = 0x200000


def _crc32(data):
    import zlib
    return format(zlib.crc32(data) & 0xffffffff, "08x")


def load_roms(zip_path):
    """Return {crc32: bytes} for every file in the zip (names are not trusted)."""
    out = {}
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            data = zf.read(info.filename)
            out[_crc32(data)] = data
            out.setdefault("_names", {})[_crc32(data)] = info.filename
    return out


def build_program_image(roms):
    """Interleave the four program ROMs into the 2 MiB i960 address space."""
    image = bytearray(PROGRAM_SIZE)
    for name, crc, sha1, offset, half in PROGRAM_ROMS:
        data = roms.get(crc)
        if data is None:
            raise SystemExit("missing program ROM %s (crc %s)" % (name, crc))
        if len(data) != ROM_SIZE:
            raise SystemExit("ROM %s has size %#x, expected %#x"
                             % (name, len(data), ROM_SIZE))
        got = hashlib.sha1(data).hexdigest()
        if got != sha1:
            raise SystemExit("ROM %s sha1 %s != %s" % (name, got, sha1))
        lane = 0 if half == "lo" else 2
        for i in range(0, ROM_SIZE, 2):
            # chip bytes are stored little-endian inside each half-word
            word = data[i:i + 2][::-1]
            base = offset + (i // 2) * 4 + lane
            image[base:base + 2] = word
    return bytes(image)


def main(argv):
    zip_path = argv[1] if len(argv) > 1 else "roms/vcop2.zip"
    out_path = argv[2] if len(argv) > 2 else "build/program.bin"
    if not os.path.exists(zip_path):
        raise SystemExit("no such ROM set: %s" % zip_path)
    roms = load_roms(zip_path)
    image = build_program_image(roms)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(image)
    print("wrote %s (%d bytes, sha1 %s)"
          % (out_path, len(image), hashlib.sha1(image).hexdigest()))
    print("  SAT      = %#010x" % int.from_bytes(image[0:4], "big"))
    prcb = int.from_bytes(image[4:8], "big")
    print("  PRCB     = %#010x" % prcb)
    if prcb + 28 <= len(image):
        print("  int table= %#010x" % int.from_bytes(image[prcb + 20:prcb + 24], "big"))
        print("  int stack= %#010x" % int.from_bytes(image[prcb + 24:prcb + 28], "big"))


if __name__ == "__main__":
    main(sys.argv)
