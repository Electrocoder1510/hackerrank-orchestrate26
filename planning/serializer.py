"""Pure conversion of validated plans into the published CSV row contract."""

from __future__ import annotations

import json

from data_access.models import CaseEvidence

from .insights import build_comparisons, build_creative_recommendations
from .models import ValidationResult
from .source_registry import SourceRegistry


OUTPUT_COLUMNS = (
    "case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
    "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale",
)


class OutputSerializer:
    def serialize(self, evidence: CaseEvidence, result: ValidationResult) -> dict[str, str | float]:
        if not result.is_valid:
            raise ValueError("Cannot serialize an invalid plan: " + "; ".join(result.violations))

        plan = result.plan
        metrics = []
        refs = [
            {
                "source_id": evidence.request.source_id,
                "detail": "Decision request and cutoff.",
            }
        ]

        # Report only placements that are actually eligible for this case and
        # belong to the client's campaign. Peer and ineligible-scope metrics can
        # be useful as context during research, but must not appear as rollout
        # decision candidates in the submitted plan.
        eligible_scope_ids = {
            scope.scope_id for scope in evidence.scopes if scope.eligible
        }
        campaign_ad_ids = {
            ad.ad_id for ad in evidence.ads
            if ad.ad_source == "campaign"
        }

        for metric in plan.decision_metrics:
            if metric.scope_id not in eligible_scope_ids or metric.ad_id not in campaign_ad_ids:
                continue
            metrics.append({
                "ad_variant_id": metric.ad_id,
                "scope": {"scope_id": metric.scope_id},
                "spend_usd": metric.spend_usd,
                "qualifying_outcomes": metric.qualifying_outcomes,
                "primary": {
                    "name": evidence.request.objective,
                    "value": metric.primary_value,
                    "unit": self._primary_unit(evidence.request.objective),
                    "status": metric.primary_status,
                },
                "secondary": {
                    "name": evidence.request.secondary_metric,
                    "value": metric.secondary_value_pct,
                    "unit": "percent",
                    "status": metric.secondary_status,
                    "operator": evidence.request.secondary_operator,
                    "limit": evidence.request.secondary_limit_pct,
                    "meets_limit": metric.meets_secondary_limit,
                },
            })
            refs.extend(
                {
                    "source_id": source_id,
                    "detail": f"Supports {metric.ad_id} in {metric.scope_id}.",
                }
                for source_id in metric.source_ids
            )

        comparisons, comparison_refs = build_comparisons(evidence)
        recommendations, creative_refs = build_creative_recommendations(evidence)

        refs.extend(
            {
                "source_id": source_id,
                "detail": "Supports the reported A/B comparison.",
            }
            for source_id in comparison_refs
        )
        refs.extend(
            {
                "source_id": source_id,
                "detail": "Supports the timestamp-based creative recommendation.",
            }
            for source_id in creative_refs
        )

        refs.append({
            "source_id": evidence.campaign_brief.source_id,
            "detail": "Campaign brief.",
        })

        serialized_refs = self._deduplicate_refs(refs)
        registry = SourceRegistry.from_evidence(evidence)
        invalid_refs = []
        for ref in serialized_refs:
            source_id = ref["source_id"]
            entry = registry._entries.get(source_id)
            claim_status = entry.status if entry is not None and entry.status is not None else "derived"
            error = registry.validate_reference(source_id, claim_status)
            if error:
                invalid_refs.append(error)
        if invalid_refs:
            raise ValueError("Invalid serialized evidence references: " + "; ".join(invalid_refs))

        return {
            "case_id": plan.case_id,
            "allocations_json": self._json([
                {
                    "ad_variant_id": a.ad_id,
                    "scope": {"scope_id": a.scope_id},
                    "allocation_usd": a.allocation_usd,
                }
                for a in plan.allocations
            ]),
            "unallocated_budget_usd": plan.unallocated_budget_usd,
            "decision_metrics_json": self._json(metrics),
            "creative_recommendations_json": self._json(recommendations),
            "comparisons_json": self._json(comparisons),
            "evidence_refs_json": self._json(serialized_refs),
            "rationale": (
                "Deterministic allocation based on confirmed eligible evidence "
                "and the secondary metric limit. Comparisons and creative tests "
                "are grounded in cutoff-filtered evidence."
            ),
        }

    @staticmethod
    def _json(value: object) -> str:
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

    @staticmethod
    def _primary_unit(objective: str) -> str:
        return (
            "USD"
            if objective in {"cost_per_outcome", "net_value"}
            else "count"
        )

    @staticmethod
    def _deduplicate_refs(refs: list[dict[str, str]]) -> list[dict[str, str]]:
        seen: set[str] = set()
        return [
            ref for ref in refs
            if not (ref["source_id"] in seen or seen.add(ref["source_id"]))
        ]
