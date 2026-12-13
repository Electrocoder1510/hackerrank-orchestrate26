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


def _write_trace(traces_dir: Path, trace: dict) -> Path:
    traces_dir.mkdir(parents=True, exist_ok=True)
    path = traces_dir / f"{trace['case_id']}.json"
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return path


def _failure_trace(request: dict[str, str], error: Exception) -> dict:
    return {
        "trace_version": 1,
        "case_id": request["case_id"],
        "campaign_id": request["campaign_id"],
        "as_of": request["as_of"],
        "request": request,
        "execution_error": {"type": type(error).__name__, "message": str(error)},
        "serialized_output": None,
    }


def trace_coverage(case_ids: set[str], traces_dir: Path) -> tuple[set[str], set[str]]:
    trace_ids = {path.stem for path in traces_dir.glob("*.json")}
    return case_ids - trace_ids, trace_ids - case_ids


def evaluate_all(dataset_dir: Path, report_path: Path, traces_dir: Path | None = None) -> tuple[int, int]:
    with (dataset_dir / "marketing_requests.csv").open("r", encoding="utf-8-sig", newline="") as handle:
        requests = list(csv.DictReader(handle))
    pipeline = CasePipeline(dataset_dir)
    evaluator = EvaluationEngine()
    traces_dir = traces_dir or report_path.parent / "scored_traces"
    traces_dir.mkdir(parents=True, exist_ok=True)
    for path in traces_dir.glob("*.json"):
        path.unlink()
    verdicts, passed = [], 0
    for request in requests:
        case_id = request["case_id"]
        try:
            run = pipeline.run_with_trace(case_id=case_id, campaign_id=request["campaign_id"], as_of=request["as_of"])
            verdict = evaluator.evaluate(run.evidence, run.plan)
            reasons = list(verdict.reasons)
            if run.row is None:
                reasons.append("Plan did not validate; no serialized output was produced")
            elif tuple(run.row.keys()) != OUTPUT_COLUMNS:
                reasons.append("Output columns do not match the published contract")
            for field in OUTPUT_COLUMNS if run.row is not None else ():
                if field.endswith("_json") and run.row is not None:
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
            run.trace["evaluation"] = {"verdict": status, "reasons": reasons}
            _write_trace(traces_dir, run.trace)
        except Exception as exc:
            verdicts.append((case_id, "FAIL", [f"Execution error: {type(exc).__name__}: {exc}"]))
            _write_trace(traces_dir, _failure_trace(request, exc))
    missing_traces, extra_traces = trace_coverage({request["case_id"] for request in requests}, traces_dir)
    if missing_traces or extra_traces:
        passed = 0
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Full-dataset evaluation", "",
        f"- Scored cases: {len(requests)}",
        f"- PASS: {passed}",
        f"- FAIL: {len(requests) - passed}", "",
        f"- Trace files: {len(list(traces_dir.glob('*.json')))}",
        f"- Missing traces: {len(missing_traces)}",
        f"- Extra traces: {len(extra_traces)}", "",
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
    parser.add_argument("--traces-dir", type=Path, default=Path(__file__).resolve().parent / "scored_traces")
    args = parser.parse_args()
    passed, total = evaluate_all(args.dataset_dir, args.report, args.traces_dir)
    print(f"Evaluation: {passed}/{total} PASS; report: {args.report}; traces: {args.traces_dir}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
