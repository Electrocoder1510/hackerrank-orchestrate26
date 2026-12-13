"""Focused validation tests for CandidateMetrics source and delivery references."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from data_access import EvidenceRepository
from planning.metrics import MetricEngine
from planning.models import CandidatePlan
from planning.serializer import OutputSerializer
from planning.validator import PlanValidator


DATASET = Path(__file__).resolve().parents[2] / "dataset"
REPOSITORY = EvidenceRepository(DATASET)


def _rows():
    with (DATASET / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


@pytest.fixture()
def evidence_and_metric():
    for row in _rows():
        evidence = REPOSITORY.get_case_evidence(
            case_id=row["case_id"], campaign_id=row["campaign_id"], as_of=row["as_of"]
        )
        candidates = MetricEngine().build_candidates(evidence)
        if candidates and candidates[0].delivery_ids:
            return evidence, candidates[0]
    raise AssertionError("No scored candidate metric with deliveries was found")


def _plan(evidence, metric):
    return CandidatePlan(
        case_id=evidence.case_id,
        allocations=(),
        unallocated_budget_usd=evidence.request.budget_usd,
        decision_metrics=(metric,),
        claims=(),
    )


def test_valid_metric_references_are_accepted(evidence_and_metric):
    evidence, metric = evidence_and_metric
    assert PlanValidator().validate(evidence, _plan(evidence, metric)).is_valid


def test_unknown_metric_reference_rejects_plan_and_serialization(evidence_and_metric):
    evidence, metric = evidence_and_metric
    invalid = replace(metric, source_ids=(*metric.source_ids, "delivery_does_not_exist"))
    result = PlanValidator().validate(evidence, _plan(evidence, invalid))
    assert not result.is_valid
    assert any("unknown source reference" in error for error in result.violations)
    with pytest.raises(ValueError):
        OutputSerializer().serialize(evidence, result)


def test_duplicate_metric_reference_is_rejected(evidence_and_metric):
    evidence, metric = evidence_and_metric
    invalid = replace(metric, source_ids=(metric.source_ids[0], *metric.source_ids))
    result = PlanValidator().validate(evidence, _plan(evidence, invalid))
    assert not result.is_valid
    assert any("duplicate source reference in metric" in error for error in result.violations)


def test_foreign_metric_delivery_reference_is_rejected(evidence_and_metric):
    evidence, metric = evidence_and_metric
    for row in _rows():
        if row["case_id"] == evidence.case_id or row["campaign_id"] == evidence.campaign_id:
            continue
        foreign = REPOSITORY.get_case_evidence(
            case_id=row["case_id"], campaign_id=row["campaign_id"], as_of=row["as_of"]
        )
        foreign_candidates = MetricEngine().build_candidates(foreign)
        if foreign_candidates and foreign_candidates[0].delivery_ids:
            invalid = replace(metric, delivery_ids=foreign_candidates[0].delivery_ids)
            result = PlanValidator().validate(evidence, _plan(evidence, invalid))
            assert not result.is_valid
            assert any("unknown metric delivery reference" in error for error in result.violations)
            return
    raise AssertionError("No foreign scored metric with deliveries was found")


def test_metric_delivery_must_be_cited_as_a_source(evidence_and_metric):
    evidence, metric = evidence_and_metric
    missing_delivery = metric.delivery_ids[0]
    invalid = replace(metric, source_ids=tuple(source for source in metric.source_ids if source != missing_delivery))
    result = PlanValidator().validate(evidence, _plan(evidence, invalid))
    assert not result.is_valid
    assert any("metric delivery missing from source IDs" in error for error in result.violations)
