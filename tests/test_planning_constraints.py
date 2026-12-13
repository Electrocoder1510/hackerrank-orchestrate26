"""Unit tests for deterministic allocation constraints without modifying inputs."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from data_access import EvidenceRepository
from planning.decision import DecisionEngine
from planning.metrics import MetricEngine
from planning.models import Allocation, CandidatePlan
from planning.validator import PlanValidator


DATASET = Path(__file__).resolve().parents[2] / "dataset"


@pytest.fixture()
def evidence():
    return EvidenceRepository(DATASET).get_case_evidence(
        case_id="case_01", campaign_id="campaign_03", as_of="2026-06-05"
    )


def _metric(evidence, *, ad_id: str, scope_id: str, cap: float):
    from planning.models import CandidateMetrics
    return CandidateMetrics(
        ad_id=ad_id, scope_id=scope_id, delivery_ids=("delivery_test",),
        source_ids=(evidence.deliveries[0].delivery_id, evidence.outcomes[0].report_id), spend_usd=10,
        qualifying_outcomes=2, primary_value=5.0, primary_status="confirmed",
        secondary_numerator=0, secondary_denominator=10, secondary_value_pct=0.0,
        secondary_status="confirmed", meets_secondary_limit=True,
        max_spend_usd=cap, remaining_capacity=None,
    )


def test_validator_rejects_duplicate_pair_and_aggregate_scope_cap(evidence):
    scope = next(scope for scope in evidence.scopes if scope.eligible and scope.max_spend_usd)
    ad_ids = [ad.ad_id for ad in evidence.ads if ad.ad_source == "campaign"][:2]
    first = _metric(evidence, ad_id=ad_ids[0], scope_id=scope.scope_id, cap=scope.max_spend_usd)
    second = _metric(evidence, ad_id=ad_ids[1], scope_id=scope.scope_id, cap=scope.max_spend_usd)
    plan = CandidatePlan(
        case_id=evidence.case_id,
        allocations=(
            Allocation(first.ad_id, scope.scope_id, scope.max_spend_usd / 2),
            Allocation(first.ad_id, scope.scope_id, scope.max_spend_usd / 2),
            Allocation(second.ad_id, scope.scope_id, scope.max_spend_usd / 2),
        ),
        unallocated_budget_usd=evidence.request.budget_usd - scope.max_spend_usd * 1.5,
        decision_metrics=(first, second),
        claims=(),
    )
    result = PlanValidator().validate(evidence, plan)
    assert not result.is_valid
    assert any("duplicate allocation key" in violation for violation in result.violations)
    assert any("aggregate allocation exceeds scope cap" in violation for violation in result.violations)


def test_decision_never_allocates_more_than_one_scope_cap(evidence):
    scope = next(scope for scope in evidence.scopes if scope.eligible and scope.max_spend_usd)
    ads = [ad.ad_id for ad in evidence.ads if ad.ad_source == "campaign"][:2]
    candidates = tuple(_metric(evidence, ad_id=ad, scope_id=scope.scope_id, cap=scope.max_spend_usd) for ad in ads)
    plan = DecisionEngine().decide(evidence, candidates)
    assert sum(a.allocation_usd for a in plan.allocations if a.scope_id == scope.scope_id) <= scope.max_spend_usd


def test_no_secondary_constraint_does_not_require_secondary_evidence(evidence):
    candidate = next(
        candidate
        for candidate in MetricEngine().build_candidates(evidence)
        if candidate.primary_status == "confirmed"
        and candidate.primary_value is not None
        and candidate.max_spend_usd
        and candidate.scope_id in {scope.scope_id for scope in evidence.scopes if scope.eligible}
        and candidate.ad_id in {ad.ad_id for ad in evidence.ads if ad.ad_source == "campaign"}
    )
    candidate = replace(
        candidate,
        secondary_status="pending",
        meets_secondary_limit=None,
    )
    request = replace(
        evidence.request,
        secondary_metric=None,
        secondary_operator=None,
        secondary_limit_pct=None,
    )
    unconstrained = replace(evidence, request=request)
    plan = DecisionEngine().decide(unconstrained, (candidate,))
    assert plan.allocations
    assert PlanValidator().validate(unconstrained, plan).is_valid
