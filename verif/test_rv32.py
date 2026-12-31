"""Tests of the reference model against values from the RISC-V manual."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rv32  # noqa: E402

MIN = 0x80000000


def run(words):
    """Run code that ends with the register dump and return the registers."""
    code = [*words, *rv32.load_constant(31, rv32.SIGNATURE)]
    code += [rv32.enc_s(4 * r, 31, r, 2) for r in range(31)] + [rv32.EBREAK]
    mem, _ = rv32.execute(code + [0] * (rv32.MEM_WORDS - len(code)))
    return mem[rv32.SIGNATURE // 4 : rv32.SIGNATURE // 4 + 31]


class ModelTest(unittest.TestCase):
    def test_known_encodings(self):
        self.assertEqual(rv32.enc_i(1, 0, 0, 1, 0x13), 0x00100093)  # addi x1, x0, 1
        self.assertEqual(rv32.enc_r("add", 3, 1, 2), 0x002081B3)  # add x3, x1, x2
        self.assertEqual(rv32.enc_r("sub", 3, 1, 2), 0x402081B3)
        self.assertEqual(rv32.enc_s(8, 2, 5, 2), 0x00512423)  # sw x5, 8(x2)
        self.assertEqual(rv32.enc_b(-4, 1, 0, 1), 0xFE009EE3)  # bnez x1, .-4
        self.assertEqual(rv32.enc_j(8, 1), 0x008000EF)  # jal x1, .+8

    def test_division_corner_cases(self):
        self.assertEqual(rv32.alu("div", 7, 0), rv32.MASK)
        self.assertEqual(rv32.alu("rem", 7, 0), 7)
        self.assertEqual(rv32.alu("div", MIN, rv32.MASK), MIN)
        self.assertEqual(rv32.alu("rem", MIN, rv32.MASK), 0)
        self.assertEqual(rv32.alu("div", -7 & rv32.MASK, 2), -3 & rv32.MASK)
        self.assertEqual(rv32.alu("rem", -7 & rv32.MASK, 2), -1 & rv32.MASK)

    def test_high_multiply_signs(self):
        self.assertEqual(rv32.alu("mulh", rv32.MASK, rv32.MASK), 0)
        self.assertEqual(rv32.alu("mulhu", rv32.MASK, rv32.MASK), 0xFFFFFFFE)
        self.assertEqual(rv32.alu("mulhsu", rv32.MASK, rv32.MASK), rv32.MASK)

    def test_constants_and_x0(self):
        for value in (0, 1, 0x7FF, 0x800, 0xFFF, MIN, rv32.MASK, 0x12345FFF):
            self.assertEqual(run(rv32.load_constant(5, value))[5], value)
        self.assertEqual(run(rv32.load_constant(0, 99))[0], 0)

    def test_loop_runs_the_requested_times(self):
        code = [
            rv32.enc_i(5, 0, 0, 29, 0x13),
            rv32.enc_i(3, 1, 0, 1, 0x13),
            rv32.enc_i(-1, 29, 0, 29, 0x13),
            rv32.enc_b(-8, 29, 0, rv32.BRANCHES["bne"]),
        ]
        self.assertEqual(run(code)[1], 15)

    def test_signed_and_unsigned_loads(self):
        code = rv32.load_constant(2, rv32.DATA_BASE) + rv32.load_constant(3, 0x80FF)
        code += [rv32.enc_s(4, 2, 3, 2)]
        code += [rv32.enc_i(4, 2, f3, rd, 0x03) for rd, f3 in ((4, 0), (5, 4), (6, 1), (7, 5))]
        regs = run(code)
        self.assertEqual(regs[4:8], [rv32.MASK, 0xFF, 0xFFFF80FF, 0x80FF])

    def test_generator_is_repeatable_and_ends(self):
        first = rv32.Generator(7, 500).memory()
        self.assertEqual(first, rv32.Generator(7, 500).memory())
        self.assertNotEqual(first, rv32.Generator(8, 500).memory())
        rv32.execute(first)

    def test_random_programs_reach_every_coverage_point(self):
        covered = set()
        for seed in range(20):
            covered |= rv32.execute(rv32.Generator(seed, 2000).memory())[1]
        self.assertEqual(covered, set(rv32.COVERAGE_POINTS))


if __name__ == "__main__":
    unittest.main()
