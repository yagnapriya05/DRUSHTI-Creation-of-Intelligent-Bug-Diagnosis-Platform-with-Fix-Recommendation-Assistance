import asyncio
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from schemas import BugSubmission
from orchestrator import process_bug_submission


def _macro_f1(pairs: list[tuple[str, str]]) -> float:
    """Compute unweighted macro F1 across all labels present in ground truth or predictions."""
    if not pairs:
        return 0.0
    labels = sorted({y_true for y_true, _ in pairs} | {y_pred for _, y_pred in pairs})
    f1_scores: list[float] = []
    for lbl in labels:
        tp = sum(1 for t, p in pairs if t == lbl and p == lbl)
        fp = sum(1 for t, p in pairs if t != lbl and p == lbl)
        fn = sum(1 for t, p in pairs if t == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1_scores.append(f1)
    return round(sum(f1_scores) / len(f1_scores), 4)


def _accuracy(pairs: list[tuple[str, str]]) -> float:
    if not pairs:
        return 0.0
    correct = sum(1 for t, p in pairs if t == p)
    return round(correct / len(pairs), 4)


async def evaluate_dataset(
    dataset_path: str = "tests/eval_m2_dataset.json",
    mismatches_path: str = "tests/eval_mismatches.jsonl",
) -> dict[str, Any]:
    cases = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    out_mismatches = Path(mismatches_path)
    out_mismatches.write_text("", encoding="utf-8")

    sev_pairs: list[tuple[str, str]] = []
    pri_pairs: list[tuple[str, str]] = []
    comp_pairs: list[tuple[str, str]] = []
    exc_pairs: list[tuple[str, str]] = []
    fp_exact_hits: list[bool] = []
    fp_field_hits: dict[str, list[bool]] = {k: [] for k in ("file", "class_name", "method", "line")}
    path_overlaps: list[float] = []

    correct_confidences: list[float] = []
    incorrect_confidences: list[float] = []
    by_scenario: dict[str, list[bool]] = defaultdict(list)

    for case in cases:
        sub = BugSubmission(**case["submission"])
        exp = case["expected"]
        scenario = case.get("scenario", "unknown")
        ctx = await process_bug_submission(sub)

        errors_for_case: list[dict[str, Any]] = []
        case_all_ok = True

        # --- Triage evaluation ---
        if ctx.triage is not None:
            pred_sev = ctx.triage.severity
            pred_pri = ctx.triage.priority
            pred_comp = ctx.triage.affected_component

            sev_pairs.append((exp["severity"], pred_sev))
            pri_pairs.append((exp["priority"], pred_pri))
            comp_pairs.append((exp["affected_component"], pred_comp))

            triage_ok = (
                pred_sev == exp["severity"]
                and pred_pri == exp["priority"]
                and pred_comp == exp["affected_component"]
            )
            if triage_ok:
                correct_confidences.append(ctx.triage.confidence)
            else:
                incorrect_confidences.append(ctx.triage.confidence)
                case_all_ok = False
                errors_for_case.append({
                    "agent": "triage",
                    "expected": {
                        "severity": exp["severity"],
                        "priority": exp["priority"],
                        "affected_component": exp["affected_component"],
                    },
                    "predicted": {
                        "severity": pred_sev,
                        "priority": pred_pri,
                        "affected_component": pred_comp,
                    },
                    "confidence": ctx.triage.confidence,
                    "reasoning": ctx.triage.reasoning,
                })
        else:
            case_all_ok = False
            errors_for_case.append({
                "agent": "triage",
                "error_note": ctx.orchestration_status.triage.error_note,
            })

        # --- Log Analysis evaluation (when expected exception_type is present) ---
        exp_exc = exp.get("exception_type")
        if exp_exc is not None:
            pred_exc = ctx.log_analysis.exception_type if ctx.log_analysis else None
            exc_pairs.append((str(exp_exc), str(pred_exc or "")))

            exp_fp = exp.get("failure_point", {})
            pred_fp = ctx.log_analysis.failure_point.model_dump() if (ctx.log_analysis and ctx.log_analysis.failure_point) else {}
            field_matches = {k: (pred_fp.get(k) == exp_fp.get(k)) for k in ("file", "class_name", "method", "line")}
            for k, matched in field_matches.items():
                fp_field_hits[k].append(matched)
            exact_fp = all(field_matches.values())
            fp_exact_hits.append(exact_fp)

            exp_path = set(exp.get("affected_code_path", []))
            pred_path = set(ctx.log_analysis.affected_code_path if ctx.log_analysis else [])
            overlap = (len(exp_path & pred_path) / len(exp_path)) if exp_path else (1.0 if not pred_path else 0.0)
            path_overlaps.append(overlap)

            if str(pred_exc) != str(exp_exc) or not exact_fp or overlap < 1.0:
                case_all_ok = False
                errors_for_case.append({
                    "agent": "log_analysis",
                    "expected": {
                        "exception_type": exp_exc,
                        "failure_point": exp_fp,
                        "affected_code_path": exp.get("affected_code_path", []),
                    },
                    "predicted": ctx.log_analysis.model_dump() if ctx.log_analysis else None,
                    "error_note": ctx.orchestration_status.log_analysis.error_note,
                })

        by_scenario[scenario].append(case_all_ok)

        if errors_for_case:
            record = {
                "bug_id": sub.bug_id,
                "scenario": scenario,
                "bucket": "",  # Fill in during Step 5.3 error categorization
                "mismatches": errors_for_case,
            }
            with out_mismatches.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")

    summary = {
        "total_cases": len(cases),
        "triage": {
            "severity_acc": _accuracy(sev_pairs),
            "severity_macro_f1": _macro_f1(sev_pairs),
            "priority_acc": _accuracy(pri_pairs),
            "priority_macro_f1": _macro_f1(pri_pairs),
            "component_acc": _accuracy(comp_pairs),
            "component_macro_f1": _macro_f1(comp_pairs),
            "avg_confidence_correct": round(sum(correct_confidences) / len(correct_confidences), 4) if correct_confidences else None,
            "avg_confidence_incorrect": round(sum(incorrect_confidences) / len(incorrect_confidences), 4) if incorrect_confidences else None,
        },
        "log_analysis": {
            "exception_type_acc": _accuracy(exc_pairs),
            "failure_point_exact_acc": round(sum(fp_exact_hits) / len(fp_exact_hits), 4) if fp_exact_hits else None,
            "failure_point_per_field_acc": {
                k: round(sum(v) / len(v), 4) for k, v in fp_field_hits.items() if v
            },
            "code_path_avg_recall": round(sum(path_overlaps) / len(path_overlaps), 4) if path_overlaps else None,
        },
        "scenario_pass_rate": {
            sc: round(sum(vals) / len(vals), 4) for sc, vals in by_scenario.items()
        },
        "mismatches_file": str(out_mismatches),
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    asyncio.run(evaluate_dataset())