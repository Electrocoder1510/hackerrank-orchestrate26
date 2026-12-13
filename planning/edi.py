"""Evidence-to-Dollar Intelligence (EDI): transparent, deterministic decision diagnostics.

Scores here measure evidence completeness, not statistical confidence or probability.
Historical efficiency is a descriptive proxy, not a causal estimate of incremental return.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import CandidateMetrics, CandidatePlan


@dataclass(frozen=True)
class EDIReport:
    evidence_score: int
    evidence_tier: str
    candidate_count: int
    primary_confirmed: int
    secondary_confirmed: int
    top_candidate: str | None
    efficiency_label: str | None
    efficiency_value: float | None
    holdback_usd: float
    holdback_reason: str


def _efficiency(objective: str, candidate: CandidateMetrics) -> tuple[str, float] | None:
    if candidate.spend_usd <= 0 or candidate.primary_value is None or candidate.primary_status != "confirmed":
        return None
    if objective == "cost_per_outcome":
        if candidate.primary_value <= 0:
            return None
        return ("observed cost per outcome (USD)", float(candidate.primary_value))
    if objective == "max_confirmed_outcomes":
        return ("confirmed outcomes per observed USD", float(candidate.primary_value) / candidate.spend_usd)
    if objective == "net_value":
        return ("observed net value per observed USD", float(candidate.primary_value) / candidate.spend_usd)
    return None


def assess(candidates: tuple[CandidateMetrics, ...], plan: CandidatePlan, objective: str, has_secondary_constraint: bool) -> EDIReport:
    total = len(candidates)
    primary = sum(c.primary_status == "confirmed" for c in candidates)
    secondary = sum(c.secondary_status == "confirmed" for c in candidates)
    primary_rate = primary / total if total else 0.0
    secondary_rate = secondary / total if total and has_secondary_constraint else 1.0
    score = round(100 * (0.65 * primary_rate + 0.35 * secondary_rate))
    tier = "strong" if score >= 80 else "moderate" if score >= 50 else "limited"

    ranked = []
    for candidate in candidates:
        efficiency = _efficiency(objective, candidate)
        if efficiency is None:
            continue
        label, value = efficiency
        # Lower CPA is better; higher value/outcomes per dollar is better.
        rank = value if objective == "cost_per_outcome" else -value
        ranked.append((rank, candidate.scope_id, candidate.ad_id, label, value))
    ranked.sort()
    top = ranked[0] if ranked else None

    holdback = max(0.0, float(plan.unallocated_budget_usd))
    if holdback <= 0.005:
        reason = "No budget held back; the request budget was allocated within supported caps."
    elif not candidates:
        reason = "Budget held back because no delivery-backed candidate evidence was available."
    elif not ranked:
        reason = "Budget held back because no candidate had confirmed, usable primary performance evidence."
    elif any(c.max_spend_usd is None for c in candidates):
        reason = "Budget held back where spend caps or remaining capacity were missing or insufficient."
    else:
        reason = "Budget held back rather than forcing spend beyond evidence-backed eligibility, guardrails, or capacity."
    return EDIReport(
        evidence_score=score,
        evidence_tier=tier,
        candidate_count=total,
        primary_confirmed=primary,
        secondary_confirmed=secondary,
        top_candidate=f"{top[2]} in {top[1]}" if top else None,
        efficiency_label=top[3] if top else None,
        efficiency_value=top[4] if top else None,
        holdback_usd=round(holdback, 2),
        holdback_reason=reason,
    )


def rationale(report: EDIReport) -> str:
    parts = [
        f"EDI evidence completeness: {report.evidence_score}/100 ({report.evidence_tier}); "
        f"{report.primary_confirmed}/{report.candidate_count} candidates have confirmed primary evidence."
    ]
    if report.efficiency_label and report.top_candidate:
        parts.append(
            f"Best observed efficiency: {report.top_candidate} at "
            f"{report.efficiency_value:.4f} {report.efficiency_label}. "
            "This is a historical descriptive proxy, not a causal or incremental-return estimate."
        )
    else:
        parts.append("No defensible observed-efficiency leader could be calculated from confirmed data.")
    parts.append(f"Budget held back: ${report.holdback_usd:.2f}. {report.holdback_reason}")
    parts.append("The evidence score measures data completeness only; it is not statistical confidence.")
    return " ".join(parts)
