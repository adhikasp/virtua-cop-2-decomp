# The listing format, and why MAME's text cannot be reassembled

The point of this project is that the listing turns back into the exact shipped
bytes. MAME's disassembly text, handy as it is for debugging, cannot: several
encodings lose information when they are printed. Each is listed here with the
fix, so the syntax is a documented superset rather than an arbitrary choice.

Numbers below are measured on the retail image (`tools/check_roundtrip.py` and
the `residue` column), not estimated.

## 1. Bits the mnemonic form cannot express → a residue

The dominant case, and the one that makes exactness possible at all: many
opcodes carry a field that the printed operand list does not mention. `mov 0,r15`
is the group's `m3` register-select bit and a literal-versus-register distinction
that MAME's text renders identically to `mov 0,r15`.

**Fix:** when the canonical text is re-encoded and the result differs from the
real word, the difference is printed as an xor mask:

```
mov    0,r15 ; 0x00001000
cmpo   g2,g3 ; 0x00002000
testno r4    ; 0x00002020
```

The assembler applies the residue, so the word round-trips exactly. A clean
instruction has no residue and reads exactly like MAME's listing. In the program
region (`0x0`–`0x5D480`) **8,712 of 74,284 valid encodings (11.7%) carry one**,
and they are almost all two masks: `0x00001000` (5,647 — the `lda`/`mov` literal
form) and `0x00002000` (1,539). Counting the data regions as well raises it to
24,745 of 104,596 (23.7%), because a data word often decodes as a valid
instruction whose text then needs a residue to describe it. The residue is a fallback, never the mechanism: the encoder reconstructs
every word from the text first and only falls back to the mask for the bits the
text genuinely cannot carry.

## 2. The branch-prediction bit

CTRL and COBR instructions have a hint bit at bit 1 that the reference decoder
reads but never prints. In the program region **1,227 of 14,334 branch
instructions (8.6%) set it**; dropping it changes the byte. A caveat worth
knowing: no branch in the *recovered* code sets it — all 1,227 live in data
regions that happen to decode as branches. So the bit is exercised by the
round-trip check and by the codec, but the game's own branches never use it.

**Fix:** it is carried as a residue, `bal 0x00003c94 ; 0x00000002`, under rule 1
rather than as a special token. (An earlier draft of this document promised a
trailing `c` marker; no such marker is emitted, and the residue already covers
the case. The doc was wrong, not the encoder.)

## 3. MEMA vs MEMB displacement

Both formats print a displacement the same way in the reference decoder — as
bare hex — although MEMA carries 12 bits inside the instruction and MEMB carries
32 bits in the following word. A round trip cannot tell them apart.

**Fix:** width is the discriminator. MEMA prints exactly 3 hex digits
(`ld 0x0b0(g10),r15`), MEMB exactly 8 (`ld 0x00001344(g13),g2`). In the program region
11,965 memory operands are MEMA-width and 1,972 MEMB-width.

## 4. PC-relative MEMB

Mode `0x5` computes `ip + disp + 8` and the reference decoder prints the computed
address with no marker, so it collides with the absolute form.

**Fix:** the PC-relative form carries an explicit `(pc)` suffix,
`ld 0x00001234(pc),r15`. This game never uses mode `0x5` — the code is scanned to
confirm that — so the suffix appears in no line of the current listing. It is
implemented and tested anyway, because a format that only handles the words one
game happens to contain is not a format.

## 5. Data that decodes as an instruction

A word can be a valid encoding and still be a data constant, a jump-table entry
or padding. The reference decoder prints it as an instruction regardless.

**Fix:** a word that is not a valid encoding is printed as `.word 0x........`,
which carries the whole word and round-trips trivially. Whether a *valid* word is
code or data is decided by the analysis, not by the listing: bytes not reached by
control flow are emitted as `.word` in the segment listings, and in this game
that is 419,692 of 524,288 words (80.05%).

## 6. Instructions that own two words

A MEMB instruction with a 32-bit displacement occupies two words — 15,730 in the
program region. MAME's disassembler reports the length, but the text alone does not say
how many words to consume.

**Fix:** the second word is emitted on its own line, marked as the upper word of
the instruction above, so every line in a listing owns exactly one word and the
assembler never has to guess.

## The invariant

For every word `w` at address `a` in the image:

```
assemble(format(w, next_word(a), a), a) == [w, next_word(a) if the encoding needs it]
```

`tools/check_roundtrip.py` asserts this over the whole program — all 2,097,152
bytes, 506,093 instruction walks, zero encode errors, zero mismatches —
`tests/test_parity.py::test_listing_roundtrips` asserts it as a test, and
`make analyze` refuses to write output if it fails.
