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
python -m evaluation.main
```

A PASS means deterministic execution, plan-constraint, evidence-reference, and output-schema checks passed. It is not proof that every allocation is globally optimal.

The implementation is deterministic and makes no model/API calls. The full scored run therefore has zero model calls, tokens, and model cost. It is not a scored agent trace.
