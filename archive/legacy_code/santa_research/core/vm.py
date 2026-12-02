"""
Fast VM Simulator and Validator for Santa 2026 Arithmetic Engine.
Supports pure Python execution and optional high-speed Rust C-ABI acceleration.
"""

import os
import json
import ctypes
from typing import List, Tuple, Optional, Any, Set

RUST_LIB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "engines", "rust", "target", "release", "santa_fast_core.dll"
)

_rust_lib = None
if os.path.exists(RUST_LIB_PATH):
    try:
        _rust_lib = ctypes.CDLL(RUST_LIB_PATH)
        _rust_lib.rust_validate_json.argtypes = [ctypes.c_char_p]
        _rust_lib.rust_validate_json.restype = ctypes.c_char_p
        _rust_lib.rust_free_string.argtypes = [ctypes.c_char_p]
        _rust_lib.rust_free_string.restype = None
    except Exception:
        _rust_lib = None


class VM:
    def __init__(self, num_registers: int = 48, value_limit: int = 10**18):
        self.num_registers = num_registers
        self.value_limit = value_limit
        self.registers = [0] * num_registers

    def reset(self, starting_values: List[int]):
        self.registers = [0] * self.num_registers
        for i, val in enumerate(starting_values):
            if i < self.num_registers:
                self.registers[i] = val

    def execute_instruction(self, instruction: List[Any]) -> Tuple[bool, Optional[str]]:
        if len(instruction) != 4:
            return False, f"Invalid instruction length: {instruction}"

        op, s1, s2, d = instruction
        if not (0 <= s1 < self.num_registers and 0 <= s2 < self.num_registers and 0 <= d < self.num_registers):
            return False, f"Register index out of bounds: {instruction}"

        v1 = self.registers[s1]
        v2 = self.registers[s2]

        if op == '+':
            res = v1 + v2
        elif op == '-':
            res = v1 - v2
        elif op == '*':
            res = v1 * v2
        elif op == '/':
            if v2 == 0:
                return False, f"Division by zero: {v1} / {v2}"
            if v1 % v2 != 0:
                return False, f"Non-exact division: {v1} % {v2} != 0"
            res = v1 // v2
        else:
            return False, f"Unknown operator: {op}"

        if res < 0:
            return False, f"Negative intermediate value: {res}"
        if res > self.value_limit:
            return False, f"Value limit exceeded: {res} > {self.value_limit}"

        self.registers[d] = res
        return True, None

    def validate_program(
        self,
        starting_values: List[int],
        targets: List[int],
        program: List[List[Any]],
    ) -> Tuple[bool, Optional[str]]:
        global _rust_lib
        if _rust_lib is not None:
            try:
                payload = json.dumps({
                    "starting_values": starting_values,
                    "targets": targets,
                    "value_limit": self.value_limit,
                    "num_registers": self.num_registers,
                    "program": program
                }).encode('utf-8')
                raw_bytes = _rust_lib.rust_validate_json(payload)
                if raw_bytes:
                    res_str = raw_bytes.decode('utf-8')
                    data = json.loads(res_str)
                    return data.get("valid", False), data.get("error")
            except Exception:
                pass

        self.reset(starting_values)
        target_set = set(targets)
        satisfied = set(sv for sv in starting_values if sv in target_set)

        for step_idx, inst in enumerate(program):
            ok, err = self.execute_instruction(inst)
            if not ok:
                return False, f"Step {step_idx}: {err}"
            val = self.registers[inst[3]]
            if val in target_set:
                satisfied.add(val)

        if len(satisfied) == len(target_set):
            return True, None
        missing = len(target_set) - len(satisfied)
        return False, f"Missing {missing} target(s)"
