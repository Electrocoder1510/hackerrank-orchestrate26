"""Typed contracts exchanged by deterministic planning stages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from data_access.models import EvidenceStatus


@dataclass(frozen=True)
class CandidateMetrics:
    ad_id: str
    scope_id: str
    delivery_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    spend_usd: float
    qualifying_outcomes: int | None
    primary_value: float | int | None
    primary_status: EvidenceStatus
    secondary_numerator: int | None
    secondary_denominator: int | None
    secondary_value_pct: float | None
    secondary_status: EvidenceStatus
    meets_secondary_limit: bool | None
    max_spend_usd: float | None
    remaining_capacity: int | None


@dataclass(frozen=True)
class Allocation:
    ad_id: str
    scope_id: str
    allocation_usd: float


@dataclass(frozen=True)
class EvidenceClaim:
    statement: str
    source_ids: tuple[str, ...]
    status: Literal["confirmed", "pending", "unavailable", "derived", "hypothesis"]


@dataclass(frozen=True)
class FundingCheck:
    ad_id: str
    scope_id: str
    fundable: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CandidatePlan:
    case_id: str
    allocations: tuple[Allocation, ...]
    unallocated_budget_usd: float
    decision_metrics: tuple[CandidateMetrics, ...]
    claims: tuple[EvidenceClaim, ...]
    funding_checks: tuple[FundingCheck, ...] = ()


@dataclass(frozen=True)
class ValidationResult:
    is_valid: bool
    violations: tuple[str, ...]
    warnings: tuple[str, ...]
    plan: CandidatePlan
