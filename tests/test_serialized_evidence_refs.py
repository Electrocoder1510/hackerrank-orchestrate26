"""Regression tests for serialized source references."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from planning.pipeline import CasePipeline

DATASET = Path(__file__).resolve().parents[2] / "dataset"


def test_serialized_comparison_refs_never_include_arm_labels():
    with (DATASET / "marketing_requests.csv").open(encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    pipeline = CasePipeline(DATASET)
    for request in requests:
        run = pipeline.run(
            case_id=request["case_id"],
            campaign_id=request["campaign_id"],
            as_of=request["as_of"],
        )
        comparisons = json.loads(run.row["comparisons_json"])
        if comparisons:
            refs = [
                item["source_id"]
                for item in json.loads(run.row["evidence_refs_json"])
            ]
            assert not any(source_id.startswith("arm_") for source_id in refs)
            return
    raise AssertionError("No scored request with a completed A/B comparison was found")
