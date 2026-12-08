# The hardware this code runs on

Two sources, kept apart on purpose: what the **board** provides (MAME's
`src/mame/sega/model2.cpp`, the `vcop2` ROM definition and the
`model2a_crx_mem` map it uses) and what **this binary** does (read out of the
image, with the address that proves each line). Where the two disagree the
binary wins, because the binary is the thing being decompiled.

## Board

Virtua Cop 2 is Model 2A-CRX: Sega game ID 833-12266, ROM board 834-12267.
Intel 80960KB main CPU at 25 MHz (`50_MHz_XTAL / 2`), an MB86234 geometry
coprocessor, a 68000 sound board with the Sega custom DSP and a Yamaha SCSP, and
Model 2 graphics. Cabinet is upright, two light guns — the driver wires the guns
through the 315-5649 I/O chip's serial channel 2 rather than analogue sticks.

## Program memory

The i960's program is four 512 KiB chips loaded as `ROM_LOAD32_WORD`: within
each pair one chip supplies one 16-bit half of every word, and each half is
stored byte-swapped inside its chip. Pairs at `0x000000` (`epr-18524.12`,
`epr-18525.13`) and `0x100000` (`epr-18518.14`, `epr-18519.15`) interleave into
2 MiB of big-endian dwords, which is what the CPU fetches.

Four byte orders all produce a *readable* image and only one produces the one
the hardware runs, so the loader picks a lane assignment and then checks it
against three independent facts read out of the result:

| fact | value | where it comes from |
|---|---|---|
| PRCB pointer | `0x000000C0` | header word at `0x004`, and the value it points at is the PRCB |
| interrupt table | `0x00001A80` | PRCB+20 |
| interrupt stack | `0x005FF500` | PRCB+24, inside the work-RAM window |
| reset PC | `0x00000860` | header word at `0x00C`; decodes as a valid instruction |

One more check runs as a test: MAME's own source quotes the opcodes at
`0x5A524` in a comment explaining this game's interrupt-delay workaround, and
the image matches them word for word (`test_rom_header_matches_mame_quoted_code`).

## Reset state, as the ROM declares it

`0x860` is the first instruction. In order:

1. **A wait-state table.** `0x860`–`0x88C` copies words from `0xEB0` to
   `0x00E00000` until it meets `0xFFFFFFFF` — 14 words, `0x38` bytes, which is
   exactly the CPU-control window MAME maps at `0x00E00000`–`0x00E00037`.
2. **Coprocessor held in reset.** `0x890` is `shlo 31,1,r3` → `r3 = 1 << 31`, and
   `0x894` is `shlo 19,19,r4` → `r4 = 19 << 19 = 0x00980000`, then `st r3,(r4)`.
   Read carefully, `shlo src1,src2,dst` computes `dst = src2 << src1` (MAME's
   core, `case 0xc`), so this stores `0x80000000` to `0x00980000` — the top bit
   that MAME's `copro_ctl1_w` treats as "start copro upload". It is the first
   thing the boot code does, and `0x1160` does the mirror image afterwards.
3. **RAM cleared in three loops**, and the counts close the windows exactly:

   | loop | cleaves | words | ends at |
   |---|---|---|---|
   | `0x89C` | `0x00500000` | `0x273F8` | `0x0059CFDC` |
   | `0x8C0` | `0x0059D000` | `0x18C00` | `0x005FFFFC` |
   | `0x8E4` | `0x00900000` | `1 << 15` | `0x0091FFFC` |

   The first two together are the full 1 MiB work-RAM window
   `0x00500000`–`0x005FFFFF`; the third is the full 128 KiB buffer RAM. The
   split at `0x59D000` is not a mistake in the code — with the exact counts,
   `0x500000 + 0x273F8*4` lands one word short of `0x59D000`, so the two loops
   tile the window without a gap or an overlap.
4. **Relocation.** A `bal` to `0x968` runs a `ldq`/`stq` block copy; called
   twice, it moves `0x404` bytes from `0x1A80` to `0x005FF000` and `0xB0` bytes
   from `0xC0` to `0x005FF410`. The relocated PRCB is the second one, so
   `0x948`'s `st g12,0x014(g2)` writes `0x005FF000` into the field at
   `0x005FF410 + 20` — the interrupt-table pointer, repointed at the copy. That
   instruction is the proof that PRCB+20 is the interrupt table, not an
   assumption about the i960 architecture.
5. **Restart.** `0x94C` calls `0x1380`, then `synmovq` sends an IAC
   "reinitialise" message to the CPU's own control port, and `0x964` is
   `b 0x964` — a zero-instruction spin. The message at `0xEA0` is
   `93000000 00000000 005FF410 0000097C`: the descriptor, the new PRCB, and
   `0x97C` as the entry point.

