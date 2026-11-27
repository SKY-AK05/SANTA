"""
Clean-Slate Transductive Gadget Memory for Santa 2026.
Starts 100% fresh on each clean run (no inherited bias).
Discovers, verifies, and stores efficient arithmetic gadgets during execution.
"""

from typing import Dict, List, Tuple, Optional, Any, Set


class DiscoveryMemory:
    def __init__(self, fresh: bool = True):
        self.gadget_store: Dict[int, Dict[str, Any]] = {}
        self.archetype_factors: Dict[str, Set[int]] = {}

    def register_gadget(self, value: int, instructions: List[List[Any]], inputs: List[int]):
        cost = len(instructions)
        if value not in self.gadget_store or cost < self.gadget_store[value]["cost"]:
            self.gadget_store[value] = {
                "cost": cost,
                "instructions": [list(inst) for inst in instructions],
                "inputs": list(inputs)
            }

    def get_gadget(self, value: int, available_inputs: List[int]) -> Optional[List[List[Any]]]:
        if value not in self.gadget_store:
            return None
        info = self.gadget_store[value]
        if set(info["inputs"]).issubset(set(available_inputs)):
            return [list(inst) for inst in info["instructions"]]
        return None

    def record_archetype_factor(self, archetype: str, factor: int):
        if archetype not in self.archetype_factors:
            self.archetype_factors[archetype] = set()
        self.archetype_factors[archetype].add(factor)

    def get_common_factors(self, archetype: str) -> List[int]:
        return list(self.archetype_factors.get(archetype, set()))

    def clear(self):
        self.gadget_store.clear()
        self.archetype_factors.clear()
