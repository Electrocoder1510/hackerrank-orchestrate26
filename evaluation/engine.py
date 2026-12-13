"""Deterministic evaluator for one already-generated candidate plan."""

from __future__ import annotations

from dataclasses import dataclass

from data_access.models import CaseEvidence
from planning.models import CandidatePlan
from planning.validator import PlanValidator


@dataclass(frozen=True)
class CaseVerdict:
    case_id: str
    verdict: str
    reasons: tuple[str, ...]


class EvaluationEngine:
    def evaluate(self, evidence: CaseEvidence, plan: CandidatePlan) -> CaseVerdict:
        result = PlanValidator().validate(evidence, plan)
        if result.is_valid:
            return CaseVerdict(evidence.case_id, "PASS", result.warnings or ("All deterministic checks passed.",))
        return CaseVerdict(evidence.case_id, "FAIL", result.violations)
