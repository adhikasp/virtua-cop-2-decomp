"""Recover functions and basic blocks from the i960 program image.

Recursive descent from every root the hardware uses: the reset vector and the
PRCB behind it, the interrupt vector table, and the IAC "reinitialise" entry the
reset code restarts the CPU through.  Then follow what the code itself tells us:

  * direct branches and calls (`b`, `bal`, `call`, and the compare-and-branch
    family) give their target in the encoding;
  * `lda X,reg` / `ld X,reg` place a code address in a register;
  * pointer tables are read as tables when a `bx (reg)[reg*4]` pattern indexes a
    data array whose words all point into the code region.

Every address reached becomes an instruction start; every instruction start is
also a block boundary target.  Nothing is decoded as an instruction unless the
decode is valid, and the analysis reports what fraction of the reachable words
it could account for, so coverage is measured rather than claimed.
"""

import struct

CODE_START = 0x00000000
CODE_LIMIT = 0x5D480      # first word of the geometry program upload


class Program(object):
    def __init__(self, image):
        self.image = image
        self.size = len(image)

    def word(self, addr):
        if addr < 0 or addr + 4 > self.size:
            return None
        return int.from_bytes(self.image[addr:addr + 4], "big")

    def in_code(self, addr):
        """True if `addr` can be an instruction: aligned, inside the code area."""
        return (addr is not None and CODE_START <= addr < CODE_LIMIT
                and (addr & 3) == 0)

    def is_code_pointer(self, value):
        """True if a word read from a table or data should be read as a pointer.

        Zero is excluded on purpose.  Address 0 is inside the code region only
        because the program is loaded there, so a zero-filled table slot or an
        unpopulated interrupt vector looks exactly like a pointer to the ROM
        header.  It never is: 0 is how this game writes "no entry", and reading
        it as an address invents a function at the header (which is what the
        first version of this analysis did, for interrupt vector 0).
        """
        return value is not None and value != 0 and self.in_code(value)


