# Full-dataset evaluation

- Scored cases: 500
- PASS: 500
- FAIL: 0

The recorded baseline run passed deterministic execution, evidence-reference validity, plan constraints, and output-schema checks for all 500 scored requests. These checks do not prove that every allocation is globally optimal.

Regenerate the per-case report against the current dataset with:

```bash
python -m evaluation.main
```
