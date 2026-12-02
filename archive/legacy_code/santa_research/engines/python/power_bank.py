"""
Baseline Power Bank Solver for Santa 2026.
Constructs binary powers up to 30 bits and synthesizes targets directly.
"""

from typing import List, Dict, Any


class SafePowerBankSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit

    def solve(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        unmet = [t for t in sorted(set(targets)) if t not in starting_values]
        if not unmet:
            return []

        program = []
        reg_map = {val: i for i, val in enumerate(starting_values)}

        reg_one = len(starting_values)
        if 1 not in reg_map:
            program.append(["/", 0, 0, reg_one])
            reg_map[1] = reg_one

        power_regs = {0: reg_map[1]}
        cur = reg_map[1]
        for p in range(1, 31):
            dst = reg_one + p
            program.append(["+", cur, cur, dst])
            power_regs[p] = dst
            cur = dst
            reg_map[1 << p] = dst

        scratch_zero = 45
        scratch_temp = 46
        accum = 47
        program.append(["-", 0, 0, scratch_zero])

        def build_into(val: int):
            high = val >> 30
            low = val & ((1 << 30) - 1)

            first = True
            for bit in range(30):
                if (low >> bit) & 1:
                    src = power_regs[bit]
                    if first:
                        program.append(["+", src, scratch_zero, accum])
                        first = False
                    else:
                        program.append(["+", accum, src, accum])

            if high > 0:
                first_h = True
                for bit in range(30):
                    if (high >> bit) & 1:
                        src = power_regs[bit]
                        if first_h:
                            program.append(["+", src, scratch_zero, scratch_temp])
                            first_h = False
                        else:
                            program.append(["+", scratch_temp, src, scratch_temp])
                program.append(["*", scratch_temp, power_regs[30], scratch_temp])
                if first:
                    program.append(["+", scratch_temp, scratch_zero, accum])
                else:
                    program.append(["+", accum, scratch_temp, accum])

        for t in unmet:
            build_into(t)

        return program
