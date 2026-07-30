#!/usr/bin/env python3
"""Validate checked-in, reproducible lesson-planning examples."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

from validate_lesson_brief import (  # noqa: E402
    ValidationError,
    load_json,
    validate_invariants,
    validate_schema_subset,
)
from validate_quality_report import validate_quality_report  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_ROOT = ROOT / "examples"
LESSON_SCHEMA_PATH = ROOT / "schemas" / "lesson-brief.schema.json"
QUALITY_SCHEMA_PATH = ROOT / "schemas" / "quality-report.schema.json"
SEGMENT_PATTERN = re.compile(r"^\|\s*(LP-\d+)\s*\|\s*(\d+)\s*\|", re.MULTILINE)
MODE_MARKERS = {
    "full": ("完整备课", "完整备一节", "全套"),
    "quick": ("快速备课", "快速出稿", "先给初稿"),
    "adapt": ("基于现有材料改", "按我提供的材料改", "其他部分不动"),
    "review": ("审查", "审阅", "检查现有", "只列问题"),
}
DELIVERABLE_MARKERS = {
    "lesson_plan": ("教案",),
    "slide_plan": ("课件大纲",),
    "teacher_script": ("课堂逐字稿", "逐字稿"),
    "exercises": ("课堂练习", "练习"),
    "differentiation": ("分层支持",),
    "homework": ("分层作业",),
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def safe_case_path(case_root: Path, relative: str, case_id: str) -> Path:
    candidate = Path(relative)
    require(not candidate.is_absolute(), f"{case_id}: absolute path forbidden: {relative}")
    resolved_root = case_root.resolve()
    resolved = (case_root / candidate).resolve()
    require(
        resolved == resolved_root or resolved_root in resolved.parents,
        f"{case_id}: path escapes example directory: {relative}",
    )
    return resolved


def read_text(path: Path, case_id: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"{case_id}: cannot read {path}: {exc}") from exc


def infer_request_contract(request_text: str, case_id: str) -> dict[str, Any]:
    mode_hits = [
        mode
        for mode, markers in MODE_MARKERS.items()
        if any(marker in request_text for marker in markers)
    ]
    require(
        len(mode_hits) == 1,
        f"{case_id}: request must contain exactly one recognizable mode cue",
    )

    durations = {
        int(value) for value in re.findall(r"(?<!\d)(\d{2,3})\s*分钟", request_text)
    }
    require(
        len(durations) == 1,
        f"{case_id}: request must contain one unambiguous duration",
    )

    deliverables = {
        deliverable
        for deliverable, markers in DELIVERABLE_MARKERS.items()
        if any(marker in request_text for marker in markers)
    }
    require(deliverables, f"{case_id}: request contains no recognized deliverables")
    return {
        "mode": mode_hits[0],
        "duration_minutes": durations.pop(),
        "deliverables": deliverables,
    }


def validate_manifest(
    case_root: Path, manifest: dict[str, Any], case_id: str
) -> tuple[list[str], list[str], list[str]]:
    require(manifest.get("schema_version") == "1.0", f"{case_id}: bad manifest version")
    require(manifest.get("example_id") == case_id, f"{case_id}: manifest id mismatch")

    groups: list[list[str]] = []
    for key in ("input_files", "output_files", "support_files"):
        value = manifest.get(key)
        require(
            isinstance(value, list) and value and all(isinstance(item, str) for item in value),
            f"{case_id}: {key} must be a non-empty string array",
        )
        groups.append(value)

    input_files, output_files, support_files = groups
    declared_files = input_files + output_files + support_files
    require(
        len(declared_files) == len(set(declared_files)),
        f"{case_id}: manifest contains duplicate file declarations",
    )

    for relative in declared_files:
        path = safe_case_path(case_root, relative, case_id)
        require(path.is_file(), f"{case_id}: declared file missing: {relative}")

    actual_files = {
        path.relative_to(case_root).as_posix()
        for path in case_root.rglob("*")
        if path.is_file()
    }
    expected_files = set(declared_files) | {"manifest.json"}
    require(
        actual_files == expected_files,
        f"{case_id}: manifest inventory mismatch; "
        f"missing={sorted(expected_files - actual_files)!r}, "
        f"undeclared={sorted(actual_files - expected_files)!r}",
    )

    deliverable_files = manifest.get("deliverable_files")
    require(
        isinstance(deliverable_files, dict) and deliverable_files,
        f"{case_id}: deliverable_files must be a non-empty object",
    )
    for deliverable, relative in deliverable_files.items():
        require(
            isinstance(deliverable, str) and isinstance(relative, str),
            f"{case_id}: invalid deliverable file mapping",
        )
        require(
            relative in output_files,
            f"{case_id}: deliverable {deliverable} points outside output_files",
        )

    return input_files, output_files, support_files


def validate_lesson_brief(
    case_root: Path,
    assertions: dict[str, Any],
    lesson_schema: dict[str, Any],
    case_id: str,
) -> dict[str, Any]:
    brief = load_json(case_root / "output" / "lesson-brief.json")
    validate_schema_subset(brief, lesson_schema, f"example[{case_id}].lesson_brief")
    validate_invariants(brief, case_id)

    expected_pairs = {
        "mode": "expected_mode",
        "status": "expected_brief_status",
        "content_policy": "expected_content_policy",
        "duration_minutes": "target_duration_minutes",
    }
    for brief_key, assertion_key in expected_pairs.items():
        require(
            brief[brief_key] == assertions[assertion_key],
            f"{case_id}: LessonBrief {brief_key} does not match assertions",
        )

    verified_textbook_evidence = [
        item
        for item in brief["evidence"]
        if item["verified"]
        and item["level"] in {"A", "B"}
        and item["scope_type"] == "textbook_content"
    ]
    require(
        verified_textbook_evidence,
        f"{case_id}: ready flagship example requires verified content evidence",
    )
    require(
        all(item["citation"] for item in verified_textbook_evidence),
        f"{case_id}: verified content evidence requires citations",
    )
    return brief


def validate_lo_registry(
    case_root: Path, assertions: dict[str, Any], case_id: str
) -> tuple[list[str], dict[str, list[str]]]:
    registry = load_json(case_root / "output" / "lo-registry.json")
    require(registry.get("schema_version") == "1.0", f"{case_id}: bad LO version")
    objectives = registry.get("objectives")
    require(
        isinstance(objectives, list) and objectives,
        f"{case_id}: LO Registry requires objectives",
    )
    actual_ids = [item.get("id") for item in objectives]
    expected_ids = assertions["expected_lo_ids"]
    require(actual_ids == expected_ids, f"{case_id}: LO Registry ids mismatch")
    require(len(actual_ids) == len(set(actual_ids)), f"{case_id}: duplicate LO ids")

    semantic_anchors: dict[str, list[str]] = {}
    for objective in objectives:
        for key in (
            "id",
            "outcome",
            "success_criteria",
            "semantic_anchors",
            "teaching_evidence",
            "assessment_evidence",
        ):
            require(objective.get(key), f"{case_id}: {objective.get('id')} missing {key}")
        anchors = objective["semantic_anchors"]
        require(
            isinstance(anchors, list)
            and all(isinstance(anchor, str) and anchor for anchor in anchors),
            f"{case_id}: {objective['id']} semantic_anchors must be strings",
        )
        semantic_anchors[objective["id"]] = anchors
    return actual_ids, semantic_anchors


def validate_duration(
    case_root: Path, assertions: dict[str, Any], case_id: str
) -> None:
    lesson_plan = read_text(case_root / "output" / "lesson-plan.md", case_id)
    matches = SEGMENT_PATTERN.findall(lesson_plan)
    actual_segments = {segment_id: int(minutes) for segment_id, minutes in matches}
    expected_segments = assertions["expected_segments"]
    require(actual_segments == expected_segments, f"{case_id}: lesson segments mismatch")
    require(
        sum(actual_segments.values()) == assertions["target_duration_minutes"],
        f"{case_id}: lesson segments do not sum to target duration",
    )


def validate_artifact_alignment(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    input_files: list[str],
    output_files: list[str],
    support_files: list[str],
    lo_ids: list[str],
    semantic_anchors: dict[str, list[str]],
    case_id: str,
) -> None:
    expected_deliverables = set(assertions["expected_deliverables"])
    require(
        set(manifest["deliverable_files"]) == expected_deliverables,
        f"{case_id}: manifest deliverables mismatch",
    )

    for lo_id, relative_files in assertions["lo_required_in_files"].items():
        require(lo_id in lo_ids, f"{case_id}: assertion references unknown {lo_id}")
        for relative in relative_files:
            text = read_text(safe_case_path(case_root, relative, case_id), case_id)
            require(lo_id in text, f"{case_id}: {lo_id} missing from {relative}")
            require(
                any(
                    anchor.casefold() in text.casefold()
                    for anchor in semantic_anchors[lo_id]
                ),
                f"{case_id}: {lo_id} has no semantic anchor in {relative}",
            )

    for relative, phrases in assertions["required_phrases"].items():
        text = read_text(safe_case_path(case_root, relative, case_id), case_id)
        for phrase in phrases:
            require(phrase in text, f"{case_id}: {phrase!r} missing from {relative}")

    scan_files = input_files + output_files + [
        item for item in support_files if item != "assertions.json"
    ]
    for relative in scan_files:
        path = safe_case_path(case_root, relative, case_id)
        if path.suffix.lower() not in {".md", ".json", ".txt"}:
            continue
        text = read_text(path, case_id)
        for marker in assertions["forbidden_markers"]:
            require(marker not in text, f"{case_id}: forbidden marker in {relative}: {marker}")

    source_text = read_text(case_root / "input" / "source-material.md", case_id)
    require(
        "非真实教材" in source_text,
        f"{case_id}: public source material must state its copyright boundary",
    )


def validate_input_contract(
    case_root: Path,
    manifest: dict[str, Any],
    brief: dict[str, Any],
    report: dict[str, Any],
    case_id: str,
) -> None:
    request_text = read_text(case_root / "input" / "user-request.md", case_id)
    inferred = infer_request_contract(request_text, case_id)
    require(brief["mode"] == inferred["mode"], f"{case_id}: mode conflicts with request")
    require(
        brief["duration_minutes"] == inferred["duration_minutes"],
        f"{case_id}: duration conflicts with request",
    )
    require(
        set(brief["deliverables"]) == inferred["deliverables"],
        f"{case_id}: LessonBrief deliverables conflict with request",
    )
    require(
        set(manifest["deliverable_files"]) == inferred["deliverables"],
        f"{case_id}: manifest deliverables conflict with request",
    )
    require(
        set(report["deliverables_checked"]) == inferred["deliverables"],
        f"{case_id}: reviewed deliverables conflict with request",
    )

    profile = load_json(case_root / "input" / "class-profile.json")
    require(brief["grade"] == profile["grade"], f"{case_id}: grade conflicts with profile")
    require(
        brief["class_profile"]["level"] == profile["level"],
        f"{case_id}: class level conflicts with profile",
    )
    require(
        brief["class_profile"]["class_tone"] == profile["class_tone"],
        f"{case_id}: class tone conflicts with profile",
    )
    require(
        set(brief["equipment"]) == set(profile["equipment"]),
        f"{case_id}: equipment conflicts with profile",
    )


def validate_report(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    quality_schema: dict[str, Any],
    brief: dict[str, Any],
    lo_ids: list[str],
    case_id: str,
) -> dict[str, Any]:
    report = load_json(case_root / "output" / "quality-report.json")
    validate_quality_report(report, quality_schema, case_id)

    require(
        report["report_status"] == assertions["expected_report_status"],
        f"{case_id}: QualityReport status mismatch",
    )
    require(
        report["lesson_brief_status"] == brief["status"],
        f"{case_id}: report and LessonBrief status mismatch",
    )
    require(
        report["target_duration_minutes"] == assertions["target_duration_minutes"]
        and report["planned_duration_minutes"] == assertions["target_duration_minutes"],
        f"{case_id}: report duration mismatch",
    )

    expected_deliverables = set(assertions["expected_deliverables"])
    require(
        set(brief["deliverables"]) == expected_deliverables,
        f"{case_id}: LessonBrief deliverables mismatch",
    )
    require(
        set(report["deliverables_checked"]) == expected_deliverables,
        f"{case_id}: QualityReport deliverables mismatch",
    )
    require(
        set(manifest["deliverable_files"]) == expected_deliverables,
        f"{case_id}: manifest deliverables mismatch",
    )
    require(
        report["lo_coverage"]["registry"] == lo_ids
        and report["lo_coverage"]["in_lesson_plan"] == lo_ids
        and report["lo_coverage"]["in_assessment"] == lo_ids,
        f"{case_id}: QualityReport LO coverage mismatch",
    )
    require(
        all(item["status"] == "pass" for item in report["checks"]),
        f"{case_id}: passing showcase contains a non-pass check",
    )
    return report


def validate_case(
    case_root: Path,
    lesson_schema: dict[str, Any],
    quality_schema: dict[str, Any],
) -> str:
    manifest = load_json(case_root / "manifest.json")
    case_id = manifest.get("example_id", case_root.name)
    require(isinstance(case_id, str) and case_id, f"{case_root}: invalid example id")
    input_files, output_files, support_files = validate_manifest(
        case_root, manifest, case_id
    )
    assertions = load_json(case_root / "assertions.json")
    kind = manifest.get("kind", "full_pack")
    if kind == "review_repair_pair":
        from validate_review_repair_example import validate_review_repair_pair

        validate_review_repair_pair(
            case_root,
            manifest,
            assertions,
            lesson_schema,
            quality_schema,
            case_id,
        )
        return case_id
    if kind == "quick_safe_draft":
        from validate_quick_example import validate_quick_safe_draft

        validate_quick_safe_draft(
            case_root,
            manifest,
            assertions,
            lesson_schema,
            quality_schema,
            case_id,
        )
        return case_id
    require(kind == "full_pack", f"{case_id}: unsupported example kind {kind}")

    brief = validate_lesson_brief(case_root, assertions, lesson_schema, case_id)
    lo_ids, semantic_anchors = validate_lo_registry(case_root, assertions, case_id)
    validate_duration(case_root, assertions, case_id)
    validate_artifact_alignment(
        case_root,
        manifest,
        assertions,
        input_files,
        output_files,
        support_files,
        lo_ids,
        semantic_anchors,
        case_id,
    )
    report = validate_report(
        case_root,
        manifest,
        assertions,
        quality_schema,
        brief,
        lo_ids,
        case_id,
    )
    validate_input_contract(case_root, manifest, brief, report, case_id)
    return case_id


def discover_cases(arguments: list[str]) -> list[Path]:
    if arguments:
        cases: list[Path] = []
        for argument in arguments:
            path = Path(argument)
            if not path.is_absolute():
                path = (Path.cwd() / path).resolve()
            if path.name == "manifest.json":
                path = path.parent
            cases.append(path)
        return cases
    return sorted(path.parent for path in EXAMPLES_ROOT.glob("*/manifest.json"))


def main() -> int:
    try:
        lesson_schema = load_json(LESSON_SCHEMA_PATH)
        quality_schema = load_json(QUALITY_SCHEMA_PATH)
        cases = discover_cases(sys.argv[1:])
        require(cases, "No reproducible examples found")

        for case_root in cases:
            require(case_root.is_dir(), f"Example directory not found: {case_root}")
            case_id = validate_case(case_root, lesson_schema, quality_schema)
            print(f"PASS {case_id}")

        noun = "example" if len(cases) == 1 else "examples"
        print(f"Validated {len(cases)} reproducible lesson-planning {noun}.")
        return 0
    except (ValidationError, KeyError, TypeError, ValueError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
