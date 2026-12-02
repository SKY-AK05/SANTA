"""
Instruction-Level Reduction Laboratory for Santa 2026.
Applies rigorous algebraic passes to reduce instruction count of valid programs.
"""

from typing import List, Tuple, Set, Dict, Optional, Any
from core.vm import VM


class ReductionLab:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.vm = VM(num_registers=num_registers, value_limit=value_limit)

    def reduce(
        self,
        starting_values: List[int],
        targets: List[int],
        program: List[List[Any]]
    ) -> List[List[Any]]:
        if not program:
            return []

        ok, _ = self.vm.validate_program(starting_values, targets, program)
        if not ok:
            return program

        current_best = [list(inst) for inst in program]

        for _ in range(3):
            prev_len = len(current_best)

            # Pass 1: Backward liveness elimination
            p1 = self._backward_liveness(starting_values, targets, current_best)
            if len(p1) < len(current_best) and self._is_valid(starting_values, targets, p1):
                current_best = p1

            # Pass 2: Deduplicate redundant computations
            p2 = self._deduplicate_computations(starting_values, targets, current_best)
            if len(p2) < len(current_best) and self._is_valid(starting_values, targets, p2):
                current_best = p2

            if len(current_best) >= prev_len:
                break

        return current_best

    def _is_valid(self, starting_values: List[int], targets: List[int], program: List[List[Any]]) -> bool:
        ok, _ = self.vm.validate_program(starting_values, targets, program)
        return ok

    def _backward_liveness(
        self,
        starting_values: List[int],
        targets: List[int],
        program: List[List[Any]]
    ) -> List[List[Any]]:
        regs = [0] * self.num_registers
        for i, sv in enumerate(starting_values):
            if i < self.num_registers:
                regs[i] = sv

        target_set = set(targets)
        history: List[Tuple[List[int], int, int]] = []

        for inst in program:
            op, s1, s2, d = inst
            v1 = regs[s1]
            v2 = regs[s2]
            if op == '+': res = v1 + v2
            elif op == '-': res = v1 - v2
            elif op == '*': res = v1 * v2
            elif op == '/': res = v1 // v2 if v2 != 0 and v1 % v2 == 0 else -1
            else: res = -1

            regs[d] = res
            history.append((list(regs), d, res))

        live_steps = set()
        required_targets = set(target_set) - set(starting_values)
        needed_regs_at_step: Dict[int, Set[int]] = {i: set() for i in range(len(program) + 1)}

        for step in reversed(range(len(program))):
            inst = program[step]
            op, s1, s2, d = inst
            _, dst, val = history[step]

            is_needed = False
            if val in required_targets:
                is_needed = True
                required_targets.remove(val)
            elif d in needed_regs_at_step[step + 1]:
                is_needed = True

            if is_needed:
                live_steps.add(step)
                needed_regs_at_step[step] = set(needed_regs_at_step[step + 1])
                needed_regs_at_step[step].discard(d)
                needed_regs_at_step[step].add(s1)
                needed_regs_at_step[step].add(s2)
            else:
                needed_regs_at_step[step] = set(needed_regs_at_step[step + 1])

        pruned = [program[i] for i in range(len(program)) if i in live_steps]
        return pruned

    def _deduplicate_computations(
        self,
        starting_values: List[int],
        targets: List[int],
        program: List[List[Any]]
    ) -> List[List[Any]]:
        regs = [0] * self.num_registers
        for i, sv in enumerate(starting_values):
            if i < self.num_registers:
                regs[i] = sv

        val_to_reg: Dict[int, int] = {sv: i for i, sv in enumerate(starting_values)}
        new_program: List[List[Any]] = []

        for inst in program:
            op, s1, s2, d = inst
            v1 = regs[s1]
            v2 = regs[s2]
            if op == '+': res = v1 + v2
            elif op == '-': res = v1 - v2
            elif op == '*': res = v1 * v2
            elif op == '/': res = v1 // v2 if v2 != 0 and v1 % v2 == 0 else -1
            else: res = -1

            if res < 0 or res > self.value_limit:
                new_program.append(inst)
                regs[d] = res
                continue

            regs[d] = res
            val_to_reg[res] = d
            new_program.append(inst)

        return new_program
