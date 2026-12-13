"""Case-local, deterministic evidence-reference validation."""

from __future__ import annotations

from dataclasses import dataclass

from data_access.models import CaseEvidence, EvidenceStatus


@dataclass(frozen=True)
class SourceEntry:
    source_id: str
    kind: str
    status: EvidenceStatus | None
    valid: bool
    reason: str | None


class SourceRegistry:
    """The source IDs that may be cited by a single CaseEvidence bundle."""

    def __init__(self, entries: dict[str, SourceEntry], metric_context: dict[str, tuple[str, str, str, str | None]]) -> None:
        self._entries = entries
        self._metric_context = metric_context

    @classmethod
    def from_evidence(cls, evidence: CaseEvidence) -> "SourceRegistry":
        entries: dict[str, SourceEntry] = {}
        metric_context: dict[str, tuple[str, str, str, str | None]] = {}
        delivery_context: dict[str, tuple[str, str]] = {}
        cutoff = evidence.as_of

        def add(source_id: str, kind: str, *, status: EvidenceStatus | None = None, valid: bool = True, reason: str | None = None) -> None:
            if source_id in entries:
                # A comparison can have several arm/delivery rows; it remains one
                # citation source only when every constituent record is valid.
                prior = entries[source_id]
                if (
                    not valid 
                    or prior.kind != kind
                    or prior.status != status
                ):
                    entries[source_id] = SourceEntry(source_id, kind, status,False, reason or "conflicting duplicate source reference")
                return 
            entries[source_id] = SourceEntry(source_id, kind, status, valid, reason)

        request_valid = (
            evidence.request.case_id == evidence.case_id
            and evidence.request.campaign_id == evidence.campaign_id
            and evidence.request.as_of == evidence.as_of
        )
        add(
            evidence.request.source_id,
            "request",
            valid=request_valid,
            reason="request does not match the evidence case, campaign, or cutoff" if not request_valid else None,
        )
        add(
            evidence.campaign_brief.source_id,
            "campaign_brief",
            valid=evidence.campaign_brief.campaign_id == evidence.campaign_id,
            reason="campaign brief belongs to another campaign" if evidence.campaign_brief.campaign_id != evidence.campaign_id else None,
        )

        valid_scopes = set()
        for scope in evidence.scopes:
            valid = scope.case_id == evidence.case_id
            add(scope.scope_id, "scope", valid=valid, reason="scope belongs to another case" if not valid else None)
            if valid:
                valid_scopes.add(scope.scope_id)

        valid_ads = set()
        for ad in evidence.ads:
            valid = ad.campaign_id == evidence.campaign_id
            add(ad.ad_id, "ad", valid=valid, reason="ad belongs to another campaign" if not valid else None)
            if valid:
                valid_ads.add(ad.ad_id)

        valid_deliveries = set()
        for delivery in evidence.deliveries:
            valid = delivery.scope_id in valid_scopes and delivery.ad_id in valid_ads and delivery.delivery_date <= cutoff
            add(delivery.delivery_id, "delivery", valid=valid, reason="delivery is outside the case, campaign, or cutoff" if not valid else None)
            if valid:
                delivery_context[delivery.delivery_id] = (delivery.ad_id, delivery.scope_id)
                metric_context[delivery.delivery_id] = ("delivery", delivery.ad_id, delivery.scope_id, delivery.delivery_id)
                valid_deliveries.add(delivery.delivery_id)

        for report in evidence.outcomes:
            valid, reason = _report_valid(report.delivery_id, report.reported_on, cutoff, valid_deliveries)
            add(report.report_id, "outcome_report", status=report.status, valid=valid, reason=reason)

            if valid:
                ad_id, scope_id = delivery_context[report.delivery_id]
                metric_context[report.report_id] = (
                    "outcome_report", ad_id, scope_id, report.delivery_id
                )
        for report in evidence.secondary_reports:
            valid, reason = _report_valid(report.delivery_id, report.reported_on, cutoff, valid_deliveries)
            add(report.report_id, "secondary_report", status=report.status, valid=valid, reason=reason)

            if valid:
                ad_id, scope_id = delivery_context[report.delivery_id]
                metric_context[report.report_id] = (
                    "secondary_report", ad_id, scope_id, report.delivery_id
                )
        for limit in evidence.ad_limits:
            valid = limit.scope_id in valid_scopes and limit.ad_id in valid_ads and limit.reported_on <= cutoff and limit.effective_on <= cutoff
            add(limit.limit_id, "ad_limit", valid=valid, reason="ad limit is outside the case, campaign, or cutoff" if not valid else None)

            if valid:
                metric_context[limit.limit_id] = (
                    "ad_limit", limit.ad_id, limit.scope_id, None
                )
        for arm in evidence.ab_test_arms:
            valid = arm.delivery_id in valid_deliveries and arm.reported_on <= cutoff
            add(arm.comparison_id, "ab_test", valid=valid, reason="A/B comparison is outside the case or cutoff" if not valid else None)
        for segment in evidence.video_segments:
            valid = segment.delivery_id in valid_deliveries and segment.reported_on <= cutoff
            add(segment.segment_report_id, "video_segment", valid=valid, reason="video segment is outside the case or cutoff" if not valid else None)
        return cls(entries, metric_context)

    def validate_reference(self, source_id: object, claim_status: str) -> str | None:
        if not isinstance(source_id, str) or not source_id or source_id != source_id.strip():
            return "malformed source reference"
        entry = self._entries.get(source_id)
        if entry is None:
            return f"unknown source reference: {source_id}"
        if not entry.valid:
            return f"invalid source reference {source_id}: {entry.reason}"
        if entry.status == "pending" and claim_status != "pending":
            return f"pending source cited as {claim_status}: {source_id}"
        if entry.status == "unavailable" and claim_status not in {"unavailable", "pending"}:
            return f"unavailable source cited as {claim_status}: {source_id}"
        return None

    def validate_metric(self, metric) -> list[str]:
        errors = []
        key = f"{metric.ad_id}/{metric.scope_id}"

        if not metric.delivery_ids:
            return [f"metric has no delivery references: {key}"]

        if len(set(metric.delivery_ids)) != len(metric.delivery_ids):
            errors.append(f"duplicate delivery reference in metric: {key}")

        delivery_ids = set(metric.delivery_ids)

        for delivery_id in metric.delivery_ids:
            context = self._metric_context.get(delivery_id)

            if context is None:
                errors.append(f"unknown metric delivery reference: {delivery_id}")
                continue

            kind, ad_id, scope_id, _ = context

            if kind != "delivery":
                errors.append(f"metric reference is not a delivery: {delivery_id}")
            elif (ad_id, scope_id) != (metric.ad_id, metric.scope_id):
                errors.append(
                    f"delivery does not belong to metric ad/scope: {delivery_id}"
                )

        if len(set(metric.source_ids)) != len(metric.source_ids):
            errors.append(f"duplicate source reference in metric: {key}")

        source_id_set = set(metric.source_ids)
        for delivery_id in delivery_ids:
            if delivery_id not in source_id_set:
                errors.append(f"metric delivery missing from source IDs: {delivery_id}")

        for source_id in metric.source_ids:
            entry = self._entries.get(source_id) if isinstance(source_id, str) else None

            claim_status = (
                entry.status
                if entry is not None and entry.status is not None
                else "derived"
            )

            error = self.validate_reference(source_id, claim_status)

            if error:
                errors.append(error)
                continue

            context = self._metric_context.get(source_id)

            if context is None:
                errors.append(f"source is not valid for metric evidence: {source_id}")
                continue

            kind, ad_id, scope_id, delivery_id = context

            if (ad_id, scope_id) != (metric.ad_id, metric.scope_id):
                errors.append(
                    f"source belongs to another metric ad/scope: {source_id}"
                )
            elif kind in {"delivery", "outcome_report", "secondary_report"}:
                if delivery_id not in delivery_ids:
                    errors.append(
                        f"source is not linked to metric deliveries: {source_id}"
                    )
            elif kind != "ad_limit":
                errors.append(f"unsupported metric source type: {source_id}")

        return errors


def _report_valid(delivery_id: str, reported_on: str, cutoff: str, valid_deliveries: set[str]) -> tuple[bool, str | None]:
    if delivery_id not in valid_deliveries:
        return False, "report delivery is outside the case or campaign"
    if reported_on > cutoff:
        return False, "report was published after as_of"
    return True, None
