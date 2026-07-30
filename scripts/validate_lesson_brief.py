#!/usr/bin/env python3
"""Validate LessonBrief fixtures without third-party dependencies."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "lesson-brief.schema.json"
CASES_PATH = ROOT / "tests" / "lesson-brief-cases.json"
INVALID_CASES_PATH = ROOT / "tests" / "lesson-brief-invalid-cases.json"


class ValidationError(Exception):
    pass


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"{path}: {exc}") from exc


def matches_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    raise ValidationError(f"Unsupported schema type: {expected}")


def validate_schema_subset(value: Any, schema: dict[str, Any], path: str) -> None:
    if "const" in schema and value != schema["const"]:
        raise ValidationError(f"{path}: expected const {schema['const']!r}, got {value!r}")

    if "enum" in schema and value not in schema["enum"]:
        raise ValidationError(f"{path}: {value!r} is not in {schema['enum']!r}")

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed_types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(matches_type(value, item) for item in allowed_types):
            raise ValidationError(
                f"{path}: expected type {allowed_types!r}, got {type(value).__name__}"
            )

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for required in schema.get("required", []):
            if required not in value:
                raise ValidationError(f"{path}: missing required property {required!r}")
        if schema.get("additionalProperties") is False:
            extras = sorted(set(value) - set(properties))
            if extras:
                raise ValidationError(f"{path}: unexpected properties {extras!r}")
        for key, item in value.items():
            child_schema = properties.get(key)
            if child_schema is not None:
                validate_schema_subset(item, child_schema, f"{path}.{key}")

    if isinstance(value, list):
        min_items = schema.get("minItems")
        if min_items is not None and len(value) < min_items:
            raise ValidationError(f"{path}: expected at least {min_items} items")
        if schema.get("uniqueItems"):
            serialized = [json.dumps(item, ensure_ascii=False, sort_keys=True) for item in value]
            if len(serialized) != len(set(serialized)):
                raise ValidationError(f"{path}: items must be unique")
        item_schema = schema.get("items")
        if item_schema is not None:
            for index, item in enumerate(value):
                validate_schema_subset(item, item_schema, f"{path}[{index}]")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        if min_length is not None and len(value) < min_length:
            raise ValidationError(f"{path}: expected length >= {min_length}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            raise ValidationError(f"{path}: expected value >= {minimum}")
        if maximum is not None and value > maximum:
            raise ValidationError(f"{path}: expected value <= {maximum}")


def walk_strings(value: Any, path: str = "$") -> None:
    if isinstance(value, str) and value == "":
        raise ValidationError(f"{path}: empty strings are forbidden; use null or unknown")
    if isinstance(value, dict):
        for key, item in value.items():
            walk_strings(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            walk_strings(item, f"{path}[{index}]")


def validate_invariants(brief: dict[str, Any], case_id: str) -> None:
    mode = brief["mode"]
    status = brief["status"]
    content_policy = brief["content_policy"]
    deliverables = set(brief["deliverables"])
    evidence = brief["evidence"]

    if status == "blocked" and not brief["open_questions"]:
        raise ValidationError(f"{case_id}: blocked briefs require open_questions")

    if mode == "quick":
        required = {"lesson_plan", "slide_plan"}
        if not required.issubset(deliverables):
            raise ValidationError(f"{case_id}: quick mode requires {sorted(required)!r}")
        if brief["duration_minutes"] != 40:
            raise ValidationError(f"{case_id}: quick fixture must exercise the 40-minute default")
        if brief["class_profile"]["source"] != "default":
            raise ValidationError(f"{case_id}: quick fixture must mark class profile as default")

    if mode == "review":
        if deliverables != {"review_report"}:
            raise ValidationError(f"{case_id}: review mode must not silently add generation outputs")

    allowed_policies = {
        "full": {"textbook_aligned"},
        "quick": {"textbook_aligned", "generic_framework"},
        "single": {"textbook_aligned"},
        "adapt": {"source_bound"},
        "review": {"review_only"},
    }
    if content_policy not in allowed_policies[mode]:
        raise ValidationError(
            f"{case_id}: mode {mode} does not allow content_policy {content_policy}"
        )

    expected_source_levels = {
        "user_material": "A",
        "official_source": "B",
        "secondary_source": "C",
        "unverified": "D",
    }
    for index, item in enumerate(evidence):
        expected_level = expected_source_levels[item["source_type"]]
        if item["level"] != expected_level:
            raise ValidationError(
                f"{case_id}.evidence[{index}]: source_type requires level {expected_level}"
            )
        expected_verified = item["level"] in {"A", "B"}
        if item["verified"] is not expected_verified:
            raise ValidationError(
                f"{case_id}.evidence[{index}]: verified must be {expected_verified}"
            )

    verified_scopes = {
        (item["level"], item["scope_type"])
        for item in evidence
        if item["verified"]
    }
    if status == "ready":
        if content_policy == "generic_framework":
            raise ValidationError(f"{case_id}: generic_framework cannot be ready")
        if content_policy == "textbook_aligned":
            if not any(
                level in {"A", "B"} and scope_type == "textbook_content"
                for level, scope_type in verified_scopes
            ):
                raise ValidationError(
                    f"{case_id}: textbook_aligned ready requires verified A/B "
                    "textbook_content evidence"
                )
        if content_policy == "source_bound":
            if ("A", "existing_artifact") not in verified_scopes:
                raise ValidationError(
                    f"{case_id}: source_bound ready requires verified A "
                    "existing_artifact evidence"
                )
        if content_policy == "review_only":
            if ("A", "existing_artifact") not in verified_scopes:
                raise ValidationError(
                    f"{case_id}: review_only ready requires verified A "
                    "existing_artifact evidence"
                )

    walk_strings(brief)


def main() -> int:
    schema = load_json(SCHEMA_PATH)
    cases = load_json(CASES_PATH)
    if not isinstance(cases, list) or not cases:
        raise ValidationError(f"{CASES_PATH}: expected a non-empty array")

    seen_ids: set[str] = set()
    for case in cases:
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id:
            raise ValidationError("Each case requires a non-empty string id")
        if case_id in seen_ids:
            raise ValidationError(f"Duplicate case id: {case_id}")
        seen_ids.add(case_id)

        brief = case.get("expected_brief")
        if not isinstance(brief, dict):
            raise ValidationError(f"{case_id}: expected_brief must be an object")
        validate_schema_subset(brief, schema, f"case[{case_id}].expected_brief")
        validate_invariants(brief, case_id)
        print(f"PASS {case_id}")

    invalid_cases = load_json(INVALID_CASES_PATH)
    if not isinstance(invalid_cases, list) or not invalid_cases:
        raise ValidationError(f"{INVALID_CASES_PATH}: expected a non-empty array")
    for case in invalid_cases:
        case_id = case.get("id", "<missing-id>")
        brief = case.get("brief")
        expected_error = case.get("expected_error_contains")
        if not isinstance(brief, dict) or not isinstance(expected_error, str):
            raise ValidationError(f"{case_id}: invalid negative fixture shape")
        try:
            validate_schema_subset(brief, schema, f"invalid[{case_id}].brief")
            validate_invariants(brief, case_id)
        except ValidationError as exc:
            if expected_error not in str(exc):
                raise ValidationError(
                    f"{case_id}: expected error containing {expected_error!r}, got {exc!r}"
                ) from exc
            print(f"PASS invalid {case_id}")
        else:
            raise ValidationError(f"{case_id}: invalid fixture was not rejected")

    print(
        f"Validated {len(cases)} positive and {len(invalid_cases)} negative "
        "LessonBrief cases."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValidationError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        raise SystemExit(1)
