# Token Usage and Cost Report

## Run status

The full-dataset deterministic scoring run completed successfully.

- Scored requests: 500
- Output generated: `output.csv`
- Evaluation result: 500/500 PASS

## Scored-run model usage

| Field | Value |
|---|---|
| Execution architecture | Deterministic Python pipeline |
| Provider | None |
| Model identifier | None |
| Model/API calls | 0 |
| Input tokens | 0 |
| Output tokens | 0 |
| Total tokens | 0 |
| Estimated model cost | $0.00 |

## Per-request averages

| Metric | Average |
|---|---:|
| Model calls per request | 0 |
| Input tokens per request | 0 |
| Output tokens per request | 0 |
| Model cost per request | $0.00 |

## Development-session metadata

| Field | Value |
|---|---|
| Coding harness | Codex desktop and ChatGPT |
| Development model usage | Not included in scored-run measurements |
| Development token totals | Unavailable |
| Development cost | Not included |

## Notes

The scored allocation pipeline does not invoke an external LLM provider. All campaign scoring, evidence retrieval, allocation decisions, validation, and output serialization are performed by the deterministic implementation.

The zero-token and zero-cost figures apply only to the scored execution, not to development activity.