The relocated interrupt table is mostly empty: vectors 0–8 and 28–31 hold
`0x00000000`, 9–12 and 17–27 point at `0x1130`, 13 at `0xF60`, 14 at `0x1030`,
15 at `0x1050`, 16 at `0x1110`. A zero slot means "no handler" — the analysis
refuses to read it as a pointer (`is_code_pointer` in `tools/analysis.py`),
which is what keeps address 0 out of the symbol table.

## Memory map

The left column is the window MAME decodes; the right column is what this binary
actually touches through it, with one example instruction.

| window | device (MAME) | used by the game |
|---|---|---|
| `0x000000`–`0x1FFFFF` | program ROM | `lda 0x00000860` — the code itself |
| `0x00500000`–`0x005FFFFF` | work RAM | `lda 0x00500000,r14` at `0x89C`, cleared by the reset loop |
| `0x00800000`–`0x00803FFF` | geometry registers | `lda 0x00800000,r4` at `0x11D0`, then `st r3,0x004(r4)` / `0x008(r4)` |
| `0x00804000`–`0x00807FFF` | geometry program port | `st g4,0x00804000` at `0x568C8` |
| `0x00880000`–`0x00883FFF` | copro function port | `r5 = 17 << 19 = 0x00880000` at `0x116C` |
| `0x00884000`–`0x00887FFF` | copro FIFO | `st r3,0x00004000(r5)` at `0x1184` |
| `0x00900000`–`0x0091FFFF` | buffer RAM, mirrored | `lda 0x00900000` at `0x8E4`, cleared by the reset loop |
| `0x00980000`–`0x0098003F` | copro control, geometry control, TGP ID | `st r3,(r4)` with `r4 = 0x00980000` at `0x1168`; `ld 0x0098000C,g4` at `0x55024` |
| `0x00E00000`–`0x00E00037` | CPU control (wait states) | `lda 0x00E00000,g0` at `0x860` — the reset copy loop's destination |
| `0x00E80000`–`0x00E80007` | IRQ request / enable | `st g6,0x00E80004` — mask and unmask interrupts |
| `0x01000000`–`0x010FFFFF` | tile generator | `lda 0x01000000,r4` at `0xA64` |
| `0x01800000`–`0x01803FFF` | palette | `stos r7,0x01800000(r5)` at `0xAE8`, and `0x01802000` — the two halves |
| `0x01C00000`–`0x01C00043` | 315-5649 I/O | `lda 0x01C00000,r4` at `0x9F0`, then `stob r5,0x040(r4)` — the `0x01C00040` hole MAME maps as `nopw` |
| `0x01C80000` | 8251 UART | not seen in the recovered code |
| `0x01D00000`–`0x01D03FFF` | backup SRAM | not seen in the recovered code |
| `0x02000000`–`0x03FFFFFF` | data ROM (main_data) | `lda 0x02800000,r6` at `0x136C0` |

## The coprocessor upload, read end to end

This is the clearest confirmation in the whole image that the address map above
is the one this binary uses, because the protocol matches MAME's driver line for
line and every address is computed by the code rather than stored as a literal.

`0x1160`, called once during boot:

| address | instruction | effect |
|---|---|---|
| `0x1160` | `shlo 31,1,r3` | `r3 = 0x80000000` |
| `0x1164` | `shlo 19,19,r4` | `r4 = 0x00980000` |
| `0x1168` | `st r3,(r4)` | set the "upload" bit in copro control |
| `0x116C` | `shlo 19,17,r5` | `r5 = 0x00880000` |
| `0x1170` | `lda 0x0005d480,r6` | source: the embedded DSP program |
| `0x1178` | `lda 0x0005f048,r7` | end of source, 1,778 words later |
| `0x1184` | `st r3,0x00004000(r5)` | each word → `0x00884000`, the FIFO |
| `0x1198` | `mov 0,r3` | `r3 = 0` |
| `0x119C` | `st r3,(r4)` | clear the upload bit: "boot copro" |

MAME's `copro_ctl1_w` reacts to exactly that edge — set the high bit to start an
upload, clear it to boot — and the FIFO it drains lives at `0x00884000`. So the
inline data at `0x5D480` is the DSP program, and `0x00884000` is where it goes.

Two consequences worth knowing while reading the listing. First, the coprocessor
ports are reachable **only** through register arithmetic; a literal-search for
`0x884000` in the code finds nothing, which is why the map above is derived from
MAME and then confirmed by following operands. Second, `0x568B0` does the same
thing again at run time for the geometry program — `shlo r4,1,g4` doubling each
word before `st g4,0x00804000` — so the two upload loops are not duplicates.

## What is not claimed

No timing, no bus quirks and no coprocessor behaviour is inferred here beyond
what the driver source states. One quirk is worth carrying over because it looks
like a bug in the listing and is not: the 80960KB's bus control logic and
scoreboarding can buffer a write, so this game writes `0x00E80004` twice in a
row to force the interrupt mask to take effect immediately. MAME documents it in
`irq_enable_w`, and the two consecutive identical stores at `0x5A530` and
`0x5A538` are that workaround. Do not "optimise" them.
