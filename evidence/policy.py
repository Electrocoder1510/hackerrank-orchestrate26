"""Cutoff policy for published and settled historical evidence."""

from __future__ import annotations

from datetime import date
from typing import Literal

EvidenceStatus = Literal["confirmed", "pending", "unavailable"]


def metric_status(*, reported_on: str, settles_on: str | None, value_present: bool, as_of: str) -> EvidenceStatus:
    """Classify a metric without ever treating future or unsettled data as confirmed.

    Input dates are ISO-8601 calendar dates supplied by the challenge dataset.
    A record published after the decision cutoff is deliberately not returned by
    repository queries; this function still handles it defensively as unavailable.
    """
    cutoff = date.fromisoformat(as_of)
    if date.fromisoformat(reported_on) > cutoff:
        return "unavailable"
    if not value_present:
        return "pending" if settles_on else "unavailable"
    if settles_on and date.fromisoformat(settles_on) > cutoff:
        return "pending"
    return "confirmed"
