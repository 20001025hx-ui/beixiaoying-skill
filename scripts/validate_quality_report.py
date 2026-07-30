#!/usr/bin/env python3
"""Validate QualityReport positive and negative fixtures."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

from validate_lesson_brief import (  # noqa: E402
    ValidationError,
    load_json,
    validate_schema_subset,
    walk_strings,
)


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "quality-report.schema.json"
CASES_PATH = ROOT / "tests" / "quality-report-cases.json"
INVALID_CASES_PATH = ROOT / "tests" / "quality-report-invalid-cases.json"
DERIVED_CASES_PATH = ROOT / "tests" / "quality-report-derived-cases.json"

REQUIRED_CATEGORIES = {
    "evidence",
    "duration",
    "lo_alignment",
    "assessment_alignment",
    "class_profile",
    "executability",
    "deliverable_completeness",
    "factual_consistency",
}


def validate_checks(report: dict[str, Any], case_id: str) -> None:
    checks = report["checks"]
    ids = [item["id"] for item in checks]
    if len(ids) != len(set(ids)):
        raise ValidationError(f"{case_id}: check ids must be unique")

    categories = {item["category"] for item in checks}
    missing_categories = sorted(REQUIRED_CATEGORIES - categories)
    if missing_categories:
        raise ValidationError(
            f"{case_id}: missing quality categories {missing_categories!r}"
        )

    for item in checks:
        status = item["status"]
        suggested_fix = item["suggested_fix"]
        location = item["location"]
        if status == "fail":
            if not isinstance(suggested_fix, str) or not suggested_fix.strip():
                raise ValidationError(
                    f"{case_id}.{item['id']}: failed check requires suggested_fix"
                )
            if not isinstance(location, str) or not location.strip():
                raise ValidationError(
                    f"{case_id}.{item['id']}: failed check requires location"
                )
        elif suggested_fix is not None:
            raise ValidationError(
                f"{case_id}.{item['id']}: non-failed check must not suggest a fix"
            )
        if status == "not_applicable" and location is not None:
            raise ValidationError(
                f"{case_id}.{item['id']}: not_applicable check location must be null"
            )


def validate_summary(report: dict[str, Any], case_id: str) -> None:
    checks = report["checks"]
    summary = report["summary"]
    passed = sum(item["status"] == "pass" for item in checks)
    failed = sum(item["status"] == "fail" for item in checks)
    not_applicable = sum(item["status"] == "not_applicable" for item in checks)
    blocking = sum(
        item["status"] == "fail" and item["severity"] in {"critical", "high"}
        for item in checks
    )
    expected = {
        "total": len(checks),
        "passed": passed,
        "failed": failed,
        "not_applicable": not_applicable,
        "blocking_issues": blocking,
    }
    if summary != expected:
        raise ValidationError(
            f"{case_id}: summary counts do not match checks; "
            f"expected {expected!r}, got {summary!r}"
        )


def validate_lo_coverage(report: dict[str, Any], case_id: str) -> None:
    coverage = report["lo_coverage"]
    registry = set(coverage["registry"])
    in_plan = set(coverage["in_lesson_plan"])
    in_assessment = set(coverage["in_assessment"])
    expected_missing_plan = registry - in_plan
    expected_unknown = (in_plan | in_assessment) - registry
    expected_missing_assessment = (
        registry - in_assessment if coverage["assessment_required"] else set()
    )

    comparisons = {
        "missing_in_lesson_plan": expected_missing_plan,
        "missing_in_assessment": expected_missing_assessment,
        "unknown_references": expected_unknown,
    }
    for field, expected in comparisons.items():
        actual = set(coverage[field])
        if actual != expected:
            raise ValidationError(
                f"{case_id}: {field} must equal {sorted(expected)!r}, "
                f"got {sorted(actual)!r}"
            )


def validate_report_state(report: dict[str, Any], case_id: str) -> None:
    report_status = report["report_status"]
    lesson_status = report["lesson_brief_status"]
    repair_authorized = report["repair_authorized"]
    checks = report["checks"]
    coverage = report["lo_coverage"]
    repair = report["repair"]
    failed_checks = [item for item in checks if item["status"] == "fail"]
    failed_check_ids = {item["id"] for item in failed_checks}

    if repair["attempt"] > repair["max_attempts"]:
        raise ValidationError(f"{case_id}: repair attempt exceeds max_attempts")

    if lesson_status == "blocked" and report_status != "blocked":
        raise ValidationError(
            f"{case_id}: blocked LessonBrief requires blocked QualityReport"
        )
    if report_status == "blocked" and lesson_status != "blocked":
        raise ValidationError(
            f"{case_id}: blocked QualityReport requires blocked LessonBrief"
        )

    if report_status == "pass":
        if failed_checks:
            raise ValidationError(f"{case_id}: pass report cannot contain failed checks")
        statuses_by_category = {
            category: [
                item["status"] for item in checks if item["category"] == category
            ]
            for category in REQUIRED_CATEGORIES
        }
        mandatory_categories = {
            "evidence",
            "duration",
            "lo_alignment",
            "deliverable_completeness",
            "factual_consistency",
        }
        if coverage["assessment_required"]:
            mandatory_categories.add("assessment_alignment")
        classroom_outputs = {
            "lesson_plan",
            "teacher_script",
            "activities",
            "differentiation",
            "homework",
            "teaching_pack",
        }
        if classroom_outputs & set(report["deliverables_checked"]):
            mandatory_categories.update({"class_profile", "executability"})
        if any(
            not statuses_by_category[category]
            or any(status != "pass" for status in statuses_by_category[category])
            for category in mandatory_categories
        ):
            raise ValidationError(
                f"{case_id}: pass report requires applicable core checks to pass"
            )
        if report["planned_duration_minutes"] != report["target_duration_minutes"]:
            raise ValidationError(f"{case_id}: pass report requires exact duration")
        if (
            coverage["missing_in_lesson_plan"]
            or coverage["unknown_references"]
            or (
                coverage["assessment_required"]
                and coverage["missing_in_assessment"]
            )
        ):
            raise ValidationError(
                f"{case_id}: pass report requires complete LO coverage"
            )
        if repair != {
            "required": False,
            "action": "none",
            "scope": [],
            "max_attempts": 0,
            "attempt": 0,
        }:
            raise ValidationError(f"{case_id}: pass report must disable repair")

    if report_status == "fail":
        if not failed_checks:
            raise ValidationError(f"{case_id}: fail report requires failed checks")
        if set(repair["scope"]) != failed_check_ids:
            raise ValidationError(
                f"{case_id}: repair.scope must equal failed check ids"
            )
        if repair_authorized:
            if repair["max_attempts"] < 1:
                raise ValidationError(
                    f"{case_id}: authorized repair requires max_attempts >= 1"
                )
            if repair["attempt"] < repair["max_attempts"]:
                if (
                    repair["required"] is not True
                    or repair["action"] != "auto_repair"
                ):
                    raise ValidationError(
                        f"{case_id}: authorized fail report requires auto_repair"
                    )
            elif (
                repair["required"] is not False
                or repair["action"] != "report_only"
            ):
                raise ValidationError(
                    f"{case_id}: repair limit reached; auto_repair forbidden"
                )
        elif (
            repair["required"] is not False
            or repair["action"] != "report_only"
            or repair["max_attempts"] != 0
            or repair["attempt"] != 0
        ):
            raise ValidationError(
                f"{case_id}: unauthorized fail report requires report_only"
            )

    if report_status == "blocked":
        blocking_categories = {
            item["category"] for item in failed_checks
        } & {"evidence", "deliverable_completeness"}
        if not blocking_categories:
            raise ValidationError(
                f"{case_id}: blocked report requires evidence or deliverable failure"
            )
        if (
            repair["required"] is not False
            or repair["action"] != "user_input"
            or not repair["scope"]
            or repair["max_attempts"] != 0
            or repair["attempt"] != 0
        ):
            raise ValidationError(
                f"{case_id}: blocked report requires user_input without auto repair"
            )


def validate_quality_report(
    report: dict[str, Any], schema: dict[str, Any], case_id: str
) -> None:
    validate_schema_subset(report, schema, f"case[{case_id}].report")
    walk_strings(report)
    validate_checks(report, case_id)
    validate_summary(report, case_id)
    validate_lo_coverage(report, case_id)
    validate_report_state(report, case_id)


def apply_mutations(value: dict[str, Any], mutations: list[dict[str, Any]]) -> None:
    for mutation in mutations:
        path = mutation["path"]
        if not isinstance(path, list) or not path:
            raise ValidationError("Mutation path must be a non-empty array")
        target: Any = value
        for segment in path[:-1]:
            target = target[segment]
        target[path[-1]] = mutation["value"]


def main() -> int:
    schema = load_json(SCHEMA_PATH)
    if len(sys.argv) > 2:
        raise ValidationError(
            "Usage: validate_quality_report.py [quality-report.json]"
        )
    if len(sys.argv) == 2:
        report_path = Path(sys.argv[1]).resolve()
        report = load_json(report_path)
        if not isinstance(report, dict):
            raise ValidationError(f"{report_path}: expected a report object")
        validate_quality_report(report, schema, report_path.stem)
        print(f"PASS {report_path}")
        return 0

    cases = load_json(CASES_PATH)
    derived_cases = load_json(DERIVED_CASES_PATH)
    invalid_cases = load_json(INVALID_CASES_PATH)
    if not isinstance(cases, list) or not cases:
        raise ValidationError(f"{CASES_PATH}: expected a non-empty array")
    if not isinstance(derived_cases, list) or not derived_cases:
        raise ValidationError(f"{DERIVED_CASES_PATH}: expected a non-empty array")
    if not isinstance(invalid_cases, list) or not invalid_cases:
        raise ValidationError(f"{INVALID_CASES_PATH}: expected a non-empty array")

    positive_by_id: dict[str, dict[str, Any]] = {}
    for case in cases:
        case_id = case.get("id")
        report = case.get("report")
        if not isinstance(case_id, str) or not isinstance(report, dict):
            raise ValidationError("Positive fixture requires id and report")
        if case_id in positive_by_id:
            raise ValidationError(f"Duplicate positive fixture id: {case_id}")
        validate_quality_report(report, schema, case_id)
        positive_by_id[case_id] = report
        print(f"PASS {case_id}")

    for case in derived_cases:
        case_id = case.get("id")
        base_case = case.get("base_case")
        mutations = case.get("mutations")
        if (
            not isinstance(case_id, str)
            or base_case not in positive_by_id
            or not isinstance(mutations, list)
        ):
            raise ValidationError(f"{case_id}: invalid derived fixture shape")
        report = copy.deepcopy(positive_by_id[base_case])
        apply_mutations(report, mutations)
        validate_quality_report(report, schema, case_id)
        positive_by_id[case_id] = report
        print(f"PASS derived {case_id}")

    for case in invalid_cases:
        case_id = case.get("id")
        base_case = case.get("base_case")
        mutations = case.get("mutations")
        expected_error = case.get("expected_error_contains")
        if (
            not isinstance(case_id, str)
            or base_case not in positive_by_id
            or not isinstance(mutations, list)
            or not isinstance(expected_error, str)
        ):
            raise ValidationError(f"{case_id}: invalid negative fixture shape")
        report = copy.deepcopy(positive_by_id[base_case])
        apply_mutations(report, mutations)
        try:
            validate_quality_report(report, schema, case_id)
        except ValidationError as exc:
            if expected_error not in str(exc):
                raise ValidationError(
                    f"{case_id}: expected error containing {expected_error!r}, "
                    f"got {exc!r}"
                ) from exc
            print(f"PASS invalid {case_id}")
        else:
            raise ValidationError(f"{case_id}: invalid fixture was not rejected")

    print(
        f"Validated {len(cases)} base positive, {len(derived_cases)} derived positive "
        f"and {len(invalid_cases)} negative QualityReport cases."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValidationError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        raise SystemExit(1)
