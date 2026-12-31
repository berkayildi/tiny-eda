"""Random RV32IM programs and a reference model that predicts their final memory."""

import random

MASK = 0xFFFFFFFF
MEM_WORDS = 16384
DATA_BASE = 0x8000
DATA_BYTES = 0x400
SIGNATURE = 0xC000
BASE_REG = 30
LOOP_REG = 29
EBREAK = 0x00100073

R_OPS = {
    "add": (0, 0), "sub": (0x20, 0), "sll": (0, 1), "slt": (0, 2), "sltu": (0, 3),
    "xor": (0, 4), "srl": (0, 5), "sra": (0x20, 5), "or": (0, 6), "and": (0, 7),
    "mul": (1, 0), "mulh": (1, 1), "mulhsu": (1, 2), "mulhu": (1, 3),
    "div": (1, 4), "divu": (1, 5), "rem": (1, 6), "remu": (1, 7),
}
I_OPS = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
SHIFT_OPS = {"slli": (0, 1), "srli": (0, 5), "srai": (0x20, 5)}
LOADS = {"lb": (0, 1), "lh": (1, 2), "lw": (2, 4), "lbu": (4, 1), "lhu": (5, 2)}
STORES = {"sb": (0, 1), "sh": (1, 2), "sw": (2, 4)}
BRANCHES = {"beq": 0, "bne": 1, "blt": 4, "bge": 5, "bltu": 6, "bgeu": 7}

# Every instruction, plus both outcomes of each branch
COVERAGE_POINTS = sorted(
    [*R_OPS, *I_OPS, *SHIFT_OPS, *LOADS, *STORES, "lui", "auipc", "jal", "jalr"]
    + [f"{b}:{o}" for b in BRANCHES for o in ("taken", "not-taken")]
    + ["div:by-zero", "div:overflow"]
)


def signed(value):
    """Read a 32-bit value as two's complement."""
    return value - (1 << 32) if value & 0x80000000 else value


def enc_r(op, rd, rs1, rs2):
    f7, f3 = R_OPS[op]
    return f7 << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | rd << 7 | 0x33


def enc_i(imm, rs1, f3, rd, opcode):
    return (imm & 0xFFF) << 20 | rs1 << 15 | f3 << 12 | rd << 7 | opcode


def enc_s(imm, rs1, rs2, f3):
    imm &= 0xFFF
    return (imm >> 5) << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | (imm & 31) << 7 | 0x23


def enc_b(imm, rs1, rs2, f3):
    imm &= 0x1FFF
    return (
        (imm >> 12) << 31 | (imm >> 5 & 0x3F) << 25 | rs2 << 20 | rs1 << 15
        | f3 << 12 | (imm >> 1 & 0xF) << 8 | (imm >> 11 & 1) << 7 | 0x63
    )


def enc_u(imm20, rd, opcode):
    return (imm20 & 0xFFFFF) << 12 | rd << 7 | opcode


def enc_j(imm, rd):
    imm &= 0x1FFFFF
    return (
        (imm >> 20) << 31 | (imm >> 1 & 0x3FF) << 21 | (imm >> 11 & 1) << 20
        | (imm >> 12 & 0xFF) << 12 | rd << 7 | 0x6F
    )


def load_constant(rd, value):
    """Encode lui and addi so that rd holds the value."""
    low = value & 0xFFF
    high = (value + 0x800) >> 12
    return [enc_u(high, rd, 0x37), enc_i(low, rd, 0, rd, 0x13)]


