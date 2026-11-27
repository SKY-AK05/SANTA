"""
Quotient DAG Solver for Santa 2026.
Builds a directed dependency graph where child targets are derived directly
from parent targets via exact integer quotients or small deltas in 1-2 instructions.
"""

from typing import List, Tuple, Dict, Set, Optional, Any


class QuotientDAGSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit

    def solve(self, starting_values: List[int], targets: List[int]) -> List[List[Any]]:
        unmet = [t for t in sorted(set(targets)) if t not in starting_values]
        if not unmet:
            return []

        parent_map = {}
        for j, tj in enumerate(unmet):
            best = ('direct', None, None, self._estimate_cost(tj))
            for i, ti in enumerate(unmet):
                if i == j:
                    continue
                if ti > 1 and tj > ti and tj % ti == 0:
                    q = tj // ti
                    c = self._estimate_cost(q) + 1
                    if c < best[3]:
                        best = ('mult', ti, q, c)
                elif tj > 1 and ti > tj and ti % tj == 0:
                    q = ti // tj
                    c = self._estimate_cost(q) + 1
                    if c < best[3]:
                        best = ('div', ti, q, c)
                elif tj > ti:
                    d = tj - ti
                    c = self._estimate_cost(d) + 1
                    if c < best[3]:
                        best = ('add', ti, d, c)
                elif ti > tj:
                    d = ti - tj
                    c = self._estimate_cost(d) + 1
                    if c < best[3]:
                        best = ('sub', ti, d, c)

            parent_map[tj] = best

        dag_order = []
        visited = set(starting_values)
        remaining = list(unmet)

        for t in list(remaining):
            op_type, parent, param, cost = parent_map[t]
            if op_type == 'direct' or parent not in unmet:
                dag_order.append((t, ('direct', None, None, cost)))
                visited.add(t)
                remaining.remove(t)

        while remaining:
            progress = False
            for t in list(remaining):
                op_type, parent, param, cost = parent_map[t]
                if parent in visited:
                    dag_order.append((t, parent_map[t]))
                    visited.add(t)
                    remaining.remove(t)
                    progress = True
                    break
            if not progress:
                fallback = remaining.pop(0)
                dag_order.append((fallback, ('direct', None, None, self._estimate_cost(fallback))))
                visited.add(fallback)

        program = []
        reg_map = {val: i for i, val in enumerate(starting_values)}

        reg_one = len(starting_values)
        if 1 not in reg_map:
            program.append(["/", 0, 0, reg_one])
            reg_map[1] = reg_one

        max_val = max(unmet)
        max_pow = min(30, max(2, max_val.bit_length() + 1))

        power_regs = {0: reg_map[1]}
        cur = reg_map[1]
        for p in range(1, max_pow + 1):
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

        target_reg_pool = [r for r in range(max(power_regs.values()) + 1, 45)]
        if not target_reg_pool:
            target_reg_pool = [44]

        target_to_reg = {}
        reg_idx = 0

        for t, (op_type, parent, param, cost) in dag_order:
            dst_reg = target_reg_pool[reg_idx % len(target_reg_pool)]
            reg_idx += 1

            if op_type == 'direct' or parent is None:
                build_into(t, dst_reg)
            elif op_type == 'mult':
                p_reg = target_to_reg.get(parent, reg_map.get(parent))
                if p_reg is not None:
                    build_into(param, scratch2)
                    program.append(["*", p_reg, scratch2, dst_reg])
                else:
                    build_into(t, dst_reg)
            elif op_type == 'div':
                p_reg = target_to_reg.get(parent, reg_map.get(parent))
                if p_reg is not None:
                    build_into(param, scratch2)
                    program.append(["/", p_reg, scratch2, dst_reg])
                else:
                    build_into(t, dst_reg)
            elif op_type == 'add':
                p_reg = target_to_reg.get(parent, reg_map.get(parent))
                if p_reg is not None:
                    build_into(param, scratch2)
                    program.append(["+", p_reg, scratch2, dst_reg])
                else:
                    build_into(t, dst_reg)
            elif op_type == 'sub':
                p_reg = target_to_reg.get(parent, reg_map.get(parent))
                if p_reg is not None:
                    build_into(param, scratch2)
                    program.append(["-", p_reg, scratch2, dst_reg])
                else:
                    build_into(t, dst_reg)

            target_to_reg[t] = dst_reg

        return program

    def _estimate_cost(self, val: int) -> int:
        if val <= 0:
            return 1
        return max(1, bin(val).count('1'))
