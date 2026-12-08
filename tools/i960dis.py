"""Intel i960 disassembler, one decoded instruction at a time.

The instruction tables come from MAME's src/devices/cpu/i960/i960dis.cpp
(BSD-3-Clause, Farfetch'd and R. Belmont, itself built on Intel's 80960
programmer's reference manuals).  tools/gen_tables.py extracts them so that no
instruction is retyped by hand here, and tools/check_disasm.py proves this
decoder against MAME's own compiled disassembler over every word of the game's
program ROM: the text produced is byte-identical to MAME's.
"""

from i960_tables import MNEMONIC, MNEM_REG, REGNAMES, FPRNAMES

U32 = 0xffffffff

# First match wins in MNEM_REG, exactly as in the reference decoder.
_MNEM_REG_INDEX = {}
for _opcode, _name, _flags in MNEM_REG:
    _MNEM_REG_INDEX.setdefault(_opcode, (_name, _flags))


def sext(value, bits):
    """Sign-extend the low `bits` bits of `value` (MAME's util::sext)."""
    sign = 1 << (bits - 1)
    return (value & (sign - 1)) - (value & sign)


class Instruction(object):
    """One decoded i960 instruction, with the facts a decompiler needs."""

    __slots__ = ("address", "raw", "length", "text", "op", "target",
                 "is_branch", "is_call", "is_return", "is_indirect",
                 "is_conditional", "reads", "writes", "valid")

    def __init__(self, address, raw):
        self.address = address
        self.raw = raw
        self.length = 4
        self.text = ""
        self.op = (raw >> 24) & 0xff
        self.target = None
        self.is_branch = False
        self.is_call = False
        self.is_return = False
        self.is_indirect = False
        self.is_conditional = False
        self.reads = ()
        self.writes = ()
        self.valid = True

    @property
    def mnemonic(self):
        return self.text.split(None, 1)[0] if self.text else "?"

    @property
    def ends_block(self):
        return self.is_branch or self.is_return

    def __repr__(self):
        return "<%08x: %s>" % (self.address, self.text)


