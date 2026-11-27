"""
Advanced Adaptive Power Bank Solver for Santa 2026.
Features adaptive power banks, 2-Opt permutation refinement, and target inter-register derivations.
"""

import math
from typing import List, Tuple, Dict, Set, Optional, Any


def get_naf_terms(n: int) -> List[Tuple[int, int]]:
    if n == 0:
        return []
    terms = []
    temp = n
    p = 0
    while temp > 0:
        if temp % 2 == 1:
            r = 2 - (temp % 4)
            terms.append((p, r))
            temp -= r
        temp //= 2
        p += 1
    return sorted(terms, key=lambda x: -x[0])


def get_binary_terms(n: int) -> List[Tuple[int, int]]:
    return [(p, 1) for p in range(n.bit_length() - 1, -1, -1) if (n >> p) & 1]


class AdvancedPowerBankSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.regs: Dict[int, int] = {}
        self.instructions: List[List[Any]] = []
        self.pow_to_reg: Dict[int, int] = {}
        self.const_to_reg: Dict[int, int] = {}
        self.pow_scratch = 47
        self.delta_scratch = 46
        self.split_scratch = 45
        self.target_regs: List[int] = []

    def emit(self, op: str, s1: int, s2: int, d: int) -> int:
        v1, v2 = self.regs[s1], self.regs[s2]
        if op == '+': res = v1 + v2
        elif op == '-': res = v1 - v2
        elif op == '*': res = v1 * v2
        elif op == '/': res = v1 // v2
        else: res = 0
        self.regs[d] = res
        self.instructions.append([op, s1, s2, d])
        return res

    def estimate_cost(self, n: int) -> int:
        if n == 0:
            return 1
        if n < (1 << 30):
            naf = get_naf_terms(n)
            bin_t = get_binary_terms(n)
            return min(len(naf), len(bin_t))
        high = n >> 30
        low = n & ((1 << 30) - 1)
        c_high = self.estimate_cost(high)
        c_low = self.estimate_cost(low) if low > 0 else 0
        return c_high + 1 + (c_low + 1 if low > 0 else 0)

    def build_small(self, n: int, dst_reg: int):
        if n in self.const_to_reg:
            self.emit('+', self.const_to_reg[n], self.pow_to_reg[0], dst_reg)
            return

        naf = get_naf_terms(n)
        bin_t = get_binary_terms(n)
        terms = naf if len(naf) <= len(bin_t) else bin_t

        if not terms:
            self.emit('-', self.pow_to_reg[0], self.pow_to_reg[0], dst_reg)
            return

        lead_pow, lead_sign = terms[0]
        r_lead = self.pow_to_reg[lead_pow]
        self.emit('*', r_lead, self.pow_to_reg[0], dst_reg)

        for p, s in terms[1:]:
            r = self.pow_to_reg[p]
            op = '+' if s == 1 else '-'
            self.emit(op, dst_reg, r, dst_reg)

    def build_into_reg(self, n: int, dst_reg: int):
        if n < (1 << 30) or 30 not in self.pow_to_reg:
            return self.build_small(n, dst_reg)

        high = n >> 30
        low = n & ((1 << 30) - 1)

        self.build_small(high, dst_reg)
        self.emit('*', dst_reg, self.pow_to_reg[30], dst_reg)
        if low > 0:
            scratch = self.split_scratch if dst_reg != self.split_scratch else self.delta_scratch
            self.build_small(low, scratch)
            self.emit('+', dst_reg, scratch, dst_reg)

    def find_best_construction(self, t: int, dst_reg: int):
        best_cost = self.estimate_cost(t)
        best = ('direct', best_cost)

        active_regs = [
            (r, v) for r, v in self.regs.items()
            if r not in (self.pow_scratch, self.delta_scratch, self.split_scratch, dst_reg) and v > 0
        ]
        val_to_reg = {v: r for r, v in active_regs}

        if t in val_to_reg:
            return ('already', 0, val_to_reg[t])

        for reg, val in active_regs:
            if 1 < val < t and t % val == 0:
                q = t // val
                if q in val_to_reg:
                    return ('reg_mult', 1, reg, val_to_reg[q])
                c = self.estimate_cost(q) + 1
                if c < best[1]:
                    best = ('exact_mult', c, reg, q)

            d = t - val
            if 0 < d < t:
                c = self.estimate_cost(d) + 1
                if c < best[1]:
                    best = ('delta+', c, reg, d)
            elif 0 < -d < t:
                c = self.estimate_cost(-d) + 1
                if c < best[1]:
                    best = ('delta-', c, reg, -d)

        return best

    def initialize(self, starting_values: List[int], target_order: Optional[List[int]] = None):
        self.regs = {}
        self.instructions = []
        self.pow_to_reg = {}
        self.const_to_reg = {}

        for i, v in enumerate(starting_values):
            self.regs[i] = v

        r_one = len(starting_values)
        self.emit('/', 0, 0, r_one)
        self.pow_to_reg[0] = r_one

        max_target = max(target_order) if target_order else 10**9
        max_needed_pow = min(30, max(2, max_target.bit_length() + 1))

        curr = r_one
        for p in range(1, max_needed_pow + 1):
            dst = r_one + p
            if dst >= 40 or (1 << p) > self.value_limit:
                break
            self.emit('+', curr, curr, dst)
            self.pow_to_reg[p] = dst
            curr = dst

        free_reg = max(self.pow_to_reg.values()) + 1
        self.target_regs = [r for r in range(free_reg, 45)]
        if not self.target_regs:
            self.target_regs = [44]

    def solve_order(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        unmet = [t for t in targets if t not in starting_values]
        if not unmet:
            return []

        self.initialize(starting_values, target_order=targets)
        target_reg_idx = 0

        for t in targets:
            if t in starting_values:
                continue

            active_vals = {v: r for r, v in self.regs.items() if r not in (self.pow_scratch, self.delta_scratch, self.split_scratch)}
            if t in active_vals:
                continue

            dst = self.target_regs[target_reg_idx % len(self.target_regs)]
            target_reg_idx += 1

            best = self.find_best_construction(t, dst)
            action = best[0]

            if action == 'already':
                pass
            elif action == 'reg_mult':
                self.emit('*', best[2], best[3], dst)
            elif action == 'exact_mult':
                self.build_into_reg(best[3], self.delta_scratch)
                self.emit('*', best[2], self.delta_scratch, dst)
            elif action == 'delta+':
                self.build_into_reg(best[3], self.delta_scratch)
                self.emit('+', best[2], self.delta_scratch, dst)
            elif action == 'delta-':
                self.build_into_reg(best[3], self.delta_scratch)
                self.emit('-', best[2], self.delta_scratch, dst)
            else:
                self.build_into_reg(t, dst)

        return self.instructions

    def solve_multi_start(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        unmet = [t for t in sorted(set(targets)) if t not in starting_values]
        if not unmet:
            return []

        candidates = [
            unmet,
            list(reversed(unmet)),
            sorted(unmet, key=lambda x: (x.bit_length(), x))
        ]

        best_prog = None
        for order in candidates:
            prog = self.solve_order(starting_values, order)
            if best_prog is None or len(prog) < len(best_prog):
                best_prog = prog

        return best_prog
