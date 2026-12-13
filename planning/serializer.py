"""Pure conversion of validated plans into the published CSV row contract."""

from __future__ import annotations

import json
import re

from data_access.models import CaseEvidence

from .insights import build_comparisons, build_creative_recommendations
from .edi import assess as assess_edi, rationale as edi_rationale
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
        proposed = self._proposed_test(evidence, plan)
        if proposed is not None and not any(item.get("status") == "proposed" for item in comparisons):
            comparisons.append(proposed)
        recommendations, creative_refs = build_creative_recommendations(evidence)
        if not self._requests_creative_guidance(evidence.request.question):
            recommendations, creative_refs = [], []
        elif proposed is not None and not recommendations:
            # Carry the explicitly requested test treatment into a concise
            # creative brief, rather than emitting an unrelated video edit.
            match = re.search(r"ad_\d+", proposed["arms"][0])
            base_id = match.group(0) if match else None
            base_ad = next((ad for ad in evidence.ads if ad.ad_id == base_id and ad.ad_source == "campaign"), None)
            if base_ad is not None:
                recommendations.append({
                    "ad_variant_id": base_id,
                    "element": proposed["varied"][0].lower(),
                    "proposed_change": proposed["arms"][1].split(" with ", 1)[-1].rstrip("."),
                    "reference": (base_ad.ad_copy or "")[:180] or None,
                })
                creative_refs.append(base_id)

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

        # Keep EDI's leader and completeness counts aligned with the exact
        # eligible campaign metrics exposed in decision_metrics_json. Using the
        # unfiltered plan metrics here can cite a peer/ineligible placement as
        # the "best" candidate even though that candidate is absent from output.
        edi_candidates = tuple(
            metric for metric in plan.decision_metrics
            if metric.scope_id in eligible_scope_ids and metric.ad_id in campaign_ad_ids
        )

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
            "rationale": edi_rationale(assess_edi(
                candidates=edi_candidates,
                plan=plan,
                objective=evidence.request.objective,
                has_secondary_constraint=evidence.request.has_secondary_constraint,
            )),
        }


    @staticmethod
    def _requests_creative_guidance(question: str) -> bool:
        text = question.lower()
        return any(term in text for term in (
            "creative", "opening", "video", "image", "still", "copy",
            "headline", "cta", "framing", "sentence", "message", "shot",
        ))

    @staticmethod
    def _proposed_test(evidence, plan) -> dict | None:
        """Create a controlled follow-up only when the request explicitly asks for one."""
        question = evidence.request.question
        lower = question.lower()
        asks_for_test = any(term in lower for term in (
            "propose a", "propose an", "propose one", "follow-up", "follow up",
            "testable sentence", "test next", "future test", "controlled test",
            "experiment", "test of the", "specify a follow-up",
            "recommend a single opening edit",
        ))
        if not asks_for_test:
            return None

        funded = sorted(plan.allocations, key=lambda a: (-a.allocation_usd, a.ad_id, a.scope_id))
        campaign_ads = {ad.ad_id: ad for ad in evidence.ads if ad.ad_source == "campaign"}
        base_ad_id = funded[0].ad_id if funded else None
        if base_ad_id not in campaign_ads:
            video_delivery_ids = {segment.delivery_id for segment in evidence.video_segments}
            delivery_ads = {d.delivery_id: d.ad_id for d in evidence.deliveries}
            candidates = sorted({delivery_ads[d] for d in video_delivery_ids if d in delivery_ads and delivery_ads[d] in campaign_ads})
            base_ad_id = candidates[0] if candidates else (sorted(campaign_ads)[0] if campaign_ads else None)
        if base_ad_id is None:
            return None

        if any(term in lower for term in ("opening", "video", "shot", "timestamp")):
            varied, treatment = ["Opening scene"], "the strongest observed later segment moved into the opening"
        elif any(term in lower for term in ("verification", "verify", "expected output")):
            varied, treatment = ["Wording of the verification instruction"], "a sentence that names the expected-output verification step"
        elif "delivery" in lower:
            varied, treatment = ["Approved delivery message"], "an approved first-order delivery message"
        elif any(term in lower for term in ("starter test", "starter tests", "run the tests")):
            varied, treatment = ["Starter-test instruction"], "an explicit instruction to run the assigned starter tests before submitting"
        elif any(term in lower for term in ("framing", "cup", "still")):
            varied, treatment = ["Product framing"], "a matched still that changes only the product framing"
        elif any(term in lower for term in ("sentence", "copy", "wording")):
            varied, treatment = ["Primary ad copy"], "a revised sentence that makes the requested action explicit"
        else:
            varied, treatment = ["One creative element specified in the request"], "one clearly isolated creative change"

        result = {
            "status": "proposed",
            "comparison_id": None,
            "arms": [f"A: current {base_ad_id} creative", f"B: {base_ad_id} with {treatment}"],
            "varied": varied,
            "held_fixed": ["Audience", "placement", "offer", "CTA", "delivery dates", "media spend per arm"],
            "decision_rule": (
                f"Switch to B only if it improves {evidence.request.objective} and "
                f"{evidence.request.secondary_metric} remains within "
                f"{evidence.request.secondary_operator} {evidence.request.secondary_limit_pct}%. "
                "Keep A if the result is inconclusive."
            ),
        }
        if any(term in lower for term in ("opening", "video", "shot")):
            result["held_fixed"] = ["Audience", "copy", "CTA", "offer", "placement", "delivery dates"]
        if any(term in lower for term in ("verification", "verify")):
            result["held_fixed"] = ["Opening line", "video", "download CTA", "assigned workflow", "audience", "dates", "media budget per arm"]

        price_match = re.search(r"\$\s*(\d+(?:\.\d+)?)\s*(?:of media\s*)?(?:for each arm|per arm|[- ]per[- ]arm minimum)", question, re.I)
        if price_match:
            per_arm = float(price_match.group(1))
            available = round(max(0.0, evidence.request.budget_usd - sum(a.allocation_usd for a in plan.allocations)), 2)
            result.update({"estimated_cost_usd": round(per_arm * 2, 2), "available_for_test_usd": available, "fits_budget": available >= per_arm * 2})
        return result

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
