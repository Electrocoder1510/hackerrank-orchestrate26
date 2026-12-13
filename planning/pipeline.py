"""Composition layer for one fully validated campaign decision."""

from __future__ import annotations

from dataclasses import asdict, dataclass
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
    row: dict[str, str | float] | None
    trace: dict[str, object]


class CasePipeline:
    """Runs the existing deterministic stages for exactly one supplied request."""

    def __init__(self, dataset_dir: Path) -> None:
        self._repository = EvidenceRepository(dataset_dir)
        self._metrics = MetricEngine()
        self._decision = DecisionEngine()
        self._validator = PlanValidator()
        self._serializer = OutputSerializer()

    def run(self, *, case_id: str, campaign_id: str, as_of: str) -> CaseRun:
        run = self.run_with_trace(case_id=case_id, campaign_id=campaign_id, as_of=as_of)
        if not run.validation.is_valid:
            raise ValueError("Plan validation failed: " + "; ".join(run.validation.violations))
        return run

    def run_with_trace(self, *, case_id: str, campaign_id: str, as_of: str) -> CaseRun:
        evidence = self._repository.get_case_evidence(
            case_id=case_id, campaign_id=campaign_id, as_of=as_of
        )
        candidates = self._metrics.build_candidates(evidence)
        plan = self._decision.decide(evidence, candidates)
        validation = self._validator.validate(evidence, plan)
        row = self._serializer.serialize(evidence, validation) if validation.is_valid else None
        trace = self._build_trace(evidence, candidates, plan, validation, row)
        return CaseRun(evidence, candidates, plan, validation, row, trace)

    @staticmethod
    def _build_trace(
        evidence: CaseEvidence,
        candidates: tuple[CandidateMetrics, ...],
        plan: CandidatePlan,
        validation: ValidationResult,
        row: dict[str, str | float] | None,
    ) -> dict[str, object]:
        """Capture existing intermediate objects only; no reasoning is reconstructed."""
        return {
            "trace_version": 1,
            "case_id": evidence.case_id,
            "campaign_id": evidence.campaign_id,
            "as_of": evidence.as_of,
            "request": asdict(evidence.request),
            "evidence_retrieval": {
                "campaign_brief": asdict(evidence.campaign_brief),
                "scopes": [asdict(item) for item in evidence.scopes],
                "ads": [asdict(item) for item in evidence.ads],
                "deliveries": [asdict(item) for item in evidence.deliveries],
                "outcomes": [asdict(item) for item in evidence.outcomes],
                "secondary_reports": [asdict(item) for item in evidence.secondary_reports],
                "ad_limits": [asdict(item) for item in evidence.ad_limits],
                "ab_test_arms": [asdict(item) for item in evidence.ab_test_arms],
                "video_segments": [asdict(item) for item in evidence.video_segments],
            },
            "candidate_generation": [asdict(item) for item in candidates],
            "decision": {
                "objective": evidence.request.objective,
                "budget_usd": evidence.request.budget_usd,
                "funding_checks": [asdict(item) for item in plan.funding_checks],
                "allocations": [asdict(item) for item in plan.allocations],
                "unallocated_budget_usd": plan.unallocated_budget_usd,
            },
            "validation": asdict(validation),
            "serialized_output": row,
        }
