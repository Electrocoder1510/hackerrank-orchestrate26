"""Read-only retrieval and conservative parsing of supplied campaign briefs."""

from __future__ import annotations

import re
from pathlib import Path

from .models import CampaignBrief


_CAMPAIGN_ID = re.compile(r"\*\*Campaign ID\*\*\s+`([^`]+)`")


def load_campaign_brief(*, dataset_dir: Path, campaign_id: str) -> CampaignBrief:
    """Find one supplied brief by its declared campaign ID.

    Files are not inferred from client/brand names. The declared campaign ID is the
    binding key, which avoids accidental cross-campaign brief retrieval.
    """
    brief_dir = dataset_dir / "campaign_briefs"
    matches: list[tuple[Path, str]] = []
    for path in sorted(brief_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        declared_id = _CAMPAIGN_ID.search(text)
        if declared_id and declared_id.group(1) == campaign_id:
            matches.append((path, text))

    if len(matches) != 1:
        raise LookupError(f"Expected exactly one brief for {campaign_id!r}; found {len(matches)}")

    path, text = matches[0]
    sections = _sections(text)
    relative_path = path.relative_to(dataset_dir).as_posix()
    return CampaignBrief(
        source_id=relative_path,
        campaign_id=campaign_id,
        title=_title(text),
        about=sections.get("What the campaign is about", ""),
        success_criteria=sections.get("Success criteria", ""),
        budget=sections.get("Budget", ""),
    )


def _title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _sections(text: str) -> dict[str, str]:
    """Preserve section bodies without making assumptions about their prose."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}
