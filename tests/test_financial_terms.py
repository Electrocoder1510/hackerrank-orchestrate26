"""Tests for conservative, traceable question-level economics extraction."""

from data_access.financials import extract_financial_terms


def test_extracts_per_ad_contribution_and_preserves_exact_text():
    question = "Signed contribution terms are $22 per qualifying unit for ad_09 and $25 per qualifying unit for ad_11."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "available"
    assert terms.contribution_for("ad_09") == 22
    assert terms.contribution_for("ad_11") == 25
    assert terms.contribution_terms[0].supporting_text in question
    assert terms.contribution_terms[0].source == "question"


def test_extracts_generic_contribution_and_incentive():
    question = "The signed contribution is $30 per qualifying order. Incentive is $1.25 per qualifying order."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "available"
    assert terms.contribution_for("ad_99") == 30
    assert terms.adjustment_for("ad_99") == 1.25
    assert terms.incentive_terms[0].supporting_text == "Incentive is $1.25 per qualifying order"


def test_extracts_explicit_per_outcome_deduction():
    question = "Contribution is $30 per qualifying order. Fee is $2 per qualifying order."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "available"
    assert terms.adjustment_for("ad_99") == 2
    assert terms.deduction_terms[0].supporting_text == "Fee is $2 per qualifying order"


def test_missing_contribution_is_unavailable_without_a_default():
    terms = extract_financial_terms(
        question="Choose the better economic booking after reviewing the evidence.",
        outcome_value_usd=None,
        incentive_cost_usd=1.25,
    )
    assert terms.status == "unavailable"
    assert terms.contribution_for("ad_01") is None
    assert "No explicit contribution" in terms.reason


def test_named_but_unpriced_incentive_is_unavailable():
    question = "Contribution is $30 per qualifying order before incentives."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "unavailable"
    assert "adjustment" in terms.reason


def test_conflicting_terms_are_unavailable_and_retained_for_review():
    question = "Contribution is $20 per qualifying order. Contribution is $25 per qualifying order."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "unavailable"
    assert len(terms.contribution_terms) == 2
    assert all(term.supporting_text in question for term in terms.contribution_terms)


def test_ambiguous_wording_is_not_converted_into_a_financial_value():
    question = "Contribution is approximately $20 per qualifying order after local adjustments."
    terms = extract_financial_terms(question=question, outcome_value_usd=None, incentive_cost_usd=None)
    assert terms.status == "unavailable"
    assert "Ambiguous" in terms.reason


def test_negative_or_non_usd_amount_is_not_interpreted_implicitly():
    negative = extract_financial_terms(
        question="Contribution is $-20 per qualifying order.", outcome_value_usd=None, incentive_cost_usd=None
    )
    non_usd = extract_financial_terms(
        question="Contribution is €20 per qualifying order.", outcome_value_usd=None, incentive_cost_usd=None
    )
    assert negative.status == "unavailable"
    assert "Negative" in negative.reason
    assert non_usd.status == "unavailable"
    assert "USD" in non_usd.reason
