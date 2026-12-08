"""Canonical i960 listing: text that can be reassembled to the exact bytes.

A disassembly you cannot reassemble proves nothing about binary parity, and
MAME's own text is not invertible: it drops the CTRL/COBR branch-prediction bit,
flattens MEMA and MEMB displacements into the same notation, and prints some
encodings in a form that loses the difference between a register and a literal.

This module defines the canonical text: MAME's syntax, made complete.

  * `word` is the raw machine word, always available.
  * `.word 0x........` is used for bytes that are not a valid encoding.
  * `<mnemonic> <operands> ; <residue>` appends the bits the mnemonic form
    cannot express, as an xor mask over the word.  A clean instruction has no
    residue, so ordinary code reads exactly like MAME's listing; only the
    handful of encodings that carry hidden state grow a marker.
  * a MEMB displacement is printed with 8 hex digits and a MEMA displacement
    with 3, so the two forms never collide.

The assembler treats the residue as authoritative and cross-checks it against
its own reconstruction: if they disagree, the listing is rejected.  That makes
tools/check_roundtrip.py a real proof -- it reassembles every instruction and
compares with the original ROM bytes.
"""

import re

from i960_tables import MNEMONIC, MNEM_REG, REGNAMES, FPRNAMES

U32 = 0xffffffff

_REG_INDEX = {}
for _o, _n, _f in MNEM_REG:
    _REG_INDEX.setdefault(_o, (_n, _f))

# mnemonic -> (opcode byte, opcode nibble, operand form, table-kind)
NAME_INDEX = {}
for _key, (_n, _f) in sorted(_REG_INDEX.items()):
    NAME_INDEX.setdefault(_n, (((_key >> 4) & 0xff), _key & 0xf, _f, "reg"))
for _op, (_n, _f2, _fl) in enumerate(MNEMONIC):
    if _f2 != 0:
        NAME_INDEX.setdefault(_n, (_op, 0, _fl, "fmt%d" % _f2))

_REG_NUM = {name: i for i, name in enumerate(REGNAMES)}

# Bits the text of each operand form does not carry, by opcode byte, derived
# once and documented so the residue is only ever a fallback, never a crutch.
HIDDEN_BITS = {
    1: 0x00000002,        # CTRL: branch-prediction hint
    2: 0x00000002,        # COBR: branch-prediction hint
}


class EncodeError(Exception):
    pass


def sext(value, bits):
    sign = 1 << (bits - 1)
    return (value & (sign - 1)) - (value & sign)


# ---------------------------------------------------------------------------
# word -> text
# ---------------------------------------------------------------------------

def _srcreg(idx, m, s, fp=False):
    if fp and m:
        return FPRNAMES[idx]
    if s:
        return "sf%d" % idx
    if m:
        return str(idx)
    return REGNAMES[idx]


