"""
Multi-Target Joint Optimizer for Santa 2026.
Synthesizes a global shared-program dependency DAG where intermediate values,
powers, and parent targets are preserved and reused across multiple targets.
Features exact register liveness management over 48 VM registers:
recycles registers the moment all downstream child dependencies are satisfied.
"""

import math
from typing import List, Tuple, Dict, Set, Optional, Any
from core.vm import VM


class JointOptimizerSolver:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit

    def solve(self, starting_values: List[int], targets: List[int]) -> Optional[List[List[Any]]]:
        unmet = [t for t in sorted(set(targets)) if t not in starting_values]
        if not unmet:
            return []

        parent_info: Dict[int, Tuple[str, Optional[int], Optional[int], int]] = {}
        all_sources = list(starting_values)

        for tj in unmet:
            best = ("direct", None, None, self._estimate_cost(tj))
            for s in all_sources + unmet:
                if s == tj:
                    continue
                if s > 1 and tj > s and tj % s == 0:
                    q = tj // s
                    c = self._estimate_cost(q) + 1
                    if c < best[3]:
                        best = ("mult", s, q, c)
                elif tj > 1 and s > tj and s % tj == 0:
                    q = s // tj
                    c = self._estimate_cost(q) + 1
                    if c < best[3]:
                        best = ("div", s, q, c)
                elif tj > s:
                    d = tj - s
                    if d < 10000:
                        c = self._estimate_cost(d) + 1
                        if c < best[3]:
                            best = ("add", s, d, c)
                elif s > tj:
                    d = s - tj
                    if d < 10000:
                        c = self._estimate_cost(d) + 1
                        if c < best[3]:
                            best = ("sub", s, d, c)
            parent_info[tj] = best

        children_map: Dict[int, Set[int]] = {t: set() for t in unmet}
        for s in starting_values:
            children_map[s] = set()

        for t, (op_type, parent, param, cost) in parent_info.items():
            if op_type != "direct" and parent is not None:
                children_map[parent].add(t)

        dag_order: List[Tuple[int, Tuple[str, Optional[int], Optional[int], int]]] = []
        visited = set(starting_values)
        remaining = list(unmet)

        for t in list(remaining):
            op_type, parent, param, cost = parent_info[t]
            if op_type == "direct" or parent in starting_values:
                dag_order.append((t, parent_info[t]))
                visited.add(t)
                remaining.remove(t)

        while remaining:
            progress = False
            for t in list(remaining):
                op_type, parent, param, cost = parent_info[t]
                if parent in visited:
                    dag_order.append((t, parent_info[t]))
                    visited.add(t)
                    remaining.remove(t)
                    progress = True
                    break
            if not progress:
                fallback = remaining.pop(0)
                dag_order.append((fallback, ("direct", None, None, self._estimate_cost(fallback))))
                visited.add(fallback)

        program: List[List[Any]] = []
        val_to_reg: Dict[int, int] = {v: i for i, v in enumerate(starting_values)}
        reg_occupant: Dict[int, Optional[int]] = {i: starting_values[i] for i in range(len(starting_values))}
        for r in range(len(starting_values), self.num_registers):
            reg_occupant[r] = None

        remaining_children = {t: len(children_map.get(t, set())) for t in unmet}
        for s in starting_values:
            remaining_children[s] = len(children_map.get(s, set()))

        reg_one = len(starting_values)
        if 1 not in val_to_reg:
            program.append(["/", 0, 0, reg_one])
            val_to_reg[1] = reg_one
            reg_occupant[reg_one] = 1

        max_val = max(unmet)
        max_power = 30 if max_val >= (1 << 30) else max(2, max_val.bit_length() + 1)
        power_regs: Dict[int, int] = {0: val_to_reg[1]}
        cur_reg = val_to_reg[1]

        next_avail = max(val_to_reg.values()) + 1
        for p in range(1, max_power + 1):
            if next_avail >= 40 or (1 << p) > self.value_limit:
                break
            program.append(["+", cur_reg, cur_reg, next_avail])
            power_regs[p] = next_avail
            val_to_reg[1 << p] = next_avail
            reg_occupant[next_avail] = 1 << p
            cur_reg = next_avail
            next_avail += 1

        scratch_high = 44
        scratch_zero = 45
        scratch_temp = 46
        scratch_accum = 47
        program.append(["-", 0, 0, scratch_zero])
        val_to_reg[0] = scratch_zero
        reg_occupant[scratch_zero] = 0

        free_regs = [r for r in range(next_avail, 44)]
        if not free_regs:
            free_regs = [43]

        def get_free_register() -> int:
            if free_regs:
                return free_regs.pop(0)
            return scratch_accum

        def release_register(r: int):
            if r not in free_regs and r < 44:
                free_regs.append(r)
                reg_occupant[r] = None

        def build_small_constant(val: int, dst_reg: int):
            if val in val_to_reg:
                program.append(["+", val_to_reg[val], scratch_zero, dst_reg])
                return

            first = True
            for bit in range(30):
                if (val >> bit) & 1:
                    src = power_regs.get(bit, power_regs[max(power_regs.keys())])
                    if first:
                        program.append(["+", src, scratch_zero, dst_reg])
                        first = False
                    else:
                        program.append(["+", dst_reg, src, dst_reg])
            if first:
                program.append(["+", scratch_zero, scratch_zero, dst_reg])

        def build_constant_into(val: int, dst_reg: int):
            if val in val_to_reg:
                program.append(["+", val_to_reg[val], scratch_zero, dst_reg])
                return

            if val < (1 << 30) or 30 not in power_regs:
                build_small_constant(val, dst_reg)
                return

            high = val >> 30
            low = val & ((1 << 30) - 1)

            build_small_constant(high, dst_reg)
            program.append(["*", dst_reg, power_regs[30], dst_reg])
            if low > 0:
                scratch = scratch_high if dst_reg != scratch_high else scratch_temp
                build_small_constant(low, scratch)
                program.append(["+", dst_reg, scratch, dst_reg])

        for target, (op_type, parent, param, cost) in dag_order:
            dst_r = get_free_register()

            if op_type == "direct" or parent is None:
                build_constant_into(target, dst_r)
            else:
                p_reg = val_to_reg.get(parent)
                if p_reg is None:
                    build_constant_into(target, dst_r)
                else:
                    build_constant_into(param, scratch_temp)
                    if op_type == "mult":
                        program.append(["*", p_reg, scratch_temp, dst_r])
                    elif op_type == "div":
                        program.append(["/", p_reg, scratch_temp, dst_r])
                    elif op_type == "add":
                        program.append(["+", p_reg, scratch_temp, dst_r])
                    elif op_type == "sub":
                        program.append(["-", p_reg, scratch_temp, dst_r])

                    remaining_children[parent] -= 1
                    if remaining_children[parent] == 0 and parent not in starting_values:
                        release_register(p_reg)
                        if parent in val_to_reg:
                            del val_to_reg[parent]

            val_to_reg[target] = dst_r
            reg_occupant[dst_r] = target

            if remaining_children.get(target, 0) == 0:
                release_register(dst_r)
                if target in val_to_reg:
                    del val_to_reg[target]

        return program

    def _estimate_cost(self, val: int) -> int:
        if val <= 0:
            return 1
        cost = 0
        cur = val
        while cur > 0:
            cost += cur & 1
            cur >>= 1
        return max(1, cost)
