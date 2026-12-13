"""Deterministic, conservative allocation selection."""

from __future__ import annotations

from data_access.models import CaseEvidence

from .models import Allocation, CandidateMetrics, CandidatePlan, EvidenceClaim


class DecisionEngine:
    """Allocates only to confirmed, eligible, secondary-compliant candidates."""

    def decide(self, evidence: CaseEvidence, candidates: tuple[CandidateMetrics, ...]) -> CandidatePlan:
        eligible_scopes = {scope.scope_id for scope in evidence.scopes if scope.eligible}
        campaign_ads = {ad.ad_id for ad in evidence.ads if ad.ad_source == "campaign"}
        fundable = [candidate for candidate in candidates if self._fundable(
            candidate, eligible_scopes, campaign_ads, evidence.request.has_secondary_constraint
        )]
        ordered = sorted(fundable, key=lambda candidate: self._rank(evidence.request, candidate))
        scope_remaining = {
            scope.scope_id: scope.max_spend_usd
            for scope in evidence.scopes
            if scope.eligible
        }
        remaining = evidence.request.budget_usd
        allocations: list[Allocation] = []
        for candidate in ordered:
            if remaining <= 0:
                break
            if candidate.remaining_capacity == 0:
                continue
            pair_cap = candidate.max_spend_usd
            scope_cap = scope_remaining.get(candidate.scope_id)
            if pair_cap is None or scope_cap is None or pair_cap <= 0 or scope_cap <= 0:
                continue
            amount = min(remaining, pair_cap, scope_cap)
            if amount > 0:
                allocations.append(Allocation(candidate.ad_id, candidate.scope_id, amount))
                remaining -= amount
                scope_remaining[candidate.scope_id] -= amount
        claims = tuple(EvidenceClaim(
            statement=f"{candidate.ad_id} in {candidate.scope_id} has confirmed primary evidence and satisfies applicable funding safeguards.",
            source_ids=candidate.source_ids,
            status="derived",
        ) for candidate in ordered)
        return CandidatePlan(
            case_id=evidence.case_id,
            allocations=tuple(allocations),
            unallocated_budget_usd=remaining,
            decision_metrics=candidates,
            claims=claims,
        )

    @staticmethod
    def _fundable(
        candidate: CandidateMetrics,
        eligible_scopes: set[str],
        campaign_ads: set[str],
        has_secondary_constraint: bool,
    ) -> bool:
        return (
            candidate.scope_id in eligible_scopes
            and candidate.ad_id in campaign_ads
            and candidate.primary_status == "confirmed"
            and candidate.primary_value is not None
            and (
                not has_secondary_constraint
                or (candidate.secondary_status == "confirmed" and candidate.meets_secondary_limit is True)
            )
        )

    @staticmethod
    def _rank(request, candidate: CandidateMetrics) -> tuple[float, str, str]:
        value = float(candidate.primary_value) if candidate.primary_value is not None else 0.0
        if request.objective == "net_value" and "per dollar of observed ad spend" in request.question.lower():
            efficiency = value / candidate.spend_usd if candidate.spend_usd > 0 else 0.0
            score = -efficiency
        else:
            score = value if request.objective == "cost_per_outcome" else -value
        return score, candidate.scope_id, candidate.ad_id
