"""Conservative extraction of explicitly stated request economics.

This module is intentionally narrower than natural-language reasoning. It accepts
only unambiguous USD terms tied to one qualifying outcome and preserves the exact
text that supplied every value. Ambiguous or conflicting terms make economics
unavailable rather than causing a guessed net-value calculation.
"""

from __future__ import annotations

import re

from .models import FinancialTerm, FinancialTerms


_AMOUNT = r"\$(?P<sign>-)?(?P<amount>\d+(?:\.\d{1,2})?)"
_UNIT = r"(?:per[- ](?:qualifying )?(?:unit|order|outcome)|per qualifying (?:unit|order|outcome))"
_AD = r"(?:\s+for\s+(?P<ad_id>ad_\d+))?"
_CONTRIBUTION = re.compile(rf"(?:signed\s+)?contribution(?:\s+(?:is|of|terms?(?:\s+are)?))?\s+{_AMOUNT}\s+{_UNIT}{_AD}", re.IGNORECASE)
_POSTFIX_CONTRIBUTION = re.compile(rf"{_AMOUNT}\s+{_UNIT}{_AD}\s+(?:in\s+)?(?:signed\s+)?contribution", re.IGNORECASE)
_AD_AMOUNT = re.compile(rf"{_AMOUNT}\s+{_UNIT}\s+for\s+(?P<ad_id>ad_\d+)", re.IGNORECASE)
_INCENTIVE = re.compile(rf"(?:per[- ](?:qualifying )?(?:unit|order|outcome)\s+)?incentive(?:\s+(?:is|of|at))?\s+{_AMOUNT}(?:\s+{_UNIT})?{_AD}", re.IGNORECASE)
_POSTFIX_INCENTIVE = re.compile(rf"{_AMOUNT}\s+{_UNIT}{_AD}\s+incentive", re.IGNORECASE)
_DEDUCTION = re.compile(rf"(?:deduction|adjustment|fee|cost)(?:\s+(?:is|of|at))?\s+{_AMOUNT}\s+{_UNIT}{_AD}", re.IGNORECASE)
_SUBTRACTED = re.compile(rf"subtract\s+{_AMOUNT}\s+{_UNIT}{_AD}", re.IGNORECASE)


def extract_financial_terms(
    *,
    question: str,
    outcome_value_usd: float | None,
    incentive_cost_usd: float | None,
) -> FinancialTerms:
    """Return only consistent, explicit financial terms; never infer a default."""
    contributions = _extract(question, "contribution", (_CONTRIBUTION, _POSTFIX_CONTRIBUTION))
    contributions.extend(_per_ad_contributions(question))
    incentives = _extract(question, "incentive", (_INCENTIVE, _POSTFIX_INCENTIVE))
    deductions = _deduplicate(_extract(question, "deduction", (_DEDUCTION, _SUBTRACTED)))
    contributions = _deduplicate(contributions)
    incentives = _deduplicate(incentives)

    if _has_unsupported_currency(question):
        return FinancialTerms("unavailable", tuple(contributions), tuple(incentives), tuple(deductions), "Only explicit USD financial terms are supported.")
    if any(term.amount_usd < 0 for term in [*contributions, *incentives, *deductions]):
        return FinancialTerms("unavailable", tuple(contributions), tuple(incentives), tuple(deductions), "Negative financial wording requires explicit business interpretation.")
    if _has_ambiguous_financial_wording(question):
        return FinancialTerms("unavailable", tuple(contributions), tuple(incentives), tuple(deductions), "Ambiguous financial wording prevents a deterministic interpretation.")

    if outcome_value_usd is not None:
        contributions.append(FinancialTerm("contribution", outcome_value_usd, None, f"outcome_value_usd={outcome_value_usd}", "csv"))
    if incentive_cost_usd is not None:
        incentives.append(FinancialTerm("incentive", incentive_cost_usd, None, f"incentive_cost_usd={incentive_cost_usd}", "csv"))

    if _mentions_unquantified_adjustment(question, incentives, deductions):
        return FinancialTerms("unavailable", tuple(contributions), tuple(incentives), tuple(deductions), "A named financial adjustment has no explicit per-outcome amount.")

    conflict = _conflict(contributions) or _conflict(incentives) or _conflict(deductions)
    if conflict:
        return FinancialTerms("unavailable", tuple(contributions), tuple(incentives), tuple(deductions), "Conflicting financial terms for the same applicability.")
    if not contributions:
        return FinancialTerms("unavailable", tuple(), tuple(incentives), tuple(deductions), "No explicit contribution per qualifying outcome was supplied.")
    return FinancialTerms("available", tuple(contributions), tuple(incentives), tuple(deductions), None)


def _extract(question: str, kind: str, patterns: tuple[re.Pattern[str], ...]) -> list[FinancialTerm]:
    terms: list[FinancialTerm] = []
    spans: set[tuple[int, int]] = set()
    for pattern in patterns:
        for match in pattern.finditer(question):
            if match.span() in spans:
                continue
            spans.add(match.span())
            terms.append(FinancialTerm(
                kind,  # type: ignore[arg-type]
                _amount(match),
                match.groupdict().get("ad_id"),
                match.group(0),
                "question",
            ))
    return terms


def _conflict(terms: list[FinancialTerm]) -> bool:
    by_applicability: dict[str | None, set[float]] = {}
    for term in terms:
        by_applicability.setdefault(term.applies_to_ad_id, set()).add(term.amount_usd)
    if any(len(values) > 1 for values in by_applicability.values()):
        return True
    # A generic amount and an ad-specific amount are both applicable to that ad.
    # If they disagree, the request does not identify which value should win.
    generic = by_applicability.get(None, set())
    specific = set().union(*(values for key, values in by_applicability.items() if key is not None))
    return bool(generic and specific and generic != specific)


def _per_ad_contributions(question: str) -> list[FinancialTerm]:
    """Capture every listed ad amount after a contribution label in one sentence."""
    terms: list[FinancialTerm] = []
    for match in _AD_AMOUNT.finditer(question):
        sentence_start = max(question.rfind(".", 0, match.start()), question.rfind("?", 0, match.start())) + 1
        prefix = question[sentence_start:match.start()].lower()
        if "contribution" in prefix and "incentive" not in prefix:
            terms.append(FinancialTerm(
                "contribution",
                _amount(match),
                match.group("ad_id"),
                match.group(0),
                "question",
            ))
    return terms


def _deduplicate(terms: list[FinancialTerm]) -> list[FinancialTerm]:
    seen: set[tuple[str, float, str | None]] = set()
    output: list[FinancialTerm] = []
    for term in terms:
        key = (term.kind, term.amount_usd, term.applies_to_ad_id)
        if key not in seen:
            seen.add(key)
            output.append(term)
    return output


def _has_ambiguous_financial_wording(question: str) -> bool:
    return bool(re.search(r"\b(?:about|approximately|between|up to|at least)\s*\$", question, re.IGNORECASE))


def _has_unsupported_currency(question: str) -> bool:
    return bool(re.search(r"[\u20AC\u00A3\u20B9]\s*-?\d", question))


def _amount(match: re.Match[str]) -> float:
    amount = float(match.group("amount"))
    return -amount if match.groupdict().get("sign") else amount


def _mentions_unquantified_adjustment(
    question: str,
    incentives: list[FinancialTerm],
    deductions: list[FinancialTerm],
) -> bool:
    named = bool(
        re.search(
            r"\b(?:incentives?|deductions?|adjustments?|fees?)\b",
            question,
            re.IGNORECASE,
        )
    )
    return named and not (incentives or deductions)