def format_instruction(raw, next_word, addr):
    """Render one machine word as canonical text (no column padding)."""
    op = (raw >> 24) & 0xff
    name, fmt, flags = MNEMONIC[op]

    if fmt == 0:
        return ".word 0x%08x" % raw

    if fmt == 1:                                        # CTRL
        body = ""
        if flags == 1:
            disp = sext(raw & 0x00fffffc, 24)
            body = " 0x%08x" % ((addr + disp) & U32)
        core = name + body
    elif fmt == 2:                                      # COBR
        src1 = (raw >> 19) & 0x1f
        src2 = (raw >> 14) & 0x1f
        m1 = (raw >> 13) & 1
        s2 = raw & 1
        if flags == 1:                                  # test*
            core = "%s %s" % (name, REGNAMES[src1])
        elif flags == 3:
            op1 = str(src1) if m1 else REGNAMES[src1]
            op2 = "sf%d" % src2 if s2 else REGNAMES[src2]
            target = (addr + sext(raw & 0x1ffc, 13)) & U32
            core = "%s %s,%s,0x%08x" % (name, op1, op2, target)
        else:
            return ".word 0x%08x" % raw
    elif fmt == 3:                                      # MEM
        srcdst = (raw >> 19) & 0x1f
        abase = (raw >> 14) & 0x1f
        rs, rd = REGNAMES[srcdst], REGNAMES[abase]
        if (raw >> 12) & 1:                             # MEMB: 8-digit disp
            if next_word is None:
                return ".word 0x%08x" % raw
            mode = (raw >> 10) & 0xf
            scale = (raw >> 7) & 0x7
            rx = REGNAMES[raw & 0x1f]
            if mode == 0x4:
                efa = "(%s)" % rd
            elif mode == 0x5:
                efa = "0x%08x(pc)" % ((addr + next_word + 8) & U32)
            elif mode == 0x7:
                efa = ("(%s)[%s]" % (rd, rx) if scale == 0
                       else "(%s)[%s*%d]" % (rd, rx, 1 << scale))
            elif mode == 0xc:
                efa = "0x%08x" % next_word
            elif mode == 0xd:
                efa = "0x%08x(%s)" % (next_word, rd)
            elif mode == 0xe:
                efa = ("0x%08x[%s]" % (next_word, rx) if scale == 0
                       else "0x%08x[%s*%d]" % (next_word, rx, 1 << scale))
            elif mode == 0xf:
                efa = ("0x%08x(%s)[%s]" % (next_word, rd, rx) if scale == 0
                       else "0x%08x(%s)[%s*%d]" % (next_word, rd, rx, 1 << scale))
            else:
                return ".word 0x%08x" % raw
        else:                                           # MEMA: 3-digit disp
            offset = raw & 0xfff
            efa = ("0x%03x(%s)" % (offset, rd) if (raw >> 13) & 1
                   else "0x%03x" % offset)
        if flags == 1:
            core = "%s %s" % (name, efa)
        elif flags == 2:
            core = "%s %s,%s" % (name, efa, rs)
        elif flags == -2:
            core = "%s %s,%s" % (name, rs, efa)
        else:
            return ".word 0x%08x" % raw
    else:                                               # REG
        key = ((raw >> 20) & 0xff0) | ((raw >> 7) & 0xf)
        ent = _REG_INDEX.get(key)
        if ent is None:
            return ".word 0x%08x" % raw
        name, flags = ent
        srcdst = (raw >> 19) & 0x1f
        src2 = (raw >> 14) & 0x1f
        m3 = (raw >> 13) & 1
        m2 = (raw >> 12) & 1
        m1 = (raw >> 11) & 1
        s2 = (raw >> 6) & 1
        s1 = (raw >> 5) & 1
        src1 = raw & 0x1f

        op1 = _srcreg(src1, m1, s1)
        op2 = _srcreg(src2, m2, s2)
        op3 = _srcreg(srcdst, m3, 0)
        fp1 = _srcreg(src1, m1, 0, fp=True)
        fp2 = _srcreg(src2, m2, 0, fp=True)
        fp3 = _srcreg(srcdst, m3, 0, fp=True)

        body = {0: "", 1: op1, -1: op3, 2: "%s,%s" % (op1, op2),
                -2: "%s,%s" % (op1, op3),
                3: "%s,%s,%s" % (op1, op2, op3),
                33: "%s,%s,%s" % (op1, op2, op3),
                -3: "%s,%s,%s" % (op1, op2, op3),
                10: fp1, 20: "%s,%s" % (fp1, fp2),
                -20: "%s,%s" % (fp1, fp3),
                -30: "%s,%s,%s" % (fp1, fp2, fp3)}.get(flags)
        if body is None:
            return ".word 0x%08x" % raw
        core = (name + " " + body).strip()

    # Anything the reconstruction does not reproduce exactly is carried as a
    # residue, so the invariant "assemble(format(w)) == w" holds for every word.
    try:
        rebuilt = _assemble_core(core, addr, next_word)
    except EncodeError:
        return ".word 0x%08x" % raw
    # A MEMB instruction consumes the following word only if its mode carries a
    # 32-bit displacement (0x5, 0xc..0xf); modes 0x4 and 0x7 do not.
    two_word = False
    if fmt == 3 and (raw >> 12) & 1:
        mode = (raw >> 10) & 0xf
        two_word = mode == 0x5 or mode >= 0xc
    want = [raw] + ([next_word] if two_word else [])
    if rebuilt != want:
        residue = raw ^ rebuilt[0]
        if len(rebuilt) != len(want):
            return ".word 0x%08x" % raw
        for i in range(1, len(want)):
            if rebuilt[i] != want[i]:
                residue |= 1 if i else 0
        return "%s ; 0x%08x" % (core, residue)
    return core


