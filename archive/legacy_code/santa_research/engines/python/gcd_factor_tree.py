"""
GCD Factor Tree Solver for Santa 2026.
Synthesizes high-centrality shared GCD factors once and constructs child targets in 1-2 ops.
"""

import math
from collections import defaultdict
from typing import List, Tuple, Dict, Set, Optional, Any


class GCDFactorTreeSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit

    def solve(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        unmet = [t for t in sorted(set(targets)) if t not in starting_values]
        if not unmet:
            return []

        gcd_counts = defaultdict(set)
        for i in range(len(unmet)):
            for j in range(i + 1, len(unmet)):
                g = math.gcd(unmet[i], unmet[j])
                if g > 1 and g != unmet[i] and g != unmet[j]:
                    gcd_counts[g].add(unmet[i])
                    gcd_counts[g].add(unmet[j])

        popular_factors = sorted(
            [g for g, t_set in gcd_counts.items() if len(t_set) >= 2],
            key=lambda g: (-len(gcd_counts[g]), g)
        )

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
            if dst >= 40 or (1 << p) > self.value_limit:
                break
            program.append(["+", cur, cur, dst])
            power_regs[p] = dst
            cur = dst
            reg_map[1 << p] = dst

        scratch1 = 45
        scratch2 = 46
        accum = 47
        program.append(["-", 0, 0, scratch1])

        def build_into(val: int, dst_reg: int):
            if val in reg_map:
                program.append(["+", reg_map[val], scratch1, dst_reg])
                return

            limb_size = 1 << 30
            high = val // limb_size
            low = val % limb_size

            first = True
            for bit in range(30):
                if (low >> bit) & 1:
                    src = power_regs.get(bit, power_regs[max(power_regs.keys())])
                    if first:
                        program.append(["+", src, scratch1, dst_reg])
                        first = False
                    else:
                        program.append(["+", dst_reg, src, dst_reg])

            if high > 0:
                first_h = True
                for bit in range(30):
                    if (high >> bit) & 1:
                        src = power_regs.get(bit, power_regs[max(power_regs.keys())])
                        if first_h:
                            program.append(["+", src, scratch1, scratch2])
                            first_h = False
                        else:
                            program.append(["+", scratch2, src, scratch2])
                p30 = power_regs.get(30, power_regs[max(power_regs.keys())])
                program.append(["*", scratch2, p30, scratch2])
                if first:
                    program.append(["+", scratch2, scratch1, dst_reg])
                else:
                    program.append(["+", dst_reg, scratch2, dst_reg])

        factor_regs = {}
        next_factor_reg = max(power_regs.values()) + 1
        for f in popular_factors[:3]:
            if next_factor_reg < 42:
                build_into(f, next_factor_reg)
                factor_regs[f] = next_factor_reg
                next_factor_reg += 1

        for t in unmet:
            factored = False
            for f, f_reg in factor_regs.items():
                if t % f == 0:
                    quotient = t // f
                    build_into(quotient, scratch2)
                    program.append(["*", scratch2, f_reg, accum])
                    factored = True
                    break

            if not factored:
                build_into(t, accum)

        return program
