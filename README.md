# Campaign allocation solution

A deterministic, evidence-grounded pipeline for the December 2026 campaign planning challenge.

## Requirements
- Python 3.10+
- Runtime pipeline uses only the Python standard library.
- `pytest` is needed only to run the test suite.

## Run the full scored dataset
From the repository root, with the supplied dataset in `dataset/`:

```bash
python run_all.py
```

This writes `output.csv`. To choose paths explicitly:

```bash
python run_all.py --dataset-dir dataset --output output.csv
```

The runner refuses to write output if any scored case fails, validates each JSON array, and verifies exact case coverage and ordering.

## Run evaluations and tests
```bash
python -m pytest -q
python -m evaluation.main --traces-dir evaluation/scored_traces
```

A PASS means deterministic execution, plan-constraint, evidence-reference, and output-schema checks passed. It is not proof that every allocation is globally optimal.

The implementation is deterministic and makes no model/API calls. The evaluator writes one deterministic execution trace per scored case under `evaluation/scored_traces/`; each trace records actual retrieved evidence, candidates, funding checks, validation, and serialized output when valid. The full scored run therefore has zero model calls, tokens, and model cost.


## Evidence-to-Dollar Intelligence (EDI)

Every generated row includes an evidence-grounded rationale with:
- an evidence-completeness score (0–100) and tier;
- the number of candidates with confirmed primary evidence;
- the strongest observed efficiency measure among eligible campaign candidates for the request objective, when calculable; and
- the amount and reason for budget held back.

**Interpretation safeguards:** the EDI score measures evidence completeness, not statistical confidence, probability, or significance. Observed outcomes/spend and net-value/spend are historical descriptive ratios, not causal estimates of the incremental return from the next dollar. The allocator remains deterministic and only funds eligible candidates with confirmed evidence and required guardrails/caps.

The LLM-facing protocols in `intelligence/contracts.py` are provider-independent interfaces only. No live LLM is invoked by the current scored runner; do not report model calls or tokens unless a separately configured model-backed run actually occurs.
