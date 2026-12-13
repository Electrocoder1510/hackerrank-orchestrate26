"""Smoke test for the complete one-case deterministic execution path."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from planning.pipeline import CasePipeline
from planning.serializer import OUTPUT_COLUMNS


DATASET = Path(__file__).resolve().parents[2] / "dataset"


def test_one_scored_case_runs_to_exact_output_contract():
    pipeline = CasePipeline(DATASET)
    with (DATASET / "marketing_requests.csv").open(encoding="utf-8", newline="") as handle:
        for request in csv.DictReader(handle):
            try:
                run = pipeline.run(
                    case_id=request["case_id"],
                    campaign_id=request["campaign_id"],
                    as_of=request["as_of"],
                )
            except ValueError:
                # Some cases may correctly remain unsupported until later request-
                # interpretation capabilities are implemented; smoke-test one valid path.
                continue
            assert tuple(run.row) == OUTPUT_COLUMNS
            assert run.row["case_id"] == request["case_id"]
            assert run.validation.is_valid
            for column in ("allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json"):
                assert isinstance(json.loads(run.row[column]), list)
            return
    raise AssertionError("No scored case completed the deterministic pipeline")
