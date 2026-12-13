"""Reproducible, cutoff-safe performance calculations."""

from __future__ import annotations

from collections import defaultdict

from data_access.models import CaseEvidence, EvidenceStatus, OutcomeReport, SecondaryReport

from .models import CandidateMetrics


class MetricEngine:
    """Calculates candidate metrics; it never allocates budget or writes output."""

    def build_candidates(self, evidence: CaseEvidence) -> tuple[CandidateMetrics, ...]:
        request = evidence.request
        deliveries_by_candidate: dict[tuple[str, str], list] = defaultdict(list)
        for delivery in evidence.deliveries:
            deliveries_by_candidate[(delivery.ad_id, delivery.scope_id)].append(delivery)

        scopes = {scope.scope_id: scope for scope in evidence.scopes}
        limits = self._effective_limits(evidence)
        output: list[CandidateMetrics] = []
        for (ad_id, scope_id), deliveries in sorted(deliveries_by_candidate.items()):
            outcome_records = self._latest_outcomes(evidence, {d.delivery_id for d in deliveries}, request.success_event)
            secondary_records = self._latest_secondary(evidence, {d.delivery_id for d in deliveries}, request.secondary_metric)
            outcomes, primary_status, outcome_sources = self._qualifying_outcomes(outcome_records, len(deliveries))
            secondary = self._secondary_value(
                secondary_records,
                len(deliveries),
                request.secondary_operator,
                request.secondary_limit_pct,
            )
            spend = sum(d.spend_usd for d in deliveries)
            adjustment = request.financial_terms.adjustment_for(ad_id)
            primary = self._primary_value(
                request.objective,
                outcomes,
                spend,
                request.financial_terms.contribution_for(ad_id),
                adjustment,
            )
            if primary is None and primary_status == "confirmed":
                primary_status = "unavailable"
            limit = limits.get((ad_id, scope_id))
            scope = scopes[scope_id]
            source_ids = tuple(sorted({*(d.delivery_id for d in deliveries), *outcome_sources, *secondary[4], *( (limit.limit_id,) if limit else ())}))
            output.append(CandidateMetrics(
                ad_id=ad_id,
                scope_id=scope_id,
                delivery_ids=tuple(d.delivery_id for d in deliveries),
                source_ids=source_ids,
                spend_usd=spend,
                qualifying_outcomes=outcomes,
                primary_value=primary,
                primary_status=primary_status,
                secondary_numerator=secondary[0],
                secondary_denominator=secondary[1],
                secondary_value_pct=secondary[2],
                secondary_status=secondary[3],
                meets_secondary_limit=secondary[5],
                max_spend_usd=self._minimum_cap(scope.max_spend_usd, limit.max_spend_usd if limit else None),
                remaining_capacity=limit.remaining_capacity if limit else None,
            ))
        return tuple(output)

    @staticmethod
    def _latest_outcomes(evidence: CaseEvidence, delivery_ids: set[str], event: str) -> dict[str, OutcomeReport]:
        records = [r for r in evidence.outcomes if r.delivery_id in delivery_ids and r.event == event and r.stage == "outcome"]
        return MetricEngine._latest_by_delivery(records)

    @staticmethod
    def _latest_secondary(evidence: CaseEvidence, delivery_ids: set[str], metric: str | None) -> dict[str, SecondaryReport]:
        if metric is None:
            return {}
        records = [r for r in evidence.secondary_reports if r.delivery_id in delivery_ids and r.metric == metric]
        return MetricEngine._latest_by_delivery(records)

    @staticmethod
    def _latest_by_delivery(records):
        latest = {}
        for record in records:
            existing = latest.get(record.delivery_id)
            if existing is None or (record.reported_on, record.report_id) > (existing.reported_on, existing.report_id):
                latest[record.delivery_id] = record
        return latest

    @staticmethod
    def _qualifying_outcomes(records: dict[str, OutcomeReport], expected_deliveries: int) -> tuple[int | None, EvidenceStatus, tuple[str, ...]]:
        if len(records) != expected_deliveries:
            return None, "unavailable", tuple(record.report_id for record in records.values())
        if any(record.status == "pending" for record in records.values()):
            return None, "pending", tuple(record.report_id for record in records.values())
        if any(record.status != "confirmed" or record.count is None for record in records.values()):
            return None, "unavailable", tuple(record.report_id for record in records.values())
        return sum(record.count for record in records.values() if record.count is not None), "confirmed", tuple(record.report_id for record in records.values())

    @staticmethod
    def _secondary_value(records: dict[str, SecondaryReport], expected_deliveries: int, operator: str | None, limit: float | None):
        source_ids = tuple(record.report_id for record in records.values())
        if operator is None or limit is None:
            # No guardrail was supplied. This is deliberately distinct from a
            # missing report: the decision engine may fund on confirmed primary
            # evidence, while serializer fields remain null/unavailable.
            return None, None, None, "unavailable", source_ids, None
        if len(records) != expected_deliveries:
            return None, None, None, "unavailable", source_ids, None
        if any(record.status == "pending" for record in records.values()):
            return None, None, None, "pending", source_ids, None
        if any(record.status != "confirmed" or record.numerator is None or record.denominator is None for record in records.values()):
            return None, None, None, "unavailable", source_ids, None
        numerator = sum(record.numerator for record in records.values() if record.numerator is not None)
        denominator = sum(record.denominator for record in records.values() if record.denominator is not None)
        if denominator == 0:
            return numerator, denominator, None, "unavailable", source_ids, None
        value = 100 * numerator / denominator
        return numerator, denominator, value, "confirmed", source_ids, MetricEngine._compare(value, operator, limit)

    @staticmethod
    def _compare(value: float, operator: str, limit: float) -> bool:
        operations = {"<=": lambda: value <= limit, "<": lambda: value < limit, ">=": lambda: value >= limit, ">": lambda: value > limit, "=": lambda: value == limit}
        if operator not in operations:
            raise ValueError(f"Unsupported secondary operator: {operator}")
        return operations[operator]()

    @staticmethod
    def _primary_value(objective: str, outcomes: int | None, spend: float, outcome_value: float | None, adjustment: float | None):
        if outcomes is None:
            return None
        if objective == "cost_per_outcome":
            return None if outcomes == 0 else spend / outcomes
        if objective == "max_confirmed_outcomes":
            return outcomes
        if objective == "net_value":
            if outcome_value is None or adjustment is None:
                return None
            return outcomes * (outcome_value - adjustment) - spend
        raise ValueError(f"Unsupported objective: {objective}")

    @staticmethod
    def _effective_limits(evidence: CaseEvidence):
        latest = {}
        for limit in evidence.ad_limits:
            key = (limit.ad_id, limit.scope_id)
            current = latest.get(key)
            if current is None or (limit.effective_on, limit.reported_on, limit.limit_id) > (current.effective_on, current.reported_on, current.limit_id):
                latest[key] = limit
        return latest

    @staticmethod
    def _minimum_cap(*caps: float | None) -> float | None:
        values = [cap for cap in caps if cap is not None]
        return min(values) if values else None
