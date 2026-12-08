# The reference oracle

`upstream/i960dis.cpp` and `upstream/i960dis.h` are MAME's
`src/devices/cpu/i960/i960dis.cpp` and `.h`, copied **verbatim**:

| file | sha256 |
|---|---|
| `upstream/i960dis.cpp` | `9dacecda192083d07e1f390d29b65b29565eb64a2f6c0796cebee681a02303d5` |
| `upstream/i960dis.h`   | `d3a15cb6b50f2bd1b40f36eecb266c430517d007e8414526168a8d85268e8a99` |

Pinned at MAME commit `221f40f1b15b652bea634d61e4fe066829ef1e81` (2025-03-26,
"i960: Further disassembly fixes"). Verified 2026-12-08 by downloading those two
paths from that commit and diffing: no differences. BSD-3-Clause, copyright
Farfetch'd and R. Belmont; the license header is intact at the top of each file.

Everything else here exists only to let those files compile outside a MAME tree:

- `upstream/emu.h` — the shim. MAME's file starts with `#include "emu.h"`, and
  what it actually needs from it is a handful of `util::` names
  (`disasm_interface`, `data_buffer`, `offs_t`, `sext`, `string_format`,
  `stream_format`) plus a few `STEP_*` flags. Providing them under the name the
  include already asks for is what keeps `i960dis.cpp` byte-for-byte untouched —
  an earlier version of this shim sat beside a re-included copy of the file and
  had to edit two include lines, which is exactly the kind of change that would
  make the comparison prove less than it claims.
- `i960_oracle.cpp` — a `main()` that reads a raw big-endian image and prints one
  line per word: `<address> <length> <text>`

Keeping the reference source verbatim is the point. If these files were edited
to agree with our decoder, the comparison would prove nothing.

```
make oracle
tools/oracle/i960_oracle build/program.bin > build/oracle.txt
```

`tools/gen_tables.py` reads `upstream/i960dis.cpp` directly to extract the
mnemonic, register and format tables, so `tools/i960_tables.py` is generated
rather than transcribed.

Upstream: <https://github.com/mamedev/mame/blob/221f40f1b15b652bea634d61e4fe066829ef1e81/src/devices/cpu/i960/i960dis.cpp>
