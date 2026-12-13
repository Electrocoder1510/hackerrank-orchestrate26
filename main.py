"""Run one deterministic campaign decision and emit its CSV row to stdout."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from planning.pipeline import CasePipeline
from planning.serializer import OUTPUT_COLUMNS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one evidence-grounded campaign decision.")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--as-of", required=True, help="Exact request cutoff in YYYY-MM-DD format.")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "dataset",
        help="Path to the supplied dataset directory.",
    )
    args = parser.parse_args(argv)
    try:
        run = CasePipeline(args.dataset_dir).run(
            case_id=args.case_id, campaign_id=args.campaign_id, as_of=args.as_of
        )
    except (LookupError, PermissionError, ValueError) as error:
        parser.error(str(error))
    writer = csv.DictWriter(sys.stdout, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerow(run.row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
