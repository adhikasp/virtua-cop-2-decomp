# Virtua Cop 2 — i960 decompilation

Virtua Cop 2 (Sega, 1995) runs on Sega Model 2A-CRX hardware: an Intel i960KB
CPU with a geometry coprocessor, a 68000 sound board and a Model 2 graphics
board. This project turns the game's own program ROMs into a readable,
browsable source tree — and proves, mechanically, that the tree still describes
the exact bytes that shipped.

No ROM, no game data and no generated code is in this repository. The tree is
built on your machine from your own ROM set.

```
make analyze     # roms/vcop2.zip -> build/src/  (verified)
make test        # assert every parity claim below
```

## What you get

`build/src/` after `make analyze`:

- `listings/seg_00.s … seg_1f.s` — the complete 2 MiB program, every word in
  address order, with function and label markers inline
- `functions/fn_XXXXXXXX.s` — one file per recovered function, headed with the
  evidence that made it a function (reset vector, interrupt vector, call target,
  or a pointer found in data), its callers and its callees
- `symbols.csv` — every entry point, its kind and its origin

Measured on the retail set:

| | |
|---|---|
| instructions recovered | 69,028 |
| function entry points | 1,193 functions + 3,521 labels from gap filling |
| code region covered | 337,464 of 382,080 bytes (88.3%) |
| overlapping decodes | 0 |
| decoder disagreements with MAME | 0 of 524,288 words |
| words that fail to reassemble | 0 of 524,288 |

## Binary parity: how it is proved, not asserted

Three independent checks run on every build, and the build refuses to write
output if any of them fails.

**1. The decoder is MAME's, provably.** `tools/oracle/upstream/i960dis.cpp` is
MAME's own i960 disassembler, copied **byte-for-byte** (sha256 and the pinned
upstream commit are recorded in `tools/oracle/README.md`). It compiles outside a
MAME tree unchanged, because the shim sits at the path it already includes — so
not one line of the reference decoder is edited. The oracle
disassembles all 524,288 words of the program image; `tools/check_disasm.py`
compares that against this project's decoder. Zero differences, including
instruction length. The instruction tables in `tools/i960_tables.py` are not
typed by hand — `tools/gen_tables.py` extracts them from that same reference
source, so a transcription typo is not possible.

**2. The listing is lossless.** MAME's disassembly text cannot be reassembled:
it drops the branch-prediction bit on CTRL/COBR instructions, prints MEMA and
MEMB displacements with the same notation although they are different encodings,
and loses field information on some REG forms. `tools/i960listing.py` defines a
canonical syntax that keeps every bit — the differences are documented in
`docs/listing-format.md` — and `tools/check_roundtrip.py` reassembles every
instruction and compares against the original ROM bytes. All 2,097,152 bytes
come back exactly.

**3. The analysis cannot invent code.** Recursive descent plus gap filling can
easily produce two instructions that claim the same byte. The analysis tracks
every claimed word and rejects any decode that would overlap one already
accepted; `test_no_overlapping_instructions` asserts the count stays zero.

## Method

Code is found from the roots the hardware actually uses, not from a linear scan
of the whole image:

- the reset vector in the ROM header, and the PRCB behind it
- the 32-entry interrupt vector table the PRCB points at (nine of the 32 slots
  are populated; the rest are zero, which means "no handler" and is not read as
  an address)
- the IAC "reinitialise" entry the reset code restarts the CPU through
- every direct `call`/`bal` target, followed transitively
- code pointers found in data that land on a linear-sweep block boundary

Then a gap-filling pass adopts remaining addresses that both follow a proven
block terminator and decode cleanly — the standard way to recover code that is
only reachable through an indirect jump or a handler table. Those are emitted as
labels, not functions, because the evidence for them is weaker; the distinction
is kept in `symbols.csv` rather than papered over.

The recovered code is recognisably real, and two sites make that checkable
without trusting this project. `0x1160` sets the coprocessor's upload bit, streams
1,778 words from `0x5D480` into the FIFO at `0x884000`, and clears the bit to boot
it — the same protocol MAME's `copro_ctl1_w` implements. And `0x53160` ends with
`call 0x00000860`, i.e. it re-enters the reset routine: that is the game's soft
reset, and it is why the reset code has to be re-entrant.

## Docs

- `docs/hardware.md` — the board, the i960 reset state the ROM itself declares,
  and the memory map as this binary uses it
- `docs/listing-format.md` — the six encodings MAME's text cannot reassemble,
  and the syntax that fixes each
- `docs/method.md` — how code is found, what gap filling may adopt, and the
  overlap invariant that keeps it honest

## Layout

```
tools/
  romload.py        ROM set -> i960 memory image (verified by CRC and SHA-1)
  i960dis.py        i960 disassembler (tables generated, decoder checked)
  i960listing.py    invertible listing syntax + assembler
  analysis.py       recursive descent, gap filling, function bodies
  emit.py           writes the source tree
  decompile.py      the driver: all checks, then output
  check_disasm.py   parity vs MAME's disassembler
  check_roundtrip.py binary parity of the listing
  gen_tables.py     extracts instruction tables from the reference source
  oracle/           MAME's i960 disassembler, verbatim, plus a shim
tests/              the parity claims as executable assertions
docs/               hardware notes, listing format, analysis method
```

## Requirements

Python 3.8+ and `g++` for the reference oracle (only needed by `make test`;
`make analyze` runs the oracle too, or pass `--skip-oracle`).

## Legal

Unofficial fan research, not affiliated with or endorsed by SEGA. Virtua Cop 2
and everything in it belongs to its owners. You need your own copy of the ROM
set; none of it is here, and nothing generated from it is here either.
