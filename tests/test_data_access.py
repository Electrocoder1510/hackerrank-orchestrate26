from pathlib import Path

from data_access import EvidenceRepository


DATASET = Path(__file__).resolve().parents[2] / "dataset"


def test_repository_returns_only_published_records() -> None:
    evidence = EvidenceRepository(DATASET).get_case_evidence(
        case_id="case_01", campaign_id="campaign_03", as_of="2026-06-05"
    )
    assert evidence.scopes
    assert all(record.reported_on <= evidence.as_of for record in evidence.outcomes)
    assert all(record.reported_on <= evidence.as_of for record in evidence.secondary_reports)
    assert all(record.reported_on <= evidence.as_of for record in evidence.ab_test_arms)
    assert all(record.reported_on <= evidence.as_of for record in evidence.video_segments)
    assert evidence.campaign_brief.campaign_id == evidence.campaign_id
    assert evidence.campaign_brief.source_id.startswith("campaign_briefs/")


def test_repository_limits_deliveries_to_case_scopes_and_campaign_ads() -> None:
    evidence = EvidenceRepository(DATASET).get_case_evidence(
        case_id="case_01", campaign_id="campaign_03", as_of="2026-06-05"
    )
    scope_ids = {scope.scope_id for scope in evidence.scopes}
    ad_ids = {ad.ad_id for ad in evidence.ads}
    assert all(delivery.scope_id in scope_ids for delivery in evidence.deliveries)
    assert all(delivery.ad_id in ad_ids for delivery in evidence.deliveries)