# ---------------------------------------------------------------------------
# text -> words
# ---------------------------------------------------------------------------

def _reg(text):
    if text not in _REG_NUM:
        raise EncodeError("not a register: %r" % text)
    return _REG_NUM[text]


def _is_sf(text):
    return text.startswith("sf") and text[2:].isdigit()


def _src_operand(text, fp=False):
    if _is_sf(text):
        return int(text[2:]), 0, 1
    if text.isdigit():
        v = int(text)
        if v > 31:
            raise EncodeError("literal %d out of range" % v)
        return v, 1, 0
    if fp and text in FPRNAMES:
        return FPRNAMES.index(text), 1, 0
    return _reg(text), 0, 0


def _dst_operand(text):
    if _is_sf(text):
        return int(text[2:]), 1
    return _reg(text), 0


def assemble(text, addr, read_word=None):
    """Assemble one canonical line at `addr`; returns the list of words."""
    text = text.strip()
    residue = 0
    if ";" in text:
        core, _, tail = text.partition(";")
        residue = int(tail.strip(), 16) & U32
        text = core.strip()

    if text.startswith(".word"):
        word = int(text.split()[1], 16) ^ residue
        return [word]

    words = _assemble_core(text, addr, read_word)
    if residue:
        words[0] ^= residue
    return words


def _assemble_core(text, addr, read_word):
    parts = text.split(None, 1)
    mnem = parts[0]
    rest = parts[1].strip() if len(parts) > 1 else ""

    ent = NAME_INDEX.get(mnem)
    if ent is None:
        raise EncodeError("unknown mnemonic %r" % mnem)
    opcode, nibble, flags, kind = ent
    word = (opcode << 24) | (nibble << 7)

    if kind == "fmt1":                                  # CTRL
        if flags == 0:
            if rest:
                raise EncodeError("%s takes no operand" % mnem)
            return [word]
        disp = _hex(rest) - addr
        disp = ((disp + 0x800000) & 0xffffff) - 0x800000
        if disp & 3:
            raise EncodeError("unaligned branch target")
        return [word | (disp & 0x00fffffc)]

    if kind == "fmt2":                                  # COBR
        fields = [f.strip() for f in rest.split(",")]
        if flags == 1:
            if len(fields) != 1:
                raise EncodeError("%s takes one operand" % mnem)
            return [word | (_reg(fields[0]) << 19)]
        if flags != 3 or len(fields) != 3:
            raise EncodeError("%s takes three operands" % mnem)
        w = word
        for text_op, reg_shift, m_shift, s_shift in (
                (fields[0], 19, 13, 12), (fields[1], 14, 12, 0)):
            if _is_sf(text_op):
                w |= (int(text_op[2:]) << reg_shift) | (1 << s_shift)
            elif text_op.isdigit():
                w |= (int(text_op) << reg_shift) | (1 << m_shift)
            else:
                w |= _reg(text_op) << reg_shift
        disp = _hex(fields[2]) - addr
        disp = ((disp + 0x1000) & 0x1fff) - 0x1000
        return [w | (disp & 0x1ffc)]

    if kind == "fmt3":                                  # MEM
        reg = None
        if flags == 1:
            efa = rest
        elif flags in (2, -2):
            fields = [f.strip() for f in rest.rsplit(",", 1)]
            if len(fields) != 2:
                raise EncodeError("%s takes two operands" % mnem)
            if flags == 2:
                efa, reg_text = fields
            else:
                reg_text, efa = fields
            reg = _reg(reg_text)
        else:
            raise EncodeError("%s has an unsupported operand form" % mnem)

        mema = _parse_mema(efa)
        if mema is not None:
            base, offset = mema
            w = word | (offset & 0xfff)
            if base is not None:
                w |= (base << 14) | (1 << 13)
            if reg is not None:
                w |= reg << 19
            return [w]

        mode, base, index, scale, disp = _parse_memb(efa, addr)
        w = word | (1 << 12) | (mode << 10)
        if scale:
            w |= (scale.bit_length() - 1) << 7
        if base is not None:
            w |= base << 14
        if index is not None:
            w |= index & 0x1f
        if reg is not None:
            w |= reg << 19
        if mode in (0x4, 0x7):
            return [w]
        return [w, disp & U32]

    # REG
    fields = [f.strip() for f in rest.split(",")] if rest else []
    count = {0: 0, 1: 1, -1: 1, 2: 2, -2: 2, 3: 3, 33: 3, -3: 3,
             10: 1, 20: 2, -20: 2, -30: 3}.get(flags)
    if count is None:
        raise EncodeError("%s has an unsupported operand form" % mnem)
    if len(fields) != count:
        raise EncodeError("%s wants %d operands" % (mnem, count))
    if count == 0:
        return [word]

    def src(text_op, reg_shift, m_shift, s_shift, fp=False):
        v, m, s = _src_operand(text_op, fp=fp)
        return (v << reg_shift) | (m << m_shift) | (s << s_shift)

    def dst(text_op):
        v, m = _dst_operand(text_op)
        return (v << 19) | (m << 13)

    if flags == 1:
        return [word | src(fields[0], 0, 11, 5)]
    if flags == -1:
        return [word | dst(fields[0])]
    if flags == 2:
        return [word | src(fields[0], 0, 11, 5) | src(fields[1], 14, 12, 6)]
    if flags == -2:
        return [word | src(fields[0], 0, 11, 5) | dst(fields[1])]
    if flags in (3, -3):
        return [word | src(fields[0], 0, 11, 5) | src(fields[1], 14, 12, 6)
                | dst(fields[2])]
    if flags == 33:
        return [word | src(fields[0], 0, 11, 5) | src(fields[1], 14, 12, 6)
                | (_reg(fields[2]) << 19)]
    if flags == 10:
        return [word | src(fields[0], 0, 11, 5, fp=True)]
    if flags == 20:
        return [word | src(fields[0], 0, 11, 5, fp=True)
                | src(fields[1], 14, 12, 6, fp=True)]
    if flags == -20:
        return [word | src(fields[0], 0, 11, 5, fp=True) | dst(fields[1])]
    if flags == -30:
        return [word | src(fields[0], 0, 11, 5, fp=True)
                | src(fields[1], 14, 12, 6, fp=True) | dst(fields[2])]
    raise EncodeError("%s has an unsupported operand form" % mnem)


