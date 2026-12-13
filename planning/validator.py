"""Hard safety checks for proposed campaign plans."""

from __future__ import annotations

from collections import defaultdict

from data_access.models import CaseEvidence

from .models import CandidatePlan, ValidationResult


class PlanValidator:
    def validate(self, evidence: CaseEvidence, plan: CandidatePlan) -> ValidationResult:
        violations: list[str] = []
        warnings: list[str] = []
        if plan.case_id != evidence.case_id:
            violations.append("plan case_id does not match evidence")
        scope_ids = {scope.scope_id for scope in evidence.scopes if scope.eligible}
        ad_ids = {ad.ad_id for ad in evidence.ads if ad.ad_source == "campaign"}
        metrics = {(m.ad_id, m.scope_id): m for m in plan.decision_metrics}
        total = 0.0
        scope_totals: dict[str, float] = defaultdict(float)
        pair_totals: dict[tuple[str, str], float] = defaultdict(float)
        allocation_keys: set[tuple[str, str]] = set()
        for allocation in plan.allocations:
            total += allocation.allocation_usd
            key = (allocation.ad_id, allocation.scope_id)
            if key in allocation_keys:
                violations.append(f"duplicate allocation key: {allocation.ad_id}/{allocation.scope_id}")
            allocation_keys.add(key)
            scope_totals[allocation.scope_id] += allocation.allocation_usd
            pair_totals[key] += allocation.allocation_usd
            metric = metrics.get((allocation.ad_id, allocation.scope_id))
            if allocation.scope_id not in scope_ids:
                violations.append(f"ineligible or foreign scope: {allocation.scope_id}")
            if allocation.ad_id not in ad_ids:
                violations.append(f"non-campaign or foreign ad: {allocation.ad_id}")
            if allocation.allocation_usd <= 0:
                violations.append("allocation must be positive")
            if metric is None:
                violations.append(f"allocation lacks metric evidence: {allocation.ad_id}/{allocation.scope_id}")
                continue
            secondary_passes = (
                not evidence.request.has_secondary_constraint
                or (metric.secondary_status == "confirmed" and metric.meets_secondary_limit is True)
            )
            if metric.primary_status != "confirmed" or not secondary_passes:
                violations.append(f"allocation has unsupported or noncompliant evidence: {allocation.ad_id}/{allocation.scope_id}")
            if metric.max_spend_usd is None or pair_totals[key] > metric.max_spend_usd + 1e-9:
                violations.append(f"allocation exceeds cap or has no spend cap: {allocation.ad_id}/{allocation.scope_id}")
            if metric.remaining_capacity == 0:
                violations.append(f"allocation has exhausted capacity: {allocation.ad_id}/{allocation.scope_id}")
        if total > evidence.request.budget_usd + 1e-9:
            violations.append("allocations exceed request budget")
        scope_caps = {scope.scope_id: scope.max_spend_usd for scope in evidence.scopes}
        for scope_id, allocated in scope_totals.items():
            scope_cap = scope_caps.get(scope_id)
            if scope_cap is None or allocated > scope_cap + 1e-9:
                violations.append(f"aggregate allocation exceeds scope cap: {scope_id}")
        if abs(plan.unallocated_budget_usd - (evidence.request.budget_usd - total)) > 1e-9:
            violations.append("unallocated budget does not reconcile")
        for claim in plan.claims:
            if not claim.source_ids:
                violations.append("claim without source IDs")
        if not plan.allocations:
            warnings.append("no supported allocation; full budget remains unallocated")
        return ValidationResult(not violations, tuple(violations), tuple(warnings), plan)
