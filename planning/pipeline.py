"""Composition layer for one fully validated campaign decision."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from data_access import EvidenceRepository
from data_access.models import CaseEvidence

from .decision import DecisionEngine
from .metrics import MetricEngine
from .models import CandidateMetrics, CandidatePlan, ValidationResult
from .serializer import OutputSerializer
from .validator import PlanValidator


@dataclass(frozen=True)
class CaseRun:
    evidence: CaseEvidence
    candidates: tuple[CandidateMetrics, ...]
    plan: CandidatePlan
    validation: ValidationResult
    row: dict[str, str | float]


class CasePipeline:
    """Runs the existing deterministic stages for exactly one supplied request."""

    def __init__(self, dataset_dir: Path) -> None:
        self._repository = EvidenceRepository(dataset_dir)
        self._metrics = MetricEngine()
        self._decision = DecisionEngine()
        self._validator = PlanValidator()
        self._serializer = OutputSerializer()

    def run(self, *, case_id: str, campaign_id: str, as_of: str) -> CaseRun:
        evidence = self._repository.get_case_evidence(
            case_id=case_id, campaign_id=campaign_id, as_of=as_of
        )
        candidates = self._metrics.build_candidates(evidence)
        plan = self._decision.decide(evidence, candidates)
        validation = self._validator.validate(evidence, plan)
        if not validation.is_valid:
            raise ValueError("Plan validation failed: " + "; ".join(validation.violations))
        row = self._serializer.serialize(evidence, validation)
        return CaseRun(evidence, candidates, plan, validation, row)