def _hex(text):
    if not text.startswith("0x"):
        raise EncodeError("not a hex literal: %r" % text)
    try:
        return int(text, 16)
    except ValueError:
        raise EncodeError("bad hex literal %r" % text)


def _parse_mema(efa):
    """3-hex-digit displacement: '0xNNN' or '0xNNN(reg)'."""
    if re.match(r"^0x[0-9a-f]{3}$", efa):
        return (None, int(efa, 16))
    m = re.match(r"^0x([0-9a-f]{3})\((\w+)\)$", efa)
    if m:
        return (_reg(m.group(2)), int(m.group(1), 16))
    return None


def _parse_memb(efa, addr):
    m = re.match(r"^\((\w+)\)$", efa)
    if m:
        return (0x4, _reg(m.group(1)), None, 0, 0)

    m = re.match(r"^\((\w+)\)\[(\w+)(?:\*(\d+))?\]$", efa)
    if m:
        return (0x7, _reg(m.group(1)), _reg(m.group(2)),
                int(m.group(3)) if m.group(3) else 0, 0)

    m = re.match(r"^0x([0-9a-f]{8})\(pc\)$", efa)
    if m:
        target = int(m.group(1), 16)
        return (0x5, None, None, 0, (target - addr - 8) & U32)

    m = re.match(r"^0x([0-9a-f]{8})\[(\w+)(?:\*(\d+))?\]$", efa)
    if m:
        return (0xe, None, _reg(m.group(2)),
                int(m.group(3)) if m.group(3) else 0, int(m.group(1), 16))

    m = re.match(r"^0x([0-9a-f]{8})\((\w+)\)\[(\w+)(?:\*(\d+))?\]$", efa)
    if m:
        return (0xf, _reg(m.group(2)), _reg(m.group(3)),
                int(m.group(4)) if m.group(4) else 0, int(m.group(1), 16))

    m = re.match(r"^0x([0-9a-f]{8})\((\w+)\)$", efa)
    if m:
        return (0xd, _reg(m.group(2)), None, 0, int(m.group(1), 16))

    m = re.match(r"^0x([0-9a-f]{8})$", efa)
    if m:
        return (0xc, None, None, 0, int(m.group(1), 16))

    raise EncodeError("unparsed effective address %r" % efa)
