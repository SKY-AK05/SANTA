"""
Hypothesis Generator Lab for Santa 2026.
Translates structural autopsy reports into targeted mathematical hypotheses.
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional
from core.autopsy import PuzzleAutopsy


@dataclass
class Hypothesis:
    id: str
    name: str
    rationale: str
    primary_engine: str
    fallback_engine: str
    parameters: Dict[str, Any]
    priority_score: float


class HypothesisLab:
    def __init__(self):
        pass

    def formulate_hypotheses(self, autopsy: PuzzleAutopsy) -> List[Hypothesis]:
        hypotheses: List[Hypothesis] = []

        # 1. Joint Optimizer Hypothesis
        if autopsy.dominant_factors or autopsy.gcd_all > 1 or autopsy.quotient_density >= 0.30:
            score = 90.0 + len(autopsy.dominant_factors) * 10.0 + autopsy.quotient_density * 20.0
            hypotheses.append(Hypothesis(
                id="H_JointOptimizer",
                name="Multi-Target Joint DAG Optimizer",
                rationale="Exploits shared factor relationships and live register recycling across all targets.",
                primary_engine="JointOptimizer",
                fallback_engine="AdaptivePowerBank",
                parameters={"dominant_factors": autopsy.dominant_factors},
                priority_score=score
            ))

        # 2. Quotient DAG Hypothesis
        if autopsy.quotient_density >= 0.50:
            score = 80.0 * autopsy.quotient_density + 20.0
            hypotheses.append(Hypothesis(
                id="H_QuotientDAG",
                name="Quotient Tree Synthesis",
                rationale=f"Dense integer quotients detected ({autopsy.quotient_density * 100:.1f}% targets). Derive children in 1-2 ops.",
                primary_engine="QuotientDAG",
                fallback_engine="JointOptimizer",
                parameters={"max_depth": 5, "min_quotient": 2},
                priority_score=score
            ))

        # 3. Factorization Hypothesis
        if autopsy.max_bit_length >= 28:
            score = 65.0 + min(35.0, autopsy.avg_bit_length)
            hypotheses.append(Hypothesis(
                id="H_Factorization",
                name="Balanced Factor Pair Decomposition",
                rationale=f"Large bit-length targets (avg {autopsy.avg_bit_length:.1f} bits). Factoring cuts binary limb complexity.",
                primary_engine="Factorization",
                fallback_engine="AdaptivePowerBank",
                parameters={"strategy": "balanced_sqrt"},
                priority_score=score
            ))

        # 4. Adaptive Power Bank Hypothesis (Universal Robust Baseline)
        hypotheses.append(Hypothesis(
            id="H_AdaptivePowerBank",
            name="Minimal Power Bank Synthesis",
            rationale=f"Synthesize powers up to {autopsy.max_bit_length} bits with 2-Opt permutation refinement.",
            primary_engine="AdaptivePowerBank",
            fallback_engine="SafePowerBank",
            parameters={"max_power": min(30, autopsy.max_bit_length + 1)},
            priority_score=50.0
        ))

        hypotheses.sort(key=lambda h: h.priority_score, reverse=True)
        return hypotheses
