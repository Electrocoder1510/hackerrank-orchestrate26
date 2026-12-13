"""Read-only request registry used to authorize repository inputs."""

from __future__ import annotations

import csv
from pathlib import Path

from .financials import extract_financial_terms
from .models import CaseRequest


REQUEST_FILES = ("marketing_requests.csv", "sample_marketing_requests.csv")


def load_request(*, dataset_dir: Path, case_id: str, campaign_id: str, as_of: str) -> CaseRequest:
    """Return an exact request match or reject cross-case/campaign/cutoff access."""
    matching_case: list[tuple[str, dict[str, str]]] = []
    for filename in REQUEST_FILES:
        path = dataset_dir / filename
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["case_id"] == case_id:
                    matching_case.append((filename, row))

    if not matching_case:
        raise LookupError(f"No supplied request found for {case_id!r}")

    # The scored input is authoritative if a sample happens to reuse its ID.
    matching_case.sort(key=lambda item: item[0] != "marketing_requests.csv")

    filename, row = matching_case[0]
    if row["campaign_id"] != campaign_id:
        raise PermissionError(f"{case_id!r} is not authorized for campaign {campaign_id!r}")
    if row["as_of"] != as_of:
        raise PermissionError(f"{case_id!r} must use supplied as_of {row['as_of']!r}")
    outcome_value_usd = _optional_float(row["outcome_value_usd"])
    incentive_cost_usd = _optional_float(row["incentive_cost_usd"])
    return CaseRequest(
        source_id=f"{filename}:{case_id}",
        case_id=case_id,
        campaign_id=campaign_id,
        question=row["question"],
        as_of=as_of,
        decision_deadline=row["decision_deadline"],
        budget_usd=float(row["budget_usd"]),
        objective=row["objective"],  # type: ignore[arg-type]
        success_event=row["success_event"],
        outcome_value_usd=outcome_value_usd,
        incentive_cost_usd=incentive_cost_usd,
        financial_terms=extract_financial_terms(
            question=row["question"],
            outcome_value_usd=outcome_value_usd,
            incentive_cost_usd=incentive_cost_usd,
        ),
        secondary_metric=_optional_text(row["secondary_metric"]),
        secondary_operator=_optional_text(row["secondary_operator"]),
        secondary_limit_pct=_optional_float(row["secondary_limit_pct"]),
    )


def _optional_float(value: str) -> float | None:
    return float(value) if value.strip() else None


def _optional_text(value: str) -> str | None:
    return value.strip() or None
