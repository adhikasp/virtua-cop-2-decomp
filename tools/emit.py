"""Emit the recovered program as a navigable, reassemblable source tree.

Output (all generated from the ROM, never committed):

  <out>/symbols.csv          address, kind, and the evidence for the entry
  <out>/listings/seg_XX.s    the complete program, every word in order
  <out>/functions/fn_X.s     one file per evidenced function, with its callers,
                             callees and body
"""

import os

import i960listing as L

SEGMENT = 0x10000


class Emitter(object):
    def __init__(self, analysis, image):
        self.a = analysis
        self.image = image
        self.n = len(image)

    def word(self, addr):
        if addr < 0 or addr + 4 > self.n:
            return 0
        return int.from_bytes(self.image[addr:addr + 4], "big")

    def render(self, addr):
        """(text, length_in_words) for the instruction at `addr`."""
        ins = self.a.insns.get(addr)
        if ins is None:
            return ".word 0x%08x" % self.word(addr), 1
        return (L.format_instruction(ins.raw, self.word(addr + 4), addr),
                ins.length // 4)

    def write_symbols(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "symbols.csv")
        with open(path, "w") as fh:
            fh.write("address,kind,origin\n")
            for addr in self.a.functions():
                fh.write("0x%08x,function,%s\n"
                         % (addr, self.a.roots.get(addr, "unknown")))
            for addr in self.a.labels():
                fh.write("0x%08x,label,gap fill\n" % addr)
        return path

    def write_segments(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        entries = set(self.a.entries)
        paths = []
        for base in range(0, self.n, SEGMENT):
            end = min(base + SEGMENT, self.n)
            lines = []
            addr = base
            while addr < end:
                if addr in entries:
                    kind = ("function" if self.a.roots.get(addr) != "gap fill"
                            else "label")
                    lines.append("")
                    lines.append("; --- %s 0x%08x (%s) ---"
                                 % (kind, addr, self.a.roots.get(addr, "?")))
                text, words = self.render(addr)
                lines.append("0x%08x  %s" % (addr, text))
                for k in range(1, words):
                    lines.append("0x%08x  ; (upper word of the instruction above)"
                                 % (addr + 4 * k))
                addr += 4 * words
            path = os.path.join(out_dir, "seg_%02x.s" % (base // SEGMENT))
            with open(path, "w") as fh:
                fh.write("; Virtua Cop 2 -- Sega Model 2A-CRX i960 program\n")
                fh.write("; segment 0x%06x-0x%06x, generated from the ROM "
                         "by tools/emit.py\n" % (base, end))
                fh.write("; Every line reassembles to the original bytes; "
                         "see tools/check_roundtrip.py\n\n")
                fh.write("\n".join(lines))
                fh.write("\n")
            paths.append(path)
        return paths

    def write_functions(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        paths = []
        for addr in self.a.functions():
            body = self.a.function_body(addr)
            if not body:
                continue
            callers = sorted(self.a.callers.get(addr, ()))
            callees = sorted({i.target for i in body
                              if i.is_call and i.target is not None})
            path = os.path.join(out_dir, "fn_%08x.s" % addr)
            with open(path, "w") as fh:
                fh.write("; function 0x%08x\n" % addr)
                fh.write("; discovered as: %s\n" % self.a.roots.get(addr, "?"))
                fh.write("; callers : %s\n"
                         % (", ".join("0x%08x" % c for c in callers) or "none"))
                fh.write("; callees : %s\n"
                         % (", ".join("0x%08x" % c for c in callees) or "none"))
                fh.write("; body    : %d instructions\n\n" % len(body))
                for ins in body:
                    text = L.format_instruction(ins.raw, self.word(ins.address + 4),
                                                ins.address)
                    fh.write("0x%08x  %s\n" % (ins.address, text))
            paths.append(path)
        return paths
