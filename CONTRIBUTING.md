# Working on this

```
make analyze     # ROM set -> build/src (runs all three parity checks first)
make test        # 7 assertions, ~5 s
make oracle      # rebuild MAME's disassembler as the reference
make tables      # regenerate tools/i960_tables.py from the reference source
make clean
```

## The rule that matters

Every claim about the binary in the README and in `docs/` has to be produced by a
command here, or it does not go in. While writing this repository several
sentences were true of nothing: a memory map invented rather than read, a
`procedure table` root that scanned an arbitrary window and found one address the
interrupt table had already given, a "6 overlaps" figure quoted from memory, and a
documented `c` marker for the branch-hint bit that the encoder never emitted.
Each is now either measured or deleted.

So when you change something, run it and paste the number. If you cannot, write
`unverified` next to it.

## If you change the decoder

`tools/i960_tables.py` is generated: do not hand-edit it. Change
`tools/oracle/upstream/i960dis.cpp` (a verbatim MAME file — do not edit it either)
by updating the pin in `tools/oracle/README.md`, then `make tables`.

If you change `tools/i960listing.py`, `make test` and
`tools/check_roundtrip.py` both have to stay green. The residue mechanism is the
escape hatch, not the design: prefer extending the text so a word needs no
residue, and only fall back to a mask for bits no text can carry. `make analyze`
prints nothing about residues, so check the ratio yourself:

```
python3 - <<'PY'
import sys; sys.path.insert(0, "tools")
import i960dis, i960listing as L
img = open("build/program.bin", "rb").read()
d = i960dis.Disassembler(img)
n = r = 0
for a in range(0x860, 0x5D480, 4):
    w = int.from_bytes(img[a:a+4], "big")
    if not d.disassemble(a).valid:
        continue
    n += 1
    if " ; " in L.format_instruction(w, 0, a):
        r += 1
print("%d/%d encodings need a residue (%.1f%%)" % (r, n, 100.0 * r / n))
PY
```

The current figure is 8,712/74,284 (11.7%). It should go down, not up.

## If you change the analysis

`make analyze` prints `0 overlaps, 0 conflicts`; both must stay zero, and
`test_no_overlapping_instructions` enforces it. `test_every_listed_entry_actually_decodes`
enforces the other half: nothing may appear in `symbols.csv` that no file
describes. When adding a root, check it actually adds entries — the procedure
table root was removed precisely because it added none.

## ROM set

Not in this repository, and never will be. `roms/README.md` says what to put
where. Do not commit `build/`, and do not paste long listing excerpts into issues;
a few instructions to illustrate a point is fine, whole functions are not.
