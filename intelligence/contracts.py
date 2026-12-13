"""Provider-independent contracts for grounded LLM analysis.

Implementations receive evidence packets only. They cannot execute SQL, calculate
authoritative metrics, or return allocations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from data_access.models import CaseEvidence
from planning.models import CandidateMetrics, EvidenceClaim


@dataclass(frozen=True)
class RequestIntent:
    needs_creative_review: bool
    needs_completed_comparison: bool
    needs_proposed_test: bool
    special_instructions: tuple[str, ...]


@dataclass(frozen=True)
class CreativeObservation:
    ad_id: str | None
    element: str
    reference: str | None
    observation: str
    source_ids: tuple[str, ...]
    causal_support: str


class RequestInterpreter(Protocol):
    def interpret(self, evidence: CaseEvidence) -> RequestIntent: ...


class EvidenceAnalyst(Protocol):
    def analyze(self, evidence: CaseEvidence, candidates: tuple[CandidateMetrics, ...], intent: RequestIntent) -> tuple[EvidenceClaim, ...]: ...


class CreativeAnalyst(Protocol):
    def inspect(self, evidence: CaseEvidence, intent: RequestIntent) -> tuple[CreativeObservation, ...]: ...
