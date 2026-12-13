from planning.edi import assess, rationale
from planning.models import Allocation, CandidateMetrics, CandidatePlan


def candidate(ad_id="ad_1", primary_status="confirmed", secondary_status="confirmed", value=2.0, spend=100.0, cap=500.0):
    return CandidateMetrics(
        ad_id=ad_id,
        scope_id="scope_1",
        delivery_ids=("delivery_1",),
        source_ids=("delivery_1",),
        spend_usd=spend,
        qualifying_outcomes=50 if primary_status == "confirmed" else None,
        primary_value=value if primary_status == "confirmed" else None,
        primary_status=primary_status,
        secondary_numerator=1 if secondary_status == "confirmed" else None,
        secondary_denominator=10 if secondary_status == "confirmed" else None,
        secondary_value_pct=10.0 if secondary_status == "confirmed" else None,
        secondary_status=secondary_status,
        meets_secondary_limit=True if secondary_status == "confirmed" else None,
        max_spend_usd=cap,
        remaining_capacity=None,
    )


def plan(unallocated=75.0):
    return CandidatePlan(
        case_id="case_1",
        allocations=(Allocation("ad_1", "scope_1", 25.0),),
        unallocated_budget_usd=unallocated,
        decision_metrics=(),
        claims=(),
    )


def test_edi_scores_completeness_and_never_calls_it_statistical_confidence():
    report = assess((candidate(), candidate("ad_2", primary_status="pending", secondary_status="unavailable")), plan(), "cost_per_outcome", True)
    assert report.evidence_score == 50
    assert report.evidence_tier == "moderate"
    text = rationale(report).lower()
    assert "data completeness" in text
    assert "not statistical confidence" in text


def test_edi_reports_holdback_and_observed_efficiency_caveat():
    report = assess((candidate(),), plan(), "max_confirmed_outcomes", False)
    text = rationale(report)
    assert report.holdback_usd == 75.0
    assert report.top_candidate == "ad_1 in scope_1"
    assert "not a causal" in text
    assert "Budget held back: $75.00" in text


def test_edi_handles_no_confirmed_candidates():
    report = assess((candidate(primary_status="pending", secondary_status="pending"),), plan(), "net_value", True)
    assert report.top_candidate is None
    assert report.evidence_score == 0
    assert "no candidate had confirmed" in report.holdback_reason
