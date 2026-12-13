"""Integration tests against the supplied challenge inputs; no fixtures are copied."""

from pathlib import Path

import pytest

from data_access import EvidenceRepository
from data_access.database import DATABASE_FILES, DatabaseGateway
from evidence.policy import metric_status


DATASET = Path(__file__).resolve().parents[2] / "dataset"
REPOSITORY = EvidenceRepository(DATASET)
CASE_01 = dict(case_id="case_01", campaign_id="campaign_03", as_of="2026-06-05")


@pytest.fixture()
def evidence():
    return REPOSITORY.get_case_evidence(**CASE_01)


def test_all_eight_databases_are_attached_read_only() -> None:
    with DatabaseGateway(DATASET) as gateway:
        for alias, filename in DATABASE_FILES.items():
            connection = gateway._connection_for(alias)
            assert connection.execute(f'SELECT 1 FROM "{alias}".sqlite_master LIMIT 1').fetchone()
            assert (DATASET / filename).is_file()
        with pytest.raises(Exception):
            connection.execute("CREATE TABLE should_not_be_created (id INTEGER)")


def test_evidence_relationships_and_source_ids_are_intact(evidence) -> None:
    scope_ids = {record.scope_id for record in evidence.scopes}
    ad_ids = {record.ad_id for record in evidence.ads}
    delivery_ids = {record.delivery_id for record in evidence.deliveries}

    assert evidence.request.source_id.endswith(":case_01")
    assert evidence.campaign_brief.source_id.startswith("campaign_briefs/")
    assert all(delivery.scope_id in scope_ids and delivery.ad_id in ad_ids for delivery in evidence.deliveries)
    assert all(record.delivery_id in delivery_ids and record.report_id for record in evidence.outcomes)
    assert all(record.delivery_id in delivery_ids and record.report_id for record in evidence.secondary_reports)
    assert all(record.delivery_id in delivery_ids and record.comparison_id and record.arm_id for record in evidence.ab_test_arms)
    assert all(record.delivery_id in delivery_ids and record.segment_report_id for record in evidence.video_segments)
    assert all(limit.scope_id in scope_ids and limit.ad_id in ad_ids and limit.limit_id for limit in evidence.ad_limits)


def test_case_authorization_and_cross_case_isolation(evidence) -> None:
    assert evidence.scopes
    assert all(scope.case_id == evidence.case_id for scope in evidence.scopes)
    with pytest.raises(LookupError):
        REPOSITORY.get_case_evidence(case_id="case_does_not_exist", campaign_id="campaign_03", as_of="2026-06-05")


def test_cross_campaign_and_wrong_cutoff_are_rejected() -> None:
    with pytest.raises(PermissionError):
        REPOSITORY.get_case_evidence(case_id="case_01", campaign_id="campaign_01", as_of="2026-06-05")
    with pytest.raises(PermissionError):
        REPOSITORY.get_case_evidence(case_id="case_01", campaign_id="campaign_03", as_of="2026-06-06")


def test_as_of_filter_and_pending_status_never_become_zero(evidence) -> None:
    records = [*evidence.outcomes, *evidence.secondary_reports]
    assert records
    assert all(record.reported_on <= evidence.as_of for record in records)
    pending = [record for record in records if record.status == "pending"]
    assert pending, "case_01 is a supplied scenario with pending evidence"
    for record in pending:
        if hasattr(record, "count"):
            assert record.count is None
        else:
            assert record.numerator is None or record.denominator is None


def test_ad_specific_limits_are_authorized_and_time_eligible(evidence) -> None:
    assert evidence.ad_limits, "case_01 has supplied ad-level booking constraints"
    for limit in evidence.ad_limits:
        assert limit.reported_on <= evidence.as_of
        assert limit.effective_on <= evidence.as_of
        assert limit.max_spend_usd is not None or limit.remaining_capacity is not None


def test_missing_metric_value_is_unavailable_not_a_zero() -> None:
    assert metric_status(
        reported_on="2026-06-05", settles_on=None, value_present=False, as_of="2026-06-05"
    ) == "unavailable"
