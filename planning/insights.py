
"""Evidence-grounded A/B comparisons and creative recommendations."""

from __future__ import annotations

from collections import defaultdict

from data_access.models import CaseEvidence, Delivery


def _latest_by_delivery(records):
    latest = {}

    for record in records:
        current = latest.get(record.delivery_id)

        if current is None or (
            record.reported_on,
            record.report_id,
        ) > (
            current.reported_on,
            current.report_id,
        ):
            latest[record.delivery_id] = record

    return latest


def _fmt(value, unit=""):
    if value is None:
        return "unavailable"

    if isinstance(value, float):
        return f"{value:.2f}{unit}"

    return f"{value}{unit}"


def _primary_result(evidence, deliveries, outcomes):
    request = evidence.request
    ids = {d.delivery_id for d in deliveries}

    records = _latest_by_delivery([
        r for r in evidence.outcomes
        if r.delivery_id in ids
        and r.event == request.success_event
        and r.stage == "outcome"
    ])

    if len(records) != len(deliveries):
        return None, "unavailable", None

    if any(r.status == "pending" for r in records.values()):
        return None, "pending", None

    if any(
        r.status != "confirmed" or r.count is None
        for r in records.values()
    ):
        return None, "unavailable", None

    total_outcomes = sum(r.count for r in records.values())
    spend = sum(d.spend_usd for d in deliveries)

    if request.objective == "cost_per_outcome":
        value = spend / total_outcomes if total_outcomes else None

    elif request.objective == "max_confirmed_outcomes":
        value = total_outcomes

    elif request.objective == "net_value":
        value = 0.0
        ads_by_id = {a.ad_id: a for a in evidence.ads}

        for delivery in deliveries:
            ad = ads_by_id.get(delivery.ad_id)

            if ad is None:
                return None, "unavailable", None

            contribution = request.financial_terms.contribution_for(
                ad.ad_id
            )
            adjustment = request.financial_terms.adjustment_for(
                ad.ad_id
            )

            if contribution is None or adjustment is None:
                return None, "unavailable", None

            report = records[delivery.delivery_id]

            value += (
                report.count * (contribution - adjustment)
                - delivery.spend_usd
            )

    else:
        return None, "unavailable", None

    return (
        value,
        "confirmed" if value is not None else "unavailable",
        total_outcomes,
    )


def _secondary_result(evidence, deliveries):
    request = evidence.request

    if not request.has_secondary_constraint:
        return None, None, None, "unavailable", None

    ids = {d.delivery_id for d in deliveries}

    records = _latest_by_delivery([
        r for r in evidence.secondary_reports
        if r.delivery_id in ids
        and r.metric == request.secondary_metric
    ])

    if len(records) != len(deliveries):
        return None, None, None, "unavailable", None

    if any(r.status == "pending" for r in records.values()):
        return None, None, None, "pending", None

    if any(
        r.status != "confirmed"
        or r.numerator is None
        or r.denominator is None
        for r in records.values()
    ):
        return None, None, None, "unavailable", None

    numerator = sum(r.numerator for r in records.values())
    denominator = sum(r.denominator for r in records.values())

    if denominator == 0:
        return numerator, denominator, None, "unavailable", None

    value = numerator / denominator * 100

    operators = {
        "<=": lambda: value <= request.secondary_limit_pct,
        "<": lambda: value < request.secondary_limit_pct,
        ">=": lambda: value >= request.secondary_limit_pct,
        ">": lambda: value > request.secondary_limit_pct,
        "=": lambda: value == request.secondary_limit_pct,
    }

    meets = (
        operators[request.secondary_operator]()
        if request.secondary_operator in operators
        else None
    )

    return numerator, denominator, value, "confirmed", meets


