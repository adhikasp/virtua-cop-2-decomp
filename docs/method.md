# How the analysis works

## Roots

A disassembler that starts scanning at `0x000000` produces nonsense: the first
64 bytes are the ROM header and the next two kilobytes are tables. Code is found
from what the hardware uses:

1. **reset vector** — the header word at `0x0C` (`0x00000860`)
2. **interrupt vectors** — the 32 words at PRCB+20 pointing into the code region
3. **IAC reinitialise** — the reset code restarts the CPU through an IAC message;
   the word after that descriptor is a second entry point (`0x97C`)
4. **call targets** — every direct `call` and `bal`, followed transitively
5. **code pointers in data** — a word in a data table that points into the code
   region *and* lands on a linear-sweep block boundary (527 of them)

## Discovery

From each root the analysis decodes forward until something stops it: an
unconditional branch, a return, an indirect branch, or an address already
decoded. Conditional branches enqueue their target and fall through. Calls
enqueue their target and fall through. Direct branch targets inside the code
region are adopted as block starts.

## Gap filling

Code reached only through an indirect jump — `bx (reg)`, a handler table, a
state machine — leaves no trace in the instruction stream. The standard remedy
is to adopt addresses that satisfy two independent conditions:

- the address **follows a block terminator** in a linear sweep of the region, so
  it looks like the start of a routine rather than the middle of one; and
- it **decodes as a valid instruction**.

These entries are recorded as labels, not functions: the evidence for them is
weaker, and saying so is more useful than pretending all 4,715 entries are equal.
`symbols.csv` keeps the distinction.

## The invariant that keeps it honest

Adopting candidate addresses can collide with an instruction decoded earlier
from another path. The dangerous case is not hypothetical: of the 8-byte `lda`
instructions in the accepted code, **856 have a second word that decodes as a
valid instruction on its own**. The second word of `lda 0x00800000,r4` at
`0x11D0` is the literal `0x00800000`, and MAME's decoder accepts that as
`be 0x800000`-style nonsense with equal confidence.

So every claimed word is tracked, and any decode that would start inside or span
an accepted instruction is rejected and counted. Two functions of the analysis
do that work: `_inside_two_word_insn` refuses to adopt a start whose predecessor
is a longer valid instruction that covers it, and `_walk` records a `conflict`
for any decode that overlaps. The build prints both counts, and `make test`
asserts they are zero, because a listing with overlapping instructions describes
bytes that cannot all be code at once.

Without the check the analysis reported overlaps on second words; with it the
count is zero and the 856 candidates are correctly left as part of their `lda`.

## Function bodies

A function body is what its entry can actually reach: fallthrough and branch
targets, not descending into calls, stopping wherever another entry point is met
(a tail call into a different routine). Address-slicing would be simpler and
wrong — it would cut a function at the next label and glue in the byte range of
whatever came before.

## Coverage

88.3% of the 382,080-byte code region is covered by recovered instructions.
The remainder is the embedded geometry-coprocessor program at `0x5D480`, data
tables, padding, and code reachable only through indirect dispatch that nothing
in the stream points at. The figure is printed by every build rather than
rounded up in prose.
