
from pathlib import Path
from data_access import EvidenceRepository

dataset = Path(__file__).resolve().parent.parent / "dataset"
repo = EvidenceRepository(dataset)

evidence = repo.get_case_evidence(
    case_id="case_71",
    campaign_id="campaign_25",
    as_of="2026-07-16",
)

print("\n=== A/B TEST ARMS ===")
for arm in evidence.ab_test_arms:
    print({
        "comparison_id": arm.comparison_id,
        "arm_id": arm.arm_id,
        "delivery_id": arm.delivery_id,
        "assignment_method": arm.assignment_method,
        "changed_element": arm.changed_element,
        "held_fixed": arm.held_fixed,
        "reported_on": arm.reported_on,
    })

print("\n=== VIDEO SEGMENTS ===")
for segment in evidence.video_segments:
    print({
        "segment_report_id": segment.segment_report_id,
        "delivery_id": segment.delivery_id,
        "start_ms": segment.segment_start_ms,
        "end_ms": segment.segment_end_ms,
        "playbacks_at_start": segment.playbacks_at_start,
        "playbacks_at_end": segment.playbacks_at_end,
        "cta_clicks": segment.cta_clicks,
        "reported_on": segment.reported_on,
    })

print("\n=== SOURCE REGISTRY ===")
print(type(evidence).__name__)

print("\n=== AD CATALOG ===")
for ad in evidence.ads:
    if ad.ad_id in {"ad_200", "ad_201"}:
        print({
            "ad_id": ad.ad_id,
            "ad_copy": ad.ad_copy,
            "cta": ad.cta,
            "media_path": ad.media_path,
            "ad_source": ad.ad_source,
            "brand": ad.brand,
        })