def build_comparisons(evidence):
    """Build descriptive completed comparisons from cutoff-filtered evidence."""

    grouped = defaultdict(list)

    for arm in evidence.ab_test_arms:
        grouped[arm.comparison_id].append(arm)

    deliveries_by_id = {
        d.delivery_id: d
        for d in evidence.deliveries
    }

    comparisons = []
    source_refs = []

    generic_descriptions = {
        (
            "The planned comparison changed the presentation. "
            "Use the ad catalog and the delivery playback window "
            "to verify the treatment."
        )
    }

    for comparison_id, arms in sorted(grouped.items()):
        arm_names = sorted({
            arm.arm_id
            for arm in arms
        })

        if len(arm_names) < 2:
            continue

        # Do not present generic placeholder text as an identified
        # experimental treatment.
        varied = sorted({
            arm.changed_element
            for arm in arms
            if arm.changed_element
            and arm.changed_element not in generic_descriptions
        })

        if not varied:
            varied = [
                "Presentation; specific treatment not identified "
                "in available records."
            ]

        held_fixed = sorted({
            arm.held_fixed
            for arm in arms
            if arm.held_fixed
        })

        findings = []
        all_arm_results_available = True

        for arm_id in arm_names:
            arm_records = [
                a for a in arms
                if a.arm_id == arm_id
            ]

            arm_deliveries = [
                deliveries_by_id[a.delivery_id]
                for a in arm_records
                if a.delivery_id in deliveries_by_id
            ]

            if not arm_deliveries:
                all_arm_results_available = False

                findings.append(
                    f"{arm_id}: no matching delivery evidence."
                )
                continue

            primary, primary_status, outcomes = _primary_result(
                evidence,
                arm_deliveries,
                None,
            )

            (
                numerator,
                denominator,
                secondary,
                secondary_status,
                meets,
            ) = _secondary_result(
                evidence,
                arm_deliveries,
            )

            spend = sum(
                d.spend_usd
                for d in arm_deliveries
            )

            delivery_names = ", ".join(
                d.delivery_id
                for d in arm_deliveries
            )

            if (
                primary_status != "confirmed"
                or secondary_status not in (
                    "confirmed",
                    "unavailable",
                )
            ):
                all_arm_results_available = False

            primary_unit = (
                "USD"
                if evidence.request.objective in (
                    "cost_per_outcome",
                    "net_value",
                )
                else "outcomes"
            )

            primary_text = (
                f"{_fmt(primary, ' ' + primary_unit)} "
                f"({primary_status})"
            )

            outcome_text = (
                str(outcomes)
                if outcomes is not None
                else "unavailable"
            )

            if secondary_status == "confirmed":
                if meets is True:
                    limit_result = "passed limit"
                elif meets is False:
                    limit_result = "failed limit"
                else:
                    limit_result = "limit status unavailable"

                secondary_text = (
                    f"{_fmt(secondary, '%')} "
                    f"({numerator}/{denominator}; "
                    f"{limit_result})"
                )
            else:
                secondary_text = secondary_status

            findings.append(
                f"{arm_id} [{delivery_names}]: "
                f"spend ${spend:.2f}; "
                f"qualifying outcomes {outcome_text}; "
                f"primary {primary_text}; "
                f"secondary {secondary_text}."
            )

            # Collect source identifiers associated with this arm.
            for record in arm_records:
                # arm_id is a label inside the comparison, not a registered
                # evidence source. Cite the comparison and its underlying delivery.
                source_refs.extend([
                    record.comparison_id,
                    record.delivery_id,
                ])

            delivery_ids = {
                d.delivery_id
                for d in arm_deliveries
            }

            for report in evidence.outcomes:
                if (
                    report.delivery_id in delivery_ids
                    and report.event == evidence.request.success_event
                ):
                    source_refs.append(report.report_id)

            for report in evidence.secondary_reports:
                if (
                    report.delivery_id in delivery_ids
                    and report.metric == evidence.request.secondary_metric
                ):
                    source_refs.append(report.report_id)

        comparisons.append({
            "status": (
                "analyzed"
                if all_arm_results_available
                else "pending"
            ),
            "comparison_id": comparison_id,
            "arms": arm_names,
            "varied": varied,
            "held_fixed": held_fixed,
            "finding": " ".join(findings),
        })

    return comparisons, source_refs


def _timestamp(milliseconds):
    """Format a video timestamp while retaining millisecond precision."""

    total_ms = max(0, milliseconds)

    minutes, remainder = divmod(total_ms, 60_000)
    seconds, millis = divmod(remainder, 1000)

    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


def build_creative_recommendations(evidence):
    """Suggest timestamp-grounded video tests without inventing scene content."""

    deliveries_by_id = {
        d.delivery_id: d
        for d in evidence.deliveries
    }

    ads_by_id = {
        a.ad_id: a
        for a in evidence.ads
    }

    segments_by_ad = defaultdict(list)

    for segment in evidence.video_segments:
        delivery = deliveries_by_id.get(segment.delivery_id)

        if delivery is None or segment.playbacks_at_start <= 0:
            continue

        if segment.playbacks_at_end < 0:
            continue

        retention = (
            segment.playbacks_at_end
            / segment.playbacks_at_start
        )

        segments_by_ad[delivery.ad_id].append(
            (retention, segment)
        )

    recommendations = []
    source_refs = []

    for ad_id, segments in sorted(segments_by_ad.items()):

        question = evidence.request.question.lower()
        if not any(term in question for term in ("video", "opening", "shot", "timestamp", "segment", "playback")):
            continue
        if len(segments) < 2:
            continue

        # Prefer the direct CTA response rate when click telemetry exists.
        def segment_score(item):
            retention, segment = item
            click_rate = (
                segment.cta_clicks / segment.playbacks_at_start
                if segment.cta_clicks is not None and segment.playbacks_at_start > 0
                else None
            )
            return (click_rate if click_rate is not None else retention, segment.playbacks_at_start, segment.segment_report_id)

        best_retention, best_segment = max(segments, key=segment_score)

        ad = ads_by_id.get(ad_id)

        if ad is None:
            continue

        recommendations.append({
            "ad_variant_id": ad_id,
            "element": "video opening",
            "proposed_change": (
                "Test featuring this higher-retention segment earlier "
                "in the video while keeping the existing copy and CTA fixed."
            ),
            "reference": (
                f"{_timestamp(best_segment.segment_start_ms)}–"
                f"{_timestamp(best_segment.segment_end_ms)}"
            ),
        })

        source_refs.extend([
            best_segment.segment_report_id,
            best_segment.delivery_id,
        ])

    return recommendations, source_refs
