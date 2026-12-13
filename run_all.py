"""Generate one output row for every scored marketing request."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from planning.pipeline import CasePipeline
from planning.serializer import OUTPUT_COLUMNS


def generate(dataset_dir: Path, output_path: Path) -> int:
    requests_path = dataset_dir / "marketing_requests.csv"
    with requests_path.open("r", encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    if not requests:
        raise ValueError(f"No scored requests found in {requests_path}")

    expected_ids = [row["case_id"] for row in requests]
    if len(expected_ids) != len(set(expected_ids)):
        raise ValueError("Scored request file contains duplicate case_id values")

    pipeline = CasePipeline(dataset_dir)
    rows, failures = [], []
    for request in requests:
        try:
            result = pipeline.run(
                case_id=request["case_id"],
                campaign_id=request["campaign_id"],
                as_of=request["as_of"],
            )
            row = result.row
            if tuple(row.keys()) != OUTPUT_COLUMNS:
                raise ValueError("Pipeline output columns do not match the contract")
            for field in OUTPUT_COLUMNS:
                if field.endswith("_json"):
                    value = json.loads(row[field])
                    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
                        raise ValueError(f"{field} must be a JSON array of objects")
            rows.append(row)
        except Exception as exc:
            failures.append(f"{request['case_id']}: {type(exc).__name__}: {exc}")

    if failures:
        raise RuntimeError(
            f"{len(failures)} of {len(requests)} cases failed; no output written.\n"
            + "\n".join(failures[:30])
        )
    if [row["case_id"] for row in rows] != expected_ids:
        raise ValueError("Generated case_id sequence does not match scored requests")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=Path(__file__).resolve().parents[1] / "dataset")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "output.csv")
    args = parser.parse_args()
    count = generate(args.dataset_dir, args.output)
    print(f"Wrote {count} scored cases to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