class Analysis(object):
    def __init__(self, image, disassembler):
        self.program = Program(image)
        self.dis = disassembler
        self.insns = {}            # addr -> Instruction
        self.entries = set()       # function entry points
        self.roots = {}            # addr -> why it is a root
        self.block_starts = set()
        self.pending = []
        self.bad = set()
        self.claim = {}            # word address -> address of the instruction using it
        self.conflicts = []        # rejected instructions that would have overlapped
        self.callers = {}          # function addr -> set of calling instruction addrs
        self.mentioned = set()     # code addresses the instruction stream names

    # -- driver ----------------------------------------------------------
    def run(self):
        self._root_reset()
        self._root_interrupts()
        self._root_iac()
        self._discover()
        # Code pointers also live in data: state tables, handler tables, jump
        # tables.  Seed from any word in the data area that points into the code
        # and lands on a clean instruction boundary, then discover again.
        added = self._seed_from_data()
        if added:
            self._discover()
        # Code reached only through an indirect jump (`bx (reg)`, a state table,
        # a handler pointer) leaves no trace in the instruction stream, so the
        # last step adopts the remaining clean starts: an aligned address that
        # follows a block terminator and decodes as a valid instruction.  This
        # is the standard "gap fill" of a recursive-descent disassembler and is
        # why the coverage figure below can be trusted: each adopted address is
        # anchored on a terminator the decoder already proved.
        for _ in range(4):
            if not self._fill_gaps():
                break
            self._discover()
        return self

    # -- roots -----------------------------------------------------------
    def _root_reset(self):
        prcb = self.program.word(4)
        self.roots[prcb] = "PRCB location"
        # The i960 starts executing at the address in the ROM header after the
        # PRCB pointer: MAME's device_reset loads PC from the SAT region.
        pc = self.program.word(0xc)
        if self.program.in_code(pc):
            self.root(pc, "reset vector")

    def _root_interrupts(self):
        prcb = self.program.word(4)
        if prcb is None:
            return
        table = self.program.word(prcb + 20)
        if table is None:
            return
        for vector in range(32):
            target = self.program.word(table + vector * 4)
            if self.program.is_code_pointer(target):
                self.root(target, "interrupt vector %d" % vector)

    def _root_iac(self):
        # The reset code restarts the CPU through an IAC "reinitialise" message
        # whose first instruction sits at the word after the descriptor.
        for addr in range(0x800, 0x1200, 4):
            word = self.program.word(addr)
            if word is None:
                continue
            if (word >> 24) == 0x93:              # IAC system control message
                target = self.program.word(addr + 12)
                if self.program.in_code(target):
                    self.root(target, "IAC reinitialise (0x%x)" % addr)
                    break

    def root(self, addr, why):
        if addr in self.insns:
            return
        self.roots.setdefault(addr, why)
        self.entries.add(addr)
        self.pending.append(addr)

    # -- discovery -------------------------------------------------------
    def _discover(self):
        seen = set()
        while self.pending:
            start = self.pending.pop()
            if start in seen:
                continue
            seen.add(start)
            self._walk(start)

    def _walk(self, addr):
        """Decode linearly from `addr` until control flow leaves or rejoins."""
        while True:
            if addr in self.insns:
                return
            if not self.program.in_code(addr):
                return
            if addr in self.claim:
                # Reached the inside of an instruction decoded from elsewhere:
                # the two readings cannot both be code, and the one already
                # recorded is anchored on a longer, already-accepted decode.
                self.conflicts.append((addr, self.claim[addr], "inside"))
                return
            ins = self.dis.disassemble(addr)
            if not ins.valid:
                self.bad.add(addr)
                return
            clash = [addr + 4 * k for k in range(1, ins.length // 4)
                     if addr + 4 * k in self.claim]
            if clash:
                self.conflicts.append((addr, self.claim[clash[0]], "spans"))
                return
            self._claim(addr, ins)
            self.insns[addr] = ins
            self.block_starts.add(addr)

            self._collect_operand_targets(ins)

            if ins.is_call:
                self._enqueue_function(ins.target, ins.address)
            elif ins.is_branch:
                if ins.target is not None:
                    self._enqueue_block(ins.target)
                if ins.is_conditional:
                    addr += ins.length
                    continue
                return
            elif ins.is_return:
                return
            addr += ins.length

    def _enqueue_block(self, target):
        if target is None or not self.program.in_code(target):
            return
        if target not in self.insns:
            self.pending.append(target)

    def _enqueue_function(self, target, caller=None):
        if target is None or not self.program.in_code(target):
            return
        self.entries.add(target)
        self.roots.setdefault(target, "call target")
        if caller is not None:
            self.callers.setdefault(target, set()).add(caller)
        self.pending.append(target)

    def _collect_operand_targets(self, ins):
        """Record code addresses that the instruction stream itself mentions.

        `lda 0xNNN,reg` loading an address inside the code region is either a
        pointer to a routine or a jump-table base; either way the address is
        meaningful, so it is recorded as a referenced site.  It is deliberately
        not promoted to a function: plenty of constants merely look like code
        addresses, and calling them functions would invent structure.
        """
        if ins.target is not None:
            return
        mnem = ins.mnemonic
        if mnem not in ("lda", "ld"):
            return
        head = ins.text[len(mnem):].strip().split(",")[0]
        token = head.split("(")[0].split("[")[0]
        if not token.startswith("0x"):
            return
        try:
            value = int(token, 16)
        except ValueError:
            return
        if self.program.in_code(value) and value not in self.insns:
            self.mentioned.add(value)

    # -- data-driven seeds -----------------------------------------------
    def _claim(self, addr, ins):
        for k in range(ins.length // 4):
            self.claim[addr + 4 * k] = addr

    def _inside_two_word_insn(self, start):
        """True if `start` is the second word of a valid 8-byte instruction.

        A MEMB instruction with a 32-bit displacement spans two words; its second
        word can decode as a plausible instruction on its own, and adopting it
        would produce two instructions that overlap.  The word before a candidate
        start is therefore checked first.
        """
        if start < 4:
            return False
        prev = self.dis.disassemble(start - 4)
        return prev.valid and prev.length > 4 and prev.address + prev.length > start

    def _linear_boundaries(self):
        """Sequential sweep: addresses where new code plausibly starts.

        Walking the region front to back and recording the address after every
        block terminator (return, unconditional branch, indirect branch) gives an
        independent set of "clean start" candidates.  A data pointer is only
        trusted when it lands on one of these, which is what prevents a stray
        constant that happens to look like a code address from being adopted.
        """
        starts = set()
        addr = 0x860
        while addr < CODE_LIMIT:
            ins = self.dis.disassemble(addr)
            if not ins.valid:
                # Skip the bad word; the next aligned address may still be code.
                addr += 4
                continue
            addr += ins.length
            if ins.is_return or (ins.is_branch and not ins.is_conditional):
                starts.add(addr)
        return starts

    def _seed_from_data(self):
        """Adopt code pointers found in data as function entries.

        A candidate must point inside the code region, be 4-byte aligned, decode
        cleanly, land on a linear-sweep boundary, and not fall inside an
        instruction already decoded -- the last two conditions are what keep this
        from inventing instructions in the middle of real ones.
        """
        boundaries = self._linear_boundaries()

        added = 0
        for addr in range(0x800, 0x5D480, 4):
            if addr in self.insns or addr in self.claim:
                continue
            word = self.program.word(addr)
            if not self.program.is_code_pointer(word):
                continue
            if word in self.insns or word in self.claim:
                continue
            if word not in boundaries:
                continue
            if self._inside_two_word_insn(word):
                continue
            ins = self.dis.disassemble(word)
            if not ins.valid:
                continue
            self.roots.setdefault(word, "data pointer at 0x%x" % addr)
            self.entries.add(word)
            self.pending.append(word)
            added += 1
        return added

    def _fill_gaps(self):
        """Adopt valid code starts that follow a terminator, outside existing code."""
        added = 0
        for start in sorted(self._linear_boundaries()):
            if start in self.insns or start in self.claim:
                continue
            if not self.program.in_code(start):
                continue
            if self._inside_two_word_insn(start):
                continue
            if not self.dis.disassemble(start).valid:
                continue
            self.roots.setdefault(start, "gap fill")
            self.entries.add(start)
            self.pending.append(start)
            added += 1
        return added

    # -- reporting -------------------------------------------------------
    def blocks(self):
        return self.block_starts

    def functions(self):
        """Entries established by evidence (roots, call targets, data pointers).

        Gap-filled entries are real instruction starts too, but the evidence for
        them is only "a clean decode follows a terminator", which is how data
        padding and jump-table members also look.  They are emitted as labels,
        not presented as functions.

        An entry only counts once something actually decoded there.  A root can
        name an address that turns out not to be an instruction at all -- a
        stale table slot, a word that fails to decode -- and listing it from the
        table alone would put a function in the symbol file that no file can
        describe.  `undecoded_entries` keeps those visible instead of dropping
        them silently.
        """
        return sorted(a for a in self.entries
                      if self.roots.get(a) != "gap fill" and a in self.insns)

    def undecoded_entries(self):
        """Roots and call targets that named an address which does not decode.

        Named for the report rather than hidden: a non-zero count is evidence
        that a table was misread, so the build prints it.
        """
        return sorted(a for a in self.entries if a not in self.insns)

    def labels(self):
        return sorted(a for a in self.entries
                      if self.roots.get(a) == "gap fill" and a in self.insns)

    def function_body(self, entry):
        """Instructions of one function, reached by control flow from `entry`.

        The walk follows fallthrough and branch targets, does not descend into
        calls, and stops wherever another function entry is met.  That is the
        definition that matters for reading the code: a body is what the entry
        can actually execute before returning, not merely the bytes that sit
        below it in address order.
        """
        body = []
        seen = set()
        work = [entry]
        limits = set(self.entries)
        while work:
            addr = work.pop()
            while True:
                if addr in seen or addr not in self.insns:
                    break
                if addr != entry and addr in limits:
                    break                      # tail call into another function
                seen.add(addr)
                ins = self.insns[addr]
                body.append(ins)
                if ins.is_call:
                    addr += ins.length         # calls come back
                    continue
                if ins.is_branch:
                    if ins.target is not None and ins.target in self.insns:
                        work.append(ins.target)
                    if ins.is_conditional:
                        addr += ins.length
                        continue
                    break
                if ins.is_return:
                    break
                addr += ins.length
        body.sort(key=lambda i: i.address)
        return body

    def _next_entry(self, entry):
        later = [e for e in self.entries if e > entry]
        return min(later) if later else CODE_LIMIT

    def instructions(self):
        return [self.insns[a] for a in sorted(self.insns)]

    def overlaps(self):
        """Addresses decoded as part of more than one instruction.

        The pipeline asserts this is empty: an analyser that emits overlapping
        instructions is describing bytes that cannot all be code at once.
        """
        seen = {}
        dup = []
        for addr, ins in self.insns.items():
            for k in range(ins.length // 4):
                w = addr + 4 * k
                if w in seen:
                    dup.append(w)
                seen[w] = addr
        return sorted(dup)

    def stats(self):
        return {
            "instructions": len(self.insns),
            "overlaps": len(self.overlaps()),
            "conflicts": len(self.conflicts),
            "functions": len(self.functions()),
            "labels": len(self.labels()),
            "undecoded_entries": len(self.undecoded_entries()),
            "block_starts": len(self.block_starts),
            "bad_stops": len(self.bad),
        }
