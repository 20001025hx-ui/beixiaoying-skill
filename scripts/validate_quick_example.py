#!/usr/bin/env python3
"""Semantic validator for the quick-mode safe-draft showcase."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from validate_lesson_brief import (
    ValidationError,
    load_json,
    validate_invariants,
    validate_schema_subset,
)
from validate_quality_report import validate_quality_report


SEGMENT_PATTERN = re.compile(r"^\|\s*(QP-\d+)\s*\|\s*(\d+)\s*\|", re.MULTILINE)
SLIDE_SEGMENT_PATTERN = re.compile(
    r"^\|\s*\d+\s*\|\s*(QP-\d+)\s*\|\s*(\d+)\s*\|", re.MULTILINE
)
SLOT_PATTERN = re.compile(r"\[\[TEXTBOOK_SLOT:[a-z_]+\]\]")
ENGLISH_TOKEN_PATTERN = re.compile(r"[A-Za-z][A-Za-z_'-]*")
CANONICAL_SLOTS = frozenset(
    {
        "[[TEXTBOOK_SLOT:core_vocabulary]]",
        "[[TEXTBOOK_SLOT:core_sentence]]",
        "[[TEXTBOOK_SLOT:text_or_dialogue]]",
    }
)
FIXED_PROTOCOL_TOKENS = {
    "A",
    "B",
    "D",
    "ID",
    "LO",
    "PDF",
    "Registry",
    "Reviewer",
    "core_sentence",
    "core_vocabulary",
    "provisional",
    "text_or_dialogue",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def read_text(path: Path, case_id: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"{case_id}: cannot read {path}: {exc}") from exc


def walk_string_values(value: Any) -> list[str]:
    values: list[str] = []
    if isinstance(value, str):
        values.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            values.extend(walk_string_values(item))
    elif isinstance(value, list):
        for item in value:
            values.extend(walk_string_values(item))
    return values


def schema_protocol_tokens(*schemas: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "enum" and isinstance(item, list):
                    for enum_value in item:
                        if isinstance(enum_value, str):
                            tokens.update(ENGLISH_TOKEN_PATTERN.findall(enum_value))
                elif key == "const" and isinstance(item, str):
                    tokens.update(ENGLISH_TOKEN_PATTERN.findall(item))
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    for schema in schemas:
        visit(schema)
    return tokens


def content_tokens(text: str) -> set[str]:
    cleaned = SLOT_PATTERN.sub(" ", text)
    cleaned = re.sub(r"QR-[A-Z0-9-]+", " ", cleaned)
    cleaned = re.sub(
        r"(?<![A-Za-z0-9])(?:LO|QP)-\d+(?![A-Za-z0-9])", " ", cleaned
    )
    cleaned = re.sub(
        r"(?:input|output|stage-\d+)/[A-Za-z0-9._/-]*", " ", cleaned
    )
    cleaned = re.sub(r"[A-Za-z][A-Za-z0-9-]*\.(?:md|json)", " ", cleaned)
    return set(ENGLISH_TOKEN_PATTERN.findall(cleaned))


def validate_all_output_claims(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    lesson_schema: dict[str, Any],
    quality_schema: dict[str, Any],
    case_id: str,
) -> None:
    request_text = read_text(case_root / "input" / "user-request.md", case_id)
    allowed_tokens = (
        content_tokens(request_text)
        | schema_protocol_tokens(lesson_schema, quality_schema)
        | FIXED_PROTOCOL_TOKENS
    )
    for relative in manifest["output_files"]:
        path = case_root / relative
        raw_text = read_text(path, case_id)
        for marker in assertions["forbidden_claim_markers"]:
            require(
                marker not in raw_text,
                f"{case_id}: unsupported claim marker in {relative}: {marker}",
            )
        values = (
            walk_string_values(load_json(path))
            if path.suffix.lower() == ".json"
            else [raw_text]
        )
        unexpected = set().union(*(content_tokens(value) for value in values))
        unexpected -= allowed_tokens
        require(
            not unexpected,
            f"{case_id}: unverified English textbook tokens in {relative}: "
            f"{sorted(unexpected)!r}",
        )


def validate_request(
    request_text: str,
    brief: dict[str, Any],
    manifest: dict[str, Any],
    case_id: str,
) -> None:
    require("快速" in request_text, f"{case_id}: request lacks quick-mode cue")
    require(
        "不要先问我问题" in request_text and "不用帮我搜资源" in request_text,
        f"{case_id}: request lacks no-question/no-search boundary",
    )
    durations = {
        int(value) for value in re.findall(r"(?<!\d)(\d{2,3})\s*分钟", request_text)
    }
    require(
        durations == {brief["duration_minutes"]},
        f"{case_id}: request and LessonBrief duration mismatch",
    )
    for marker, actual in (
        ("PEP", brief["textbook"]["publisher"]),
        ("三年级", brief["grade"]),
        ("上册", brief["textbook"]["volume"]),
        ("Unit 4 We love animals", brief["lesson_scope"]["unit"]),
    ):
        require(marker in request_text, f"{case_id}: request metadata missing {marker}")
        require(actual and marker.split()[0] in actual, f"{case_id}: metadata mismatch")

    requested_deliverables = set()
    if "教案" in request_text:
        requested_deliverables.add("lesson_plan")
    if "课件大纲" in request_text:
        requested_deliverables.add("slide_plan")
    require(
        set(brief["deliverables"])
        == set(manifest["deliverable_files"])
        == requested_deliverables,
        f"{case_id}: requested deliverables mismatch",
    )


def validate_brief(
    case_root: Path,
    lesson_schema: dict[str, Any],
    assertions: dict[str, Any],
    manifest: dict[str, Any],
    case_id: str,
) -> dict[str, Any]:
    brief = load_json(case_root / "output" / "lesson-brief.json")
    validate_schema_subset(brief, lesson_schema, f"example[{case_id}].lesson_brief")
    validate_invariants(brief, case_id)
    require(brief["mode"] == "quick", f"{case_id}: expected quick mode")
    require(brief["status"] == "draft", f"{case_id}: quick safe draft must stay draft")
    require(
        brief["content_policy"] == "generic_framework",
        f"{case_id}: unverified quick case must use generic_framework",
    )
    require(
        brief["class_profile"]["source"] == "default",
        f"{case_id}: quick case must disclose default class profile",
    )
    require(
        brief["equipment"] == [],
        f"{case_id}: quick case invented equipment not provided by the user",
    )

    textbook_evidence = [
        item for item in brief["evidence"] if item["scope_type"] == "textbook_content"
    ]
    require(
        len(textbook_evidence) == 1
        and textbook_evidence[0]["level"] == "D"
        and textbook_evidence[0]["source_type"] == "unverified"
        and textbook_evidence[0]["verified"] is False,
        f"{case_id}: textbook content must remain D-level and unverified",
    )
    require(
        not any(
            item["verified"] and item["scope_type"] == "textbook_content"
            for item in brief["evidence"]
        ),
        f"{case_id}: quick case fabricated verified textbook evidence",
    )

    request_text = read_text(case_root / "input" / "user-request.md", case_id)
    validate_request(request_text, brief, manifest, case_id)
    require(
        brief["duration_minutes"] == assertions["target_duration_minutes"],
        f"{case_id}: assertion duration mismatch",
    )
    return brief


def validate_slots_and_claims(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    lesson_schema: dict[str, Any],
    quality_schema: dict[str, Any],
    case_id: str,
) -> tuple[dict[str, Any], str, str]:
    registry = load_json(case_root / "output" / "lo-registry.json")
    require(
        registry.get("status") == "provisional"
        and registry.get("evidence_level") == "D",
        f"{case_id}: LO Registry must remain provisional at D evidence",
    )
    require(
        set(assertions["required_slots"]) == CANONICAL_SLOTS,
        f"{case_id}: assertions drifted from the canonical slot protocol",
    )
    require(
        len(registry.get("slots", {})) == 3
        and set(registry["slots"].values()) == CANONICAL_SLOTS,
        f"{case_id}: LO Registry must contain exactly three canonical slots",
    )

    lesson_plan = read_text(case_root / "output" / "lesson-plan.md", case_id)
    slides = read_text(case_root / "output" / "slides-outline.md", case_id)
    ledger = read_text(case_root / "output" / "evidence-ledger.md", case_id)
    for relative, text in (
        ("output/lesson-plan.md", lesson_plan),
        ("output/slides-outline.md", slides),
        ("output/evidence-ledger.md", ledger),
    ):
        require(
            assertions["required_disclaimer"] in text,
            f"{case_id}: evidence disclaimer missing from {relative}",
        )
        require(
            set(SLOT_PATTERN.findall(text)) == CANONICAL_SLOTS,
            f"{case_id}: canonical textbook slots missing or invented in {relative}",
        )

    validate_all_output_claims(
        case_root,
        manifest,
        assertions,
        lesson_schema,
        quality_schema,
        case_id,
    )

    objectives = registry.get("objectives")
    require(
        isinstance(objectives, list) and objectives,
        f"{case_id}: provisional LO Registry requires objectives",
    )
    lo_ids = [item.get("id") for item in objectives]
    require(lo_ids == assertions["expected_lo_ids"], f"{case_id}: LO ids mismatch")
    assessment_lines = [
        line for line in lesson_plan.splitlines() if line.startswith("评价：")
    ]
    for objective in objectives:
        lo_id = objective["id"]
        teaching_anchor = objective.get("teaching_anchor")
        assessment_anchor = objective.get("assessment_anchor")
        require(
            teaching_anchor
            and teaching_anchor in lesson_plan
            and teaching_anchor in slides,
            f"{case_id}: {lo_id} teaching anchor missing from draft artifacts",
        )
        require(
            any(
                lo_id in line and assessment_anchor in line for line in assessment_lines
            ),
            f"{case_id}: {lo_id} assessment anchor missing from lesson plan",
        )
    return registry, lesson_plan, slides


def validate_duration(
    lesson_plan: str,
    slides: str,
    assertions: dict[str, Any],
    case_id: str,
) -> None:
    lesson_segments = {
        segment_id: int(minutes)
        for segment_id, minutes in SEGMENT_PATTERN.findall(lesson_plan)
    }
    slide_segments = {
        segment_id: int(minutes)
        for segment_id, minutes in SLIDE_SEGMENT_PATTERN.findall(slides)
    }
    require(
        lesson_segments == assertions["expected_segments"],
        f"{case_id}: quick lesson segment table mismatch",
    )
    require(
        slide_segments == lesson_segments,
        f"{case_id}: slide outline does not map exactly to lesson segments",
    )
    require(
        sum(lesson_segments.values()) == assertions["target_duration_minutes"],
        f"{case_id}: quick lesson duration does not sum to target",
    )


def validate_report(
    case_root: Path,
    quality_schema: dict[str, Any],
    assertions: dict[str, Any],
    brief: dict[str, Any],
    manifest: dict[str, Any],
    case_id: str,
) -> None:
    report = load_json(case_root / "output" / "quality-report.json")
    validate_quality_report(report, quality_schema, case_id)
    failed = {item["id"] for item in report["checks"] if item["status"] == "fail"}
    require(
        failed == set(assertions["expected_failed_check_ids"]) == {"QR-EXEC-001"},
        f"{case_id}: quick draft must fail only the executability gate",
    )
    require(
        report["report_status"] == "fail"
        and report["lesson_brief_status"] == brief["status"],
        f"{case_id}: quick draft report state mismatch",
    )
    require(
        report["repair_authorized"] is False
        and report["repair"]["action"] == "report_only"
        and set(report["repair"]["scope"]) == failed,
        f"{case_id}: missing source must not trigger unauthorized auto repair",
    )
    require(
        set(report["deliverables_checked"])
        == set(brief["deliverables"])
        == set(manifest["deliverable_files"]),
        f"{case_id}: reviewed deliverable set mismatch",
    )
    require(
        report["target_duration_minutes"]
        == report["planned_duration_minutes"]
        == assertions["target_duration_minutes"],
        f"{case_id}: QualityReport duration mismatch",
    )
    expected_los = set(assertions["expected_lo_ids"])
    coverage = report["lo_coverage"]
    require(
        set(coverage["registry"])
        == set(coverage["in_lesson_plan"])
        == set(coverage["in_assessment"])
        == expected_los,
        f"{case_id}: provisional LO coverage mismatch",
    )
    executable_check = next(
        item for item in report["checks"] if item["id"] == "QR-EXEC-001"
    )
    require(
        "仍未填充" in executable_check["evidence"]
        and set(SLOT_PATTERN.findall(executable_check["evidence"])) == CANONICAL_SLOTS,
        f"{case_id}: executability failure is not tied to all canonical slots",
    )


def validate_quick_safe_draft(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    lesson_schema: dict[str, Any],
    quality_schema: dict[str, Any],
    case_id: str,
) -> None:
    require(
        manifest.get("kind") == "quick_safe_draft",
        f"{case_id}: wrong example kind",
    )
    brief = validate_brief(
        case_root, lesson_schema, assertions, manifest, case_id
    )
    _, lesson_plan, slides = validate_slots_and_claims(
        case_root,
        manifest,
        assertions,
        lesson_schema,
        quality_schema,
        case_id,
    )
    validate_duration(lesson_plan, slides, assertions, case_id)
    validate_report(
        case_root, quality_schema, assertions, brief, manifest, case_id
    )
