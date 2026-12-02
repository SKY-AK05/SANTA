"""
Puzzle Autopsy Engine for Santa 2026.
Performs mathematical, structural, and algebraic profiling of puzzles.
"""

import math
from dataclasses import dataclass
from typing import List, Dict, Tuple, Set, Optional
from core.puzzle import Puzzle


@dataclass
class PuzzleAutopsy:
    puzzle_id: str
    num_inputs: int
    num_targets: int
    min_target: int
    max_target: int
    min_bit_length: int
    max_bit_length: int
    avg_bit_length: float
    gcd_all: int
    dominant_factors: List[int]
    quotient_edges: List[Tuple[int, int, int]]
    delta_edges: List[Tuple[int, int, int]]
    archetype: str
    quotient_density: float
    cluster_score: float
    recommended_engines: List[str]


def compute_pairwise_gcd(values: List[int]) -> Dict[int, int]:
    gcd_counts: Dict[int, int] = {}
    n = len(values)
    for i in range(n):
        for j in range(i + 1, n):
            g = math.gcd(values[i], values[j])
            if g > 1:
                gcd_counts[g] = gcd_counts.get(g, 0) + 1
    return gcd_counts


def analyze_puzzle(puzzle: Puzzle) -> PuzzleAutopsy:
    inputs = puzzle.starting_values
    targets = sorted(set(puzzle.targets))
    n_targets = len(targets)
    n_inputs = len(inputs)

    if n_targets == 0:
        return PuzzleAutopsy(
            puzzle_id=puzzle.id,
            num_inputs=n_inputs,
            num_targets=0,
            min_target=0,
            max_target=0,
            min_bit_length=0,
            max_bit_length=0,
            avg_bit_length=0.0,
            gcd_all=1,
            dominant_factors=[],
            quotient_edges=[],
            delta_edges=[],
            archetype="EMPTY",
            quotient_density=0.0,
            cluster_score=0.0,
            recommended_engines=["AdaptivePowerBank"]
        )

    bit_lengths = [t.bit_length() for t in targets]
    min_bit = min(bit_lengths)
    max_bit = max(bit_lengths)
    avg_bit = sum(bit_lengths) / n_targets

    overall_gcd = targets[0]
    for t in targets[1:]:
        overall_gcd = math.gcd(overall_gcd, t)
        if overall_gcd == 1:
            break

    gcd_counts = compute_pairwise_gcd(targets)
    dominant_factors = []
    threshold = max(2, n_targets // 4)
    for factor, count in sorted(gcd_counts.items(), key=lambda x: (x[1], x[0]), reverse=True):
        if count >= threshold and factor > 1:
            div_count = sum(1 for t in targets if t % factor == 0)
            if div_count >= threshold and factor not in dominant_factors:
                dominant_factors.append(factor)
        if len(dominant_factors) >= 5:
            break

    all_sources = inputs + targets
    quotient_edges = []
    for tj in targets:
        best_q = None
        for s in all_sources:
            if s > 1 and tj > s and tj % s == 0:
                q = tj // s
                if best_q is None or q < best_q[2]:
                    best_q = (tj, s, q)
        if best_q is not None and best_q[2] < (1 << 30):
            quotient_edges.append(best_q)

    quotient_density = len(quotient_edges) / n_targets if n_targets > 0 else 0.0

    delta_edges = []
    for tj in targets:
        best_d = None
        for s in all_sources:
            if s != tj:
                d = abs(tj - s)
                if 0 < d < 1000:
                    if best_d is None or d < best_d[2]:
                        best_d = (tj, s, d)
        if best_d is not None:
            delta_edges.append(best_d)

    cluster_score = len(delta_edges) / n_targets if n_targets > 0 else 0.0

    if overall_gcd > 1 or len(dominant_factors) >= 2:
        archetype = "SHARED_GCD_CLUSTER"
        recommended = ["JointOptimizer", "GCDFactorTree", "QuotientDAG", "AdaptivePowerBank"]
    elif quotient_density >= 0.60:
        archetype = "MULTIPLICATIVE_DAG"
        recommended = ["JointOptimizer", "QuotientDAG", "GCDFactorTree", "AdaptivePowerBank"]
    elif cluster_score >= 0.50:
        archetype = "DIFFERENTIAL_CLUSTER"
        recommended = ["JointOptimizer", "QuotientDAG", "AdaptivePowerBank"]
    elif max_bit <= 16:
        archetype = "COMPACT_ARITHMETIC"
        recommended = ["JointOptimizer", "AdaptivePowerBank", "QuotientDAG"]
    else:
        archetype = "EXPONENTIAL_SPARSE"
        recommended = ["Factorization", "AdaptivePowerBank", "JointOptimizer", "QuotientDAG"]

    return PuzzleAutopsy(
        puzzle_id=puzzle.id,
        num_inputs=n_inputs,
        num_targets=n_targets,
        min_target=min(targets),
        max_target=max(targets),
        min_bit_length=min_bit,
        max_bit_length=max_bit,
        avg_bit_length=avg_bit,
        gcd_all=overall_gcd,
        dominant_factors=dominant_factors,
        quotient_edges=quotient_edges,
        delta_edges=delta_edges,
        archetype=archetype,
        quotient_density=quotient_density,
        cluster_score=cluster_score,
        recommended_engines=recommended
    )


def batch_autopsy(puzzles: Dict[str, Puzzle]) -> Dict[str, PuzzleAutopsy]:
    return {pid: analyze_puzzle(p) for pid, p in puzzles.items()}
