"""Trace capture tests use the real pipeline without reconstructing output rows."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.main import _failure_trace, _write_trace, trace_coverage
from planning.pipeline import CasePipeline


DATASET = Path(__file__).resolve().parents[2] / "dataset"


def _first_request() -> dict[str, str]:
    with (DATASET / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
        return next(csv.DictReader(handle))


def test_pipeline_trace_is_json_serializable_and_deterministic():
    request = _first_request()
    pipeline = CasePipeline(DATASET)
    first = pipeline.run_with_trace(case_id=request["case_id"], campaign_id=request["campaign_id"], as_of=request["as_of"])
    second = pipeline.run_with_trace(case_id=request["case_id"], campaign_id=request["campaign_id"], as_of=request["as_of"])
    assert json.loads(json.dumps(first.trace, sort_keys=True)) == first.trace
    assert first.trace == second.trace
    assert first.trace["case_id"] == request["case_id"]
    assert "evidence_retrieval" in first.trace
    assert "candidate_generation" in first.trace
    assert "decision" in first.trace
    assert "validation" in first.trace


def test_trace_coverage_and_failure_trace(tmp_path: Path):
    request = _first_request()
    failure = _failure_trace(request, ValueError("intentional test failure"))
    path = _write_trace(tmp_path, failure)
    assert json.loads(path.read_text(encoding="utf-8"))["execution_error"]["type"] == "ValueError"
    missing, extra = trace_coverage({request["case_id"]}, tmp_path)
    assert not missing
    assert not extra
