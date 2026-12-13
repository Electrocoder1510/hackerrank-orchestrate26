"""Typed records returned by the evidence repository.

These are deliberately evidence records, not planner inputs.  The planner receives
only records that the repository has already scoped to a case and cutoff.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


EvidenceStatus = Literal["confirmed", "pending", "unavailable"]


@dataclass(frozen=True)
class FinancialTerm:
    """One explicit per-qualifying-outcome financial term from the request."""

    kind: Literal["contribution", "incentive", "deduction"]
    amount_usd: float
    applies_to_ad_id: str | None
    supporting_text: str
    source: Literal["question", "csv"]


@dataclass(frozen=True)
class FinancialTerms:
    """A conservative economics interpretation with auditable source excerpts."""

    status: Literal["available", "unavailable"]
    contribution_terms: tuple[FinancialTerm, ...]
    incentive_terms: tuple[FinancialTerm, ...]
    deduction_terms: tuple[FinancialTerm, ...]
    reason: str | None

    def contribution_for(self, ad_id: str) -> float | None:
        matching = [term.amount_usd for term in self.contribution_terms if term.applies_to_ad_id == ad_id]
        generic = [term.amount_usd for term in self.contribution_terms if term.applies_to_ad_id is None]
        values = matching or generic
        return values[0] if self.status == "available" and len(set(values)) == 1 else None

    def adjustment_for(self, ad_id: str) -> float | None:
        """Return known per-outcome adjustments, or None when an ad mapping is missing."""
        total = 0.0
        for terms in (self.incentive_terms, self.deduction_terms):
            if not terms:
                continue
            matching = [term.amount_usd for term in terms if term.applies_to_ad_id == ad_id]
            generic = [term.amount_usd for term in terms if term.applies_to_ad_id is None]
            values = matching or generic
            if len(set(values)) != 1:
                return None
            total += values[0]
        return total


@dataclass(frozen=True)
class CaseRequest:
    """The supplied decision request that authorizes an evidence bundle."""

    source_id: str
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: Literal["cost_per_outcome", "max_confirmed_outcomes", "net_value"]
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    financial_terms: FinancialTerms
    secondary_metric: str | None
    secondary_operator: str | None
    secondary_limit_pct: float | None

    @property
    def has_secondary_constraint(self) -> bool:
        return (
            self.secondary_metric is not None
            and self.secondary_operator is not None
            and self.secondary_limit_pct is not None
        )


@dataclass(frozen=True)
class CampaignBrief:
    """Campaign context retrieved from a supplied Markdown brief.

    ``source_id`` is a repository-relative path suitable for evidence citations.
    Section values retain the supplied wording; the evidence layer does not invent
    structured business claims from narrative content.
    """

    source_id: str
    campaign_id: str
    title: str
    about: str
    success_criteria: str
    budget: str


@dataclass(frozen=True)
class Scope:
    scope_id: str
    case_id: str
    country: str
    region: str | None
    audience: str
    platform: str
    channel: str
    device: str | None
    os: str | None
    language: str | None
    age_band: str | None
    eligible: bool
    max_spend_usd: float | None


@dataclass(frozen=True)
class Ad:
    ad_id: str
    campaign_id: str
    ad_copy: str | None
    cta: str | None
    media_path: str
    ad_source: Literal["campaign", "peer"]
    brand: str


@dataclass(frozen=True)
class Delivery:
    delivery_id: str
    scope_id: str
    ad_id: str
    delivery_date: str
    impressions: int
    clicks: int
    interactions: int | None
    video_starts: int | None
    spend_usd: float


@dataclass(frozen=True)
class OutcomeReport:
    report_id: str
    delivery_id: str
    event: str
    stage: Literal["funnel", "outcome"]
    count: int | None
    reported_on: str
    settles_on: str | None
    measurement_definition: str | None
    status: EvidenceStatus


@dataclass(frozen=True)
class SecondaryReport:
    report_id: str
    delivery_id: str
    metric: str
    numerator: int | None
    denominator: int | None
    window_days: int
    reported_on: str
    settles_on: str | None
    status: EvidenceStatus


@dataclass(frozen=True)
class AdLimit:
    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: float | None
    remaining_capacity: int | None
    effective_on: str
    reported_on: str
    reason: str


@dataclass(frozen=True)
class AbTestArm:
    comparison_id: str
    arm_id: str
    delivery_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


@dataclass(frozen=True)
class VideoSegment:
    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: int | None
    reported_on: str


@dataclass(frozen=True)
class CaseEvidence:
    """The only evidence bundle exposed to downstream reasoning."""

    case_id: str
    campaign_id: str
    as_of: str
    request: CaseRequest
    campaign_brief: CampaignBrief
    scopes: tuple[Scope, ...]
    ads: tuple[Ad, ...]
    deliveries: tuple[Delivery, ...]
    outcomes: tuple[OutcomeReport, ...]
    secondary_reports: tuple[SecondaryReport, ...]
    ad_limits: tuple[AdLimit, ...]
    ab_test_arms: tuple[AbTestArm, ...]
    video_segments: tuple[VideoSegment, ...]
