import math
import random
from typing import Dict, List, Set, Optional, Any
from enum import Enum


class PuzzleState(Enum):
    UNEXPLORED = "UNEXPLORED"
    ACTIVE = "ACTIVE"
    IMPROVING = "IMPROVING"
    STAGNANT = "STAGNANT"
    CONVERGED = "CONVERGED"


class OpportunityScheduler:
    def __init__(self, puzzle_ids: List[str], engines: List[str], lower_bounds: Optional[Dict[str, int]] = None):
        self.puzzle_ids = list(puzzle_ids)
        self.engines = list(engines)
        self.lower_bounds = lower_bounds or {}

        self.state: Dict[str, PuzzleState] = {pid: PuzzleState.UNEXPLORED for pid in puzzle_ids}
        self.tries: Dict[str, int] = {pid: 0 for pid in puzzle_ids}
        self.stagnation: Dict[str, int] = {pid: 0 for pid in puzzle_ids}
        self.tested_engines: Dict[str, Set[str]] = {pid: set() for pid in puzzle_ids}
        self.best_scores: Dict[str, Optional[int]] = {pid: None for pid in puzzle_ids}
        self.total_saved: Dict[str, int] = {pid: 0 for pid in puzzle_ids}

        # Multi-Armed Bandit statistics
        self.engine_trials: Dict[str, int] = {e: 0 for e in engines}
        self.engine_successes: Dict[str, int] = {e: 0 for e in engines}
        self.engine_saved: Dict[str, int] = {e: 0 for e in engines}

    def update_champion(self, puzzle_id: str, new_score: int):
        self.best_scores[puzzle_id] = new_score
        if self.state[puzzle_id] == PuzzleState.UNEXPLORED:
            self.state[puzzle_id] = PuzzleState.ACTIVE

    def record_experiment(self, puzzle_id: str, engine: str, saved: int, valid: bool):
        self.tries[puzzle_id] += 1
        self.tested_engines[puzzle_id].add(engine)
        self.engine_trials[engine] += 1

        if saved > 0:
            self.engine_successes[engine] += 1
            self.engine_saved[engine] += saved
            self.total_saved[puzzle_id] += saved
            self.stagnation[puzzle_id] = 0
            self.state[puzzle_id] = PuzzleState.IMPROVING
        else:
            self.stagnation[puzzle_id] += 1
            if self.stagnation[puzzle_id] >= 3:
                if len(self.tested_engines[puzzle_id]) >= len(self.engines):
                    self.state[puzzle_id] = PuzzleState.CONVERGED
                else:
                    self.state[puzzle_id] = PuzzleState.STAGNANT

    def get_priority(self, puzzle_id: str) -> float:
        st = self.state[puzzle_id]
        if st == PuzzleState.CONVERGED:
            return -1.0
        if st == PuzzleState.UNEXPLORED:
            return 10000.0

        score = self.best_scores[puzzle_id] or 100
        lb = self.lower_bounds.get(puzzle_id, 30)
        gap = max(1, score - lb)

        base_pri = gap * (0.8 ** min(self.stagnation[puzzle_id], 10))
        untested_bonus = 5.0 * (len(self.engines) - len(self.tested_engines[puzzle_id]))
        return base_pri + untested_bonus

    def get_prioritized_batch(self, batch_size: int = 200) -> List[tuple]:
        active_puzzles = [pid for pid in self.puzzle_ids if self.state[pid] != PuzzleState.CONVERGED]
        if not active_puzzles:
            return []

        ranked = sorted(active_puzzles, key=self.get_priority, reverse=True)
        batch = []
        total_n = sum(self.engine_trials.values()) + 1

        for pid in ranked[:batch_size]:
            untested = [e for e in self.engines if e not in self.tested_engines[pid]]
            if untested:
                chosen_engine = random.choice(untested)
            else:
                def ucb(e):
                    n = self.engine_trials[e]
                    if n == 0: return 1e6
                    mean_saved = self.engine_saved[e] / n
                    return mean_saved + 1.5 * math.sqrt(math.log(total_n) / n)
                chosen_engine = max(self.engines, key=ucb)
            batch.append((pid, chosen_engine))
        return batch

    def status_summary(self) -> Dict[str, int]:
        counts = {st.name.lower(): 0 for st in PuzzleState}
        for st in self.state.values():
            counts[st.name.lower()] += 1
        return counts