class Generator:
    """Builds one random program that always ends."""

    CORNERS = (0, 1, 2, MASK, 0x80000000, 0x7FFFFFFF, 0x0000FFFF, 0xFFFF0000)

    def __init__(self, seed, length):
        self.rng = random.Random(seed)
        self.length = length

    def value(self):
        return self.rng.choice(self.CORNERS) if self.rng.random() < 0.3 else self.rng.getrandbits(32)

    def dest(self):
        return self.rng.randrange(0, 29)

    def source(self):
        return self.rng.randrange(0, 31)

    def simple(self):
        """One instruction with no control flow."""
        rng = self.rng
        kind = rng.choices(("r", "i", "shift", "load", "store", "upper"), (40, 20, 10, 12, 12, 6))[0]
        if kind == "r":
            return [enc_r(rng.choice(list(R_OPS)), self.dest(), self.source(), self.source())]
        if kind == "i":
            return [enc_i(rng.getrandbits(12), self.source(), rng.choice(list(I_OPS.values())), self.dest(), 0x13)]
        if kind == "shift":
            f7, f3 = rng.choice(list(SHIFT_OPS.values()))
            return [enc_i(f7 << 5 | rng.randrange(32), self.source(), f3, self.dest(), 0x13)]
        if kind == "upper":
            return [enc_u(rng.getrandbits(20), self.dest(), rng.choice((0x37, 0x17)))]
        f3, size = rng.choice(list((LOADS if kind == "load" else STORES).values()))
        offset = rng.randrange(0, DATA_BYTES, size)
        if kind == "load":
            return [enc_i(offset, BASE_REG, f3, self.dest(), 0x03)]
        return [enc_s(offset, BASE_REG, self.source(), f3)]

    def block(self):
        """A straight, skipped, called or repeated group of instructions."""
        rng = self.rng
        body = [w for _ in range(rng.randrange(1, 5)) for w in self.simple()]
        kind = rng.choices(("plain", "branch", "jal", "jalr", "loop", "divide"), (50, 22, 6, 6, 10, 6))[0]
        skip = 4 * (len(body) + 1)
        if kind == "branch":
            rs1 = self.source()
            rs2 = rs1 if rng.random() < 0.15 else self.source()
            return [enc_b(skip, rs1, rs2, rng.choice(list(BRANCHES.values()))), *body]
        if kind == "jal":
            return [enc_j(skip, self.dest()), *body]
        if kind == "jalr":
            # auipc gives the address, so the target does not depend on the code position
            return [enc_u(0, 28, 0x17), enc_i(skip + 4, 28, 0, self.dest(), 0x67), *body]
        if kind == "loop":
            return [
                enc_i(rng.randrange(2, 6), 0, 0, LOOP_REG, 0x13),
                *body,
                enc_i(-1, LOOP_REG, 0, LOOP_REG, 0x13),
                enc_b(-skip, LOOP_REG, 0, BRANCHES["bne"]),
            ]
        if kind == "divide":
            dividend, divisor = rng.choice(((0x80000000, MASK), (self.value(), 0)))
            op = rng.choice(("div", "divu", "rem", "remu"))
            return [*load_constant(26, dividend), *load_constant(27, divisor), enc_r(op, self.dest(), 26, 27)]
        return body

    def program(self):
        words = [w for reg in range(1, 30) for w in load_constant(reg, self.value())]
        words += load_constant(BASE_REG, DATA_BASE)
        end = len(words) + self.length
        while len(words) < end:
            words += self.block()
        # x31 is the address of the register dump
        words += load_constant(31, SIGNATURE)
        words += [enc_s(4 * reg, 31, reg, 2) for reg in range(31)]
        words.append(EBREAK)
        return words

    def memory(self):
        mem = self.program()
        if 4 * len(mem) > DATA_BASE:
            raise ValueError("the program is too long")
        mem += [0] * (MEM_WORDS - len(mem))
        for i in range(DATA_BYTES // 4):
            mem[DATA_BASE // 4 + i] = self.rng.getrandbits(32)
        return mem


def alu(op, a, b):
    """Result of a register instruction, from the ISA manual."""
    sa, sb = signed(a), signed(b)
    if op in ("div", "rem"):
        if b == 0:
            return MASK if op == "div" else a
        quotient = abs(sa) // abs(sb)
        if (sa < 0) != (sb < 0):
            quotient = -quotient
        return (quotient if op == "div" else sa - quotient * sb) & MASK
    return {
        "add": lambda: a + b, "sub": lambda: a - b, "xor": lambda: a ^ b,
        "or": lambda: a | b, "and": lambda: a & b,
        "sll": lambda: a << (b & 31), "srl": lambda: a >> (b & 31), "sra": lambda: sa >> (b & 31),
        "slt": lambda: int(sa < sb), "sltu": lambda: int(a < b),
        "mul": lambda: a * b, "mulh": lambda: sa * sb >> 32,
        "mulhsu": lambda: sa * b >> 32, "mulhu": lambda: a * b >> 32,
        "divu": lambda: a // b if b else MASK, "remu": lambda: a % b if b else a,
    }[op]() & MASK


R_NAMES = {v: k for k, v in R_OPS.items()}
I_NAMES = {v: k for k, v in I_OPS.items()}
SHIFT_NAMES = {v: k for k, v in SHIFT_OPS.items()}
LOAD_NAMES = {v[0]: k for k, v in LOADS.items()}
STORE_NAMES = {v[0]: k for k, v in STORES.items()}
BRANCH_NAMES = {v: k for k, v in BRANCHES.items()}


def execute(memory, max_steps=200000):
    """Run a program on the reference model. Returns the final memory and the coverage."""
    mem = list(memory)
    regs = [0] * 32
    covered = set()
    pc = 0
    for _ in range(max_steps):
        word = mem[pc >> 2]
        if word == EBREAK:
            return mem, covered
        opcode, rd, f3 = word & 0x7F, word >> 7 & 31, word >> 12 & 7
        a, b, f7 = regs[word >> 15 & 31], regs[word >> 20 & 31], word >> 25
        imm_i = signed(word) >> 20
        next_pc = pc + 4
        result = None
        if opcode == 0x33:
            name = R_NAMES[f7, f3]
            result = alu(name, a, b)
            if name == "div" and b == 0:
                covered.add("div:by-zero")
            if name == "div" and a == 0x80000000 and b == MASK:
                covered.add("div:overflow")
        elif opcode == 0x13:
            if f3 in (1, 5):
                name = SHIFT_NAMES[f7, f3]
                result = alu({"slli": "sll", "srli": "srl", "srai": "sra"}[name], a, word >> 20 & 31)
            else:
                name = I_NAMES[f3]
                result = alu("sltu" if name == "sltiu" else name[:-1], a, imm_i & MASK)
        elif opcode in (0x37, 0x17):
            name = "lui" if opcode == 0x37 else "auipc"
            result = (word & 0xFFFFF000) + (pc if name == "auipc" else 0) & MASK
        elif opcode == 0x03:
            name = LOAD_NAMES[f3]
            address = a + imm_i & MASK
            size = LOADS[name][1]
            result = mem[address >> 2] >> 8 * (address & 3) & (1 << 8 * size) - 1
            if name in ("lb", "lh") and result >> 8 * size - 1:
                result |= MASK << 8 * size & MASK
        elif opcode == 0x23:
            name = STORE_NAMES[f3]
            address = a + (signed(word) >> 25 << 5 | rd) & MASK
            mask = (1 << 8 * STORES[name][1]) - 1 << 8 * (address & 3)
            mem[address >> 2] = mem[address >> 2] & ~mask | b << 8 * (address & 3) & mask
        elif opcode == 0x63:
            name = BRANCH_NAMES[f3]
            taken = {
                "beq": a == b, "bne": a != b, "blt": signed(a) < signed(b),
                "bge": signed(a) >= signed(b), "bltu": a < b, "bgeu": a >= b,
            }[name]
            name += ":taken" if taken else ":not-taken"
            if taken:
                offset = (
                    signed(word) >> 31 << 12 | (word >> 7 & 1) << 11
                    | (word >> 25 & 0x3F) << 5 | (word >> 8 & 0xF) << 1
                )
                next_pc = pc + offset
        elif opcode == 0x6F:
            name = "jal"
            result = pc + 4
            next_pc = pc + (
                signed(word) >> 31 << 20 | (word >> 12 & 0xFF) << 12
                | (word >> 20 & 1) << 11 | (word >> 21 & 0x3FF) << 1
            )
        elif opcode == 0x67:
            name = "jalr"
            result = pc + 4
            next_pc = a + imm_i & MASK & ~1
        else:
            raise ValueError(f"unknown instruction {word:08x} at {pc:x}")
        covered.add(name)
        if result is not None and rd:
            regs[rd] = result
        pc = next_pc
    raise RuntimeError("the program does not end")