class Disassembler(object):
    def __init__(self, mem, base=0):
        self.mem = mem
        self.base = base

    def dword(self, addr):
        off = addr - self.base
        if off < 0 or off + 4 > len(self.mem):
            return 0
        return int.from_bytes(self.mem[off:off + 4], "big")

    def disassemble(self, addr):
        raw = self.dword(addr)
        ins = Instruction(addr, raw)
        name, fmt, flags = MNEMONIC[ins.op]
        if fmt == 0:
            self._bad(ins)
        elif fmt == 1:
            self._ctrl(ins, raw, addr, flags)
        elif fmt == 2:
            self._cobr(ins, raw, addr, flags)
        elif fmt == 3:
            if (raw >> 12) & 1:
                self._memb(ins, raw, addr, self.dword(addr + 4), flags)
            else:
                self._mema(ins, raw, flags)
        else:
            self._reg(ins, raw)
        return ins

    # -- CTRL ------------------------------------------------------------
    def _ctrl(self, ins, raw, ip, cnt):
        name = MNEMONIC[ins.op][0]
        if raw & 1:
            return self._bad(ins)
        if cnt == 0:
            ins.text = name
            if name == "ret":
                ins.is_return = True
            return
        if cnt != 1:
            return self._bad(ins)
        target = (sext(raw & 0x00fffffc, 24) + ip) & U32
        ins.text = "%-8s0x%08x" % (name, target)
        ins.target = target
        ins.is_branch = True
        if name in ("call", "bal"):
            ins.is_call = True
        elif name != "b":
            ins.is_conditional = True

    # -- COBR ------------------------------------------------------------
    def _cobr(self, ins, raw, ip, cnt):
        name = MNEMONIC[ins.op][0]
        src1 = (raw >> 19) & 0x1f
        src2 = (raw >> 14) & 0x1f
        m1 = (raw >> 13) & 1
        s2 = raw & 1

        if cnt == 1:                        # test*
            ins.text = "%-8s%s" % (name, REGNAMES[src1])
            ins.reads = (REGNAMES[src1],)
            return
        if cnt != 3:
            return self._bad(ins)
        op1 = str(src1) if m1 else REGNAMES[src1]
        op2 = "sf%d" % src2 if s2 else REGNAMES[src2]
        # MAME computes this as a signed 64-bit value and prints it with %lx,
        # so a backward target comes out sign-extended to 64 bits
        # (0xfffffffffffffb50).  Reproduce that exactly so the parity check
        # compares like with like; `ins.target` keeps the 32-bit address a
        # decompiler actually needs.
        signed = sext(raw & 0x1ffc, 13) + ip
        ins.text = "%-8s%s,%s,0x%x" % (name, op1, op2, signed & 0xffffffffffffffff)
        ins.target = signed & U32
        ins.is_branch = True
        ins.is_conditional = True
        ins.reads = (op1, op2)

    # -- MEMA ------------------------------------------------------------
    def _mema(self, ins, raw, cnt):
        name = MNEMONIC[ins.op][0]
        srcdst = (raw >> 19) & 0x1f
        abase = (raw >> 14) & 0x1f
        mode = (raw >> 13) & 1
        offset = raw & 0xfff
        rs, rd = REGNAMES[srcdst], REGNAMES[abase]

        if mode == 0:
            if cnt == 1:
                ins.text = "%-8s0x%x" % (name, offset)
                self._note_indirect(ins, name)
            elif cnt == 2:
                ins.text = "%-8s0x%x,%s" % (name, offset, rs)
                ins.writes = (rs,)
            elif cnt == -2:
                ins.text = "%-8s%s,0x%x" % (name, rs, offset)
                ins.reads = (rs,)
            else:
                return self._bad(ins)
        else:
            if cnt == 1:
                ins.text = "%-8s0x%x(%s)" % (name, offset, rd)
                ins.reads = (rd,)
                self._note_indirect(ins, name)
            elif cnt == 2:
                ins.text = "%-8s0x%x(%s),%s" % (name, offset, rd, rs)
                ins.reads = (rd,)
                ins.writes = (rs,)
            elif cnt == -2:
                ins.text = "%-8s%s,0x%x(%s)" % (name, rs, offset, rd)
                ins.reads = (rs, rd)
            else:
                return self._bad(ins)

    # -- MEMB ------------------------------------------------------------
    def _memb(self, ins, raw, ip, disp, cnt):
        name = MNEMONIC[ins.op][0]
        srcdst = (raw >> 19) & 0x1f
        abase = (raw >> 14) & 0x1f
        mode = (raw >> 10) & 0xf
        scale = (raw >> 7) & 0x7
        index = raw & 0x1f
        rs, rd, rx = REGNAMES[srcdst], REGNAMES[abase], REGNAMES[index]

        if (raw & 0x60) != 0 or scale > 4:
            return self._bad(ins)
        ins.length = 8 if (mode == 0x5 or mode >= 0xc) else 4

        if mode == 0x4:
            efa, regs = "(%s)" % rd, (rd,)
        elif mode == 0x5:
            efa, regs = "0x%x" % ((ip + disp + 8) & U32), ()
        elif mode == 0x7:
            efa = ("(%s)[%s]" % (rd, rx) if scale == 0
                   else "(%s)[%s*%d]" % (rd, rx, 1 << scale))
            regs = (rd, rx)
        elif mode == 0xc:
            efa, regs = "0x%x" % disp, ()
        elif mode == 0xd:
            efa, regs = "0x%x(%s)" % (disp, rd), (rd,)
        elif mode == 0xe:
            efa = ("0x%x[%s]" % (disp, rx) if scale == 0
                   else "0x%x[%s*%d]" % (disp, rx, 1 << scale))
            regs = (rx,)
        elif mode == 0xf:
            efa = ("0x%x(%s)[%s]" % (disp, rd, rx) if scale == 0
                   else "0x%x(%s)[%s*%d]" % (disp, rd, rx, 1 << scale))
            regs = (rd, rx)
        else:
            return self._bad(ins)

        if cnt == 1:
            ins.text = "%-8s%s" % (name, efa)
            ins.reads = regs
            self._note_indirect(ins, name)
        elif cnt == 2:
            ins.text = "%-8s%s,%s" % (name, efa, rs)
            ins.reads = regs
            ins.writes = (rs,)
        elif cnt == -2:
            ins.text = "%-8s%s,%s" % (name, rs, efa)
            ins.reads = (rs,) + regs
        else:
            return self._bad(ins)

    # -- REG -------------------------------------------------------------
    def _reg(self, ins, raw):
        key = ((raw >> 20) & 0xff0) | ((raw >> 7) & 0xf)
        ent = _MNEM_REG_INDEX.get(key)
        if ent is None:
            return self._bad(ins)
        name, flags = ent

        srcdst = (raw >> 19) & 0x1f
        src2 = (raw >> 14) & 0x1f
        m3 = (raw >> 13) & 1
        m2 = (raw >> 12) & 1
        m1 = (raw >> 11) & 1
        s2 = (raw >> 6) & 1
        s1 = (raw >> 5) & 1
        src1 = raw & 0x1f

        sm1 = (s1 << 1) | m1
        sm2 = (s2 << 1) | m2
        if sm1 == 3 or sm2 == 3:
            return self._bad(ins)

        op1 = str(src1) if sm1 == 1 else "sf%d" % src1 if sm1 == 2 else REGNAMES[src1]
        op2 = str(src2) if sm2 == 1 else "sf%d" % src2 if sm2 == 2 else REGNAMES[src2]
        op3 = "sf%d" % srcdst if m3 else REGNAMES[srcdst]

        if flags == 0:
            ins.text = "%-8s" % name
        elif flags == 1:
            ins.text = "%-8s%s" % (name, op1)
            ins.reads = (op1,)
        elif flags == -1:
            ins.text = "%-8s%s" % (name, op3)
            ins.writes = (op3,)
        elif flags == 2:
            ins.text = "%-8s%s,%s" % (name, op1, op2)
            ins.reads = (op1, op2)
        elif flags == -2:
            ins.text = "%-8s%s,%s" % (name, op1, op3)
            ins.reads = (op1,)
            ins.writes = (op3,)
        elif flags in (3, 33):
            if flags == 33:
                # read-modify-write form: the third operand may not be a
                # special function register
                if m3:
                    return self._bad(ins)
                op3 = REGNAMES[srcdst]
            else:
                # "the 3rd of which is NOT a destination": with m3 set the
                # reference decoder prints it as a plain decimal literal
                op3 = str(srcdst) if m3 else REGNAMES[srcdst]
            ins.text = "%-8s%s,%s,%s" % (name, op1, op2, op3)
            ins.reads = (op1, op2)
            if flags == 33:
                ins.writes = (op3,)
        elif flags == -3:
            ins.text = "%-8s%s,%s,%s" % (name, op1, op2, op3)
            ins.reads = (op1, op2)
            ins.writes = (op3,)
        elif flags == 10:
            ins.text = "%-8s%s" % (name, FPRNAMES[src1] if m1 else REGNAMES[src1])
        elif flags == 20:
            ins.text = "%-8s%s,%s" % (name,
                                      FPRNAMES[src1] if m1 else REGNAMES[src1],
                                      FPRNAMES[src2] if m2 else REGNAMES[src2])
        elif flags == -20:
            ins.text = "%-8s%s,%s" % (name,
                                      FPRNAMES[src1] if m1 else REGNAMES[src1],
                                      FPRNAMES[srcdst] if m3 else REGNAMES[srcdst])
        elif flags == -30:
            ins.text = "%-8s%s,%s,%s" % (name,
                                         FPRNAMES[src1] if m1 else REGNAMES[src1],
                                         FPRNAMES[src2] if m2 else REGNAMES[src2],
                                         FPRNAMES[srcdst] if m3 else REGNAMES[srcdst])
        else:
            return self._bad(ins)

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _note_indirect(ins, name):
        if name in ("bx", "callx"):
            ins.is_branch = True
            ins.is_indirect = True
            if name == "callx":
                ins.is_call = True

    @staticmethod
    def _bad(ins):
        ins.text = "? %08x" % ins.raw
        ins.valid = False
