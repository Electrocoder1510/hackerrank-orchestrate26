"""Evidence-citation validation using dynamically retrieved challenge cases."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from data_access import EvidenceRepository
from planning.models import CandidatePlan, EvidenceClaim
from planning.validator import PlanValidator


DATASET = Path(__file__).resolve().parents[2] / "dataset"
REPOSITORY = EvidenceRepository(DATASET)


def _evidence_rows():
    with (DATASET / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


@pytest.fixture()
def evidence():
    # Deliberately discover a usable scored case rather than relying on sample IDs.
    for row in _evidence_rows():
        item = REPOSITORY.get_case_evidence(
            case_id=row["case_id"], campaign_id=row["campaign_id"], as_of=row["as_of"]
        )
        if item.deliveries and item.outcomes:
            return item
    raise AssertionError("No scored case with delivery and outcome evidence was found")


def _plan(evidence, *claims):
    return CandidatePlan(
        case_id=evidence.case_id,
        allocations=(),
        unallocated_budget_usd=evidence.request.budget_usd,
        decision_metrics=(),
        claims=tuple(claims),
    )


def test_valid_case_local_source_ids_are_accepted(evidence):
    claim = EvidenceClaim("Grounded request and brief.", (evidence.request.source_id, evidence.campaign_brief.source_id), "derived")
    assert PlanValidator().validate(evidence, _plan(evidence, claim)).is_valid


def test_fabricated_source_id_is_rejected(evidence):
    claim = EvidenceClaim("Fabricated.", ("outcome-report_does_not_exist",), "confirmed")
    result = PlanValidator().validate(evidence, _plan(evidence, claim))
    assert not result.is_valid
    assert any("unknown source reference" in item for item in result.violations)


def test_source_from_another_case_or_campaign_is_rejected(evidence):
    for row in _evidence_rows():
        if row["case_id"] == evidence.case_id or row["campaign_id"] == evidence.campaign_id:
            continue
        other = REPOSITORY.get_case_evidence(case_id=row["case_id"], campaign_id=row["campaign_id"], as_of=row["as_of"])
        claim = EvidenceClaim("Foreign request.", (other.request.source_id,), "derived")
        result = PlanValidator().validate(evidence, _plan(evidence, claim))
        assert not result.is_valid
        assert any("unknown source reference" in item for item in result.violations)
        return
    raise AssertionError("No distinct scored campaign was found")


def test_post_cutoff_report_is_rejected(evidence):
    report = replace(evidence.outcomes[0], reported_on="9999-12-31", status="confirmed")
    corrupted = replace(evidence, outcomes=(report, *evidence.outcomes[1:]))
    claim = EvidenceClaim("Future report.", (report.report_id,), "confirmed")
    result = PlanValidator().validate(corrupted, _plan(corrupted, claim))
    assert not result.is_valid
    assert any("published after as_of" in item for item in result.violations)


def test_pending_report_cannot_support_confirmed_claim(evidence):
    report = replace(evidence.outcomes[0], status="pending")
    pending = replace(evidence, outcomes=(report, *evidence.outcomes[1:]))
    claim = EvidenceClaim("Pending cited as fact.", (report.report_id,), "confirmed")
    result = PlanValidator().validate(pending, _plan(pending, claim))
    assert not result.is_valid
    assert any("pending source cited as confirmed" in item for item in result.violations)


def test_empty_and_duplicate_source_ids_are_rejected(evidence):
    empty = EvidenceClaim("Missing evidence.", (), "derived")
    duplicate = EvidenceClaim("Repeated evidence.", (evidence.request.source_id, evidence.request.source_id), "derived")
    result = PlanValidator().validate(evidence, _plan(evidence, empty, duplicate))
    assert not result.is_valid
    assert any("claim without source IDs" in item for item in result.violations)
    assert any("duplicate source reference" in item for item in result.violations)


def test_malformed_source_id_is_rejected(evidence):
    claim = EvidenceClaim("Malformed.", (f" {evidence.request.source_id} ",), "derived")
    result = PlanValidator().validate(evidence, _plan(evidence, claim))
    assert not result.is_valid
    assert any("malformed source reference" in item for item in result.violations)
