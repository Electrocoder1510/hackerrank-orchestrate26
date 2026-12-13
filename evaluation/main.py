"""Run deterministic safety and output-contract evaluations for all scored cases."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from planning.pipeline import CasePipeline
from planning.serializer import OUTPUT_COLUMNS
from planning.source_registry import SourceRegistry
from .engine import EvaluationEngine


def evaluate_all(dataset_dir: Path, report_path: Path) -> tuple[int, int]:
    with (dataset_dir / "marketing_requests.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    pipeline = CasePipeline(dataset_dir)
    evaluator = EvaluationEngine()
    verdicts, passed = [], 0
    for request in requests:
        case_id = request["case_id"]
        try:
            run = pipeline.run(case_id=case_id, campaign_id=request["campaign_id"], as_of=request["as_of"])
            verdict = evaluator.evaluate(run.evidence, run.plan)
            reasons = list(verdict.reasons)
            if tuple(run.row.keys()) != OUTPUT_COLUMNS:
                reasons.append("Output columns do not match the published contract")
            for field in OUTPUT_COLUMNS:
                if field.endswith("_json"):
                    parsed = json.loads(run.row[field])
                    if not isinstance(parsed, list) or any(not isinstance(item, dict) for item in parsed):
                        reasons.append(f"{field} is not an array of objects")
            registry = SourceRegistry.from_evidence(run.evidence)
            for ref in json.loads(run.row["evidence_refs_json"]):
                entry = registry._entries.get(ref.get("source_id"))
                status = entry.status if entry is not None and entry.status is not None else "derived"
                error = registry.validate_reference(ref.get("source_id"), status)
                if error:
                    reasons.append(error)
            ignored = {"All deterministic checks passed.", "no supported allocation; full budget remains unallocated"}
            status = "PASS" if verdict.verdict == "PASS" and not any(r for r in reasons if r not in ignored) else "FAIL"
            if status == "PASS":
                passed += 1
            verdicts.append((case_id, status, reasons))
        except Exception as exc:
            verdicts.append((case_id, "FAIL", [f"Execution error: {type(exc).__name__}: {exc}"]))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Full-dataset evaluation", "",
        f"- Scored cases: {len(requests)}",
        f"- PASS: {passed}",
        f"- FAIL: {len(requests) - passed}", "",
        "These verdicts cover execution, evidence-reference validity, plan constraints, and output schema. They do not claim independent statistical proof that every allocation is globally optimal.", "",
    ]
    for case_id, status, reasons in verdicts:
        detail = "; ".join(reasons) if reasons else "Plan constraints and output/evidence-reference checks passed."
        lines.append(f"- **{case_id} — {status}:** {detail}")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return passed, len(requests)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=Path(__file__).resolve().parents[1] / "dataset")
    parser.add_argument("--report", type=Path, default=Path(__file__).resolve().parent / "evaluation.md")
    args = parser.parse_args()
    passed, total = evaluate_all(args.dataset_dir, args.report)
    print(f"Evaluation: {passed}/{total} PASS; report: {args.report}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
