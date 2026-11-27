"""
Search Diversity & Anti-Blindness Monitor for Santa 2026.
Monitors strategy allocation and triggers diversity mutations.
"""

from typing import Dict, List, Set, Any, Optional
from collections import Counter


class DiversityMonitor:
    def __init__(self, puzzle_ids: List[str], engines: List[str]):
        self.puzzle_ids = puzzle_ids
        self.engines = engines
        self.puzzle_history: Dict[str, List[str]] = {pid: [] for pid in puzzle_ids}
        self.stagnation_counter: Dict[str, int] = {pid: 0 for pid in puzzle_ids}
        self.forced_explorations: Dict[str, str] = {}

    def record_attempt(self, puzzle_id: str, engine: str, improved: bool):
        self.puzzle_history[puzzle_id].append(engine)
        if improved:
            self.stagnation_counter[puzzle_id] = 0
            if puzzle_id in self.forced_explorations:
                del self.forced_explorations[puzzle_id]
        else:
            self.stagnation_counter[puzzle_id] += 1
            if self.stagnation_counter[puzzle_id] >= 2:
                self._trigger_intervention(puzzle_id)

    def _trigger_intervention(self, puzzle_id: str):
        recent_engines = set(self.puzzle_history[puzzle_id][-3:])
        alternatives = [e for e in self.engines if e not in recent_engines]
        if alternatives:
            self.forced_explorations[puzzle_id] = alternatives[0]

    def get_forced_engine(self, puzzle_id: str) -> Optional[str]:
        return self.forced_explorations.get(puzzle_id)

    def compute_distribution(self, active_champions: Dict[str, str]) -> Dict[str, float]:
        if not active_champions:
            return {e: 0.0 for e in self.engines}
        counts = Counter(active_champions.values())
        total = len(active_champions)
        return {e: (counts.get(e, 0) / total) * 100.0 for e in self.engines}

    def status_summary(self, active_champions: Dict[str, str]) -> Dict[str, Any]:
        dist = self.compute_distribution(active_champions)
        blind_spots = [pid for pid, c in self.stagnation_counter.items() if c >= 3]
        return {
            "engine_shares": dist,
            "stagnant_count": len(blind_spots),
            "interventions_active": len(self.forced_explorations)
        }
