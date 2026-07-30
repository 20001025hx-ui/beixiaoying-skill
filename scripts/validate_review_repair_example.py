#!/usr/bin/env python3
"""Semantic validator for the review-only to authorized-repair showcase."""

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


SECTION_PATTERN = re.compile(
    r"^##\s+(RP-\d+)\b[^\n]*\((\d+)\s+min\)[^\n]*$", re.MULTILINE
)
LO_PATTERN = re.compile(r"\bLO-\d+\b")
ASSESSMENT_PATTERN = re.compile(r"^Assessment:\s*(.+)$", re.MULTILINE)
TARGET_PATTERN = re.compile(r"目标时长：(\d+)\s*分钟")
LOCATION_PATTERN = re.compile(r"RP-\d+")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def read_text(path: Path, case_id: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"{case_id}: cannot read {path}: {exc}") from exc


def validate_registry(registry: dict[str, Any], case_id: str) -> list[dict[str, Any]]:
    require(registry.get("schema_version") == "1.0", f"{case_id}: bad LO version")
    objectives = registry.get("objectives")
    require(isinstance(objectives, list) and objectives, f"{case_id}: empty LO Registry")
    ids = [item.get("id") for item in objectives]
    require(
        all(isinstance(lo_id, str) and LO_PATTERN.fullmatch(lo_id) for lo_id in ids),
        f"{case_id}: invalid LO id",
    )
    require(len(ids) == len(set(ids)), f"{case_id}: duplicate LO ids")
    for objective in objectives:
        for key in ("outcome", "success_criteria", "teaching_anchors", "assessment_anchors"):
            require(objective.get(key), f"{case_id}: {objective['id']} missing {key}")
        for key in ("teaching_anchors", "assessment_anchors"):
            require(
                isinstance(objective[key], list)
                and all(isinstance(item, str) and item for item in objective[key]),
                f"{case_id}: {objective['id']} {key} must be non-empty strings",
            )
    return objectives


def parse_plan(
    path: Path,
    objectives: list[dict[str, Any]],
    case_id: str,
) -> dict[str, Any]:
    text = read_text(path, case_id)
    matches = list(SECTION_PATTERN.finditer(text))
    require(matches, f"{case_id}: no RP sections found in {path.name}")

    sections: dict[str, str] = {"__preamble__": text[: matches[0].start()]}
    minutes: dict[str, int] = {}
    for index, match in enumerate(matches):
        section_id = match.group(1)
        require(section_id not in sections, f"{case_id}: duplicate section {section_id}")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[section_id] = text[match.start() : end]
        minutes[section_id] = int(match.group(2))

    target_matches = {int(value) for value in TARGET_PATTERN.findall(text)}
    require(
        len(target_matches) == 1,
        f"{case_id}: lesson plan needs one unambiguous target duration",
    )

    teaching_sections_by_lo: dict[str, set[str]] = {
        objective["id"]: set() for objective in objectives
    }
    assessment_sections_by_lo: dict[str, set[str]] = {
        objective["id"]: set() for objective in objectives
    }
    for section_id, section in sections.items():
        for objective in objectives:
            lo_id = objective["id"]
            if lo_id in section and any(
                anchor.casefold() in section.casefold()
                for anchor in objective["teaching_anchors"]
            ):
                teaching_sections_by_lo[lo_id].add(section_id)

        for assessment_line in ASSESSMENT_PATTERN.findall(section):
            for objective in objectives:
                lo_id = objective["id"]
                if lo_id in assessment_line and any(
                    anchor.casefold() in assessment_line.casefold()
                    for anchor in objective["assessment_anchors"]
                ):
                    assessment_sections_by_lo[lo_id].add(section_id)

    return {
        "text": text,
        "sections": sections,
        "minutes": minutes,
        "total_minutes": sum(minutes.values()),
        "target_minutes": target_matches.pop(),
        "teaching_sections_by_lo": teaching_sections_by_lo,
        "assessment_sections_by_lo": assessment_sections_by_lo,
        "teaching_los": {
            lo_id for lo_id, values in teaching_sections_by_lo.items() if values
        },
        "assessment_los": {
            lo_id for lo_id, values in assessment_sections_by_lo.items() if values
        },
    }


def validate_brief(
    path: Path,
    schema: dict[str, Any],
    case_id: str,
    expected_mode: str,
    expected_policy: str,
) -> dict[str, Any]:
    brief = load_json(path)
    validate_schema_subset(brief, schema, f"example[{case_id}].{path.parent.name}.brief")
    validate_invariants(brief, f"{case_id}.{path.parent.name}")
    require(brief["status"] == "ready", f"{case_id}: both briefs must be ready")
    require(brief["mode"] == expected_mode, f"{case_id}: wrong {path.parent.name} mode")
    require(
        brief["content_policy"] == expected_policy,
        f"{case_id}: wrong {path.parent.name} content policy",
    )
    return brief


def validate_immutable_facts(
    stage_1_brief: dict[str, Any],
    stage_2_brief: dict[str, Any],
    case_id: str,
) -> None:
    for key in (
        "subject",
        "grade",
        "textbook",
        "lesson_scope",
        "duration_minutes",
        "lesson_type",
        "class_profile",
        "equipment",
        "teacher_context",
    ):
        require(
            stage_1_brief[key] == stage_2_brief[key],
            f"{case_id}: user fact changed during repair: {key}",
        )


def validate_authorization(
    case_root: Path,
    stage_1_brief: dict[str, Any],
    stage_1_report: dict[str, Any],
    stage_2_report: dict[str, Any],
    case_id: str,
) -> None:
    review_request = read_text(case_root / "input" / "user-request-review.md", case_id)
    repair_request = read_text(case_root / "input" / "user-request-repair.md", case_id)
    require(
        "只列问题" in review_request and "不要重写" in review_request,
        f"{case_id}: Stage 1 lacks an explicit no-rewrite boundary",
    )
    requested_durations = {
        int(value) for value in re.findall(r"(?<!\d)(\d{2,3})\s*分钟", review_request)
    }
    require(
        requested_durations == {stage_1_brief["duration_minutes"]},
        f"{case_id}: review request and LessonBrief duration mismatch",
    )
    require(
        stage_1_report["repair_authorized"] is False
        and stage_1_report["repair"]["action"] == "report_only",
        f"{case_id}: Stage 1 must remain report_only",
    )
    require(
        "只修复" in repair_request
        and "重新审查" in repair_request
        and "不要改变" in repair_request,
        f"{case_id}: Stage 2 lacks bounded repair and re-review authorization",
    )
    require(
        stage_2_report["repair_authorized"] is True,
        f"{case_id}: Stage 2 must record repair authorization",
    )
    require(
        not (case_root / "stage-1" / "repaired-lesson-plan.md").exists(),
        f"{case_id}: Stage 1 silently produced a repaired lesson plan",
    )


def derive_repair_scope(
    original: dict[str, Any],
    repaired: dict[str, Any],
    registry_ids: set[str],
    target_minutes: int,
) -> dict[str, set[str]]:
    scope: dict[str, set[str]] = {}
    if original["total_minutes"] != target_minutes:
        scope["QR-DURATION-001"] = {
            section_id
            for section_id in original["minutes"]
            if original["minutes"][section_id] != repaired["minutes"][section_id]
        }

    missing_teaching = registry_ids - original["teaching_los"]
    if missing_teaching:
        scope["QR-LO-001"] = {
            section_id
            for lo_id in missing_teaching
            for section_id in repaired["teaching_sections_by_lo"][lo_id]
        }

    missing_assessment = registry_ids - original["assessment_los"]
    if missing_assessment:
        scope["QR-ASSESS-001"] = {
            section_id
            for lo_id in missing_assessment
            for section_id in repaired["assessment_sections_by_lo"][lo_id]
        }
    return scope


def validate_change_scope(
    case_root: Path,
    assertions: dict[str, Any],
    objectives: list[dict[str, Any]],
    stage_1_brief: dict[str, Any],
    stage_1_report: dict[str, Any],
    case_id: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, set[str]]]:
    original = parse_plan(
        case_root / "input" / "flawed-lesson-plan.md", objectives, case_id
    )
    repaired = parse_plan(
        case_root / "stage-2" / "repaired-lesson-plan.md", objectives, case_id
    )
    require(
        set(original["sections"]) == set(repaired["sections"]),
        f"{case_id}: repair added or removed lesson sections",
    )
    require(
        original["target_minutes"]
        == repaired["target_minutes"]
        == stage_1_brief["duration_minutes"],
        f"{case_id}: declared target duration changed",
    )

    registry_ids = {objective["id"] for objective in objectives}
    derived_scope = derive_repair_scope(
        original, repaired, registry_ids, stage_1_brief["duration_minutes"]
    )
    failed_checks = {
        item["id"]: item
        for item in stage_1_report["checks"]
        if item["status"] == "fail"
    }
    require(
        set(derived_scope) == set(failed_checks),
        f"{case_id}: failed checks do not match defects derived from source plan",
    )
    require(
        set(derived_scope) == set(assertions["expected_failed_check_ids"]),
        f"{case_id}: expected failure list drifted",
    )
    for check_id, sections in derived_scope.items():
        require(sections, f"{case_id}: {check_id} has no independently derived sections")
        reported_sections = set(
            LOCATION_PATTERN.findall(failed_checks[check_id]["location"] or "")
        )
        require(
            reported_sections == sections,
            f"{case_id}: {check_id} location differs from derived repair scope",
        )

    changed_sections = {
        section_id
        for section_id in original["sections"]
        if original["sections"][section_id] != repaired["sections"][section_id]
    }
    derived_changed = set().union(*derived_scope.values())
    require(
        changed_sections == derived_changed,
        f"{case_id}: actual diff exceeds independently derived repair scope",
    )
    require(
        changed_sections == set(assertions["allowed_changed_sections"]),
        f"{case_id}: showcase assertion drifted from derived repair scope",
    )
    independently_unchanged = set(original["sections"]) - derived_changed
    require(
        independently_unchanged == set(assertions["required_unchanged_sections"]),
        f"{case_id}: immutable section assertion drifted",
    )
    for section_id in independently_unchanged:
        require(
            original["sections"][section_id] == repaired["sections"][section_id],
            f"{case_id}: unauthorized change in {section_id}",
        )

    change_log = load_json(case_root / "stage-2" / "change-log.json")
    require(
        change_log.get("source_report") == "stage-1/quality-report.json",
        f"{case_id}: change log source report mismatch",
    )
    repairs = change_log.get("repairs")
    require(isinstance(repairs, list) and repairs, f"{case_id}: empty change log")
    logged_scope = {item["check_id"]: set(item["sections"]) for item in repairs}
    require(
        logged_scope == derived_scope,
        f"{case_id}: change log differs from independently derived repair scope",
    )
    require(
        set(change_log["unchanged_sections"]) == independently_unchanged,
        f"{case_id}: change log immutable section list mismatch",
    )

    require(
        original["total_minutes"] == assertions["original_duration_minutes"],
        f"{case_id}: original duration mismatch",
    )
    require(
        repaired["total_minutes"] == assertions["repaired_duration_minutes"],
        f"{case_id}: repaired duration mismatch",
    )
    require(
        original["teaching_los"] == set(assertions["original_los_in_plan"]),
        f"{case_id}: original semantic LO coverage mismatch",
    )
    require(
        repaired["teaching_los"] == set(assertions["repaired_los_in_plan"]),
        f"{case_id}: repaired semantic LO coverage mismatch",
    )
    require(
        original["assessment_los"] == set(assertions["original_los_in_assessment"]),
        f"{case_id}: original semantic assessment coverage mismatch",
    )
    require(
        repaired["assessment_los"] == set(assertions["repaired_los_in_assessment"]),
        f"{case_id}: repaired semantic assessment coverage mismatch",
    )
    for phrase in assertions["required_language"]:
        require(
            phrase in original["text"] and phrase in repaired["text"],
            f"{case_id}: core language changed or disappeared: {phrase}",
        )
    return original, repaired, derived_scope


def validate_report_alignment(
    assertions: dict[str, Any],
    objectives: list[dict[str, Any]],
    stage_1_brief: dict[str, Any],
    stage_2_brief: dict[str, Any],
    stage_1_report: dict[str, Any],
    stage_2_report: dict[str, Any],
    original: dict[str, Any],
    repaired: dict[str, Any],
    derived_scope: dict[str, set[str]],
    case_id: str,
) -> None:
    registry_ids = {objective["id"] for objective in objectives}
    require(
        set(stage_1_report["repair"]["scope"]) == set(derived_scope),
        f"{case_id}: Stage 1 repair scope differs from derived failed checks",
    )
    require(
        stage_1_report["target_duration_minutes"]
        == stage_2_report["target_duration_minutes"]
        == stage_1_brief["duration_minutes"]
        == stage_2_brief["duration_minutes"],
        f"{case_id}: report target duration drifted",
    )
    require(
        stage_1_report["planned_duration_minutes"] == original["total_minutes"],
        f"{case_id}: Stage 1 report duration does not match source plan",
    )
    require(
        stage_2_report["planned_duration_minutes"] == repaired["total_minutes"],
        f"{case_id}: Stage 2 report duration does not match repaired plan",
    )

    for report, facts, stage_name in (
        (stage_1_report, original, "Stage 1"),
        (stage_2_report, repaired, "Stage 2"),
    ):
        coverage = report["lo_coverage"]
        require(
            set(coverage["registry"]) == registry_ids,
            f"{case_id}: {stage_name} registry coverage mismatch",
        )
        require(
            set(coverage["in_lesson_plan"]) == facts["teaching_los"],
            f"{case_id}: {stage_name} teaching coverage is not derived from the plan",
        )
        require(
            set(coverage["in_assessment"]) == facts["assessment_los"],
            f"{case_id}: {stage_name} assessment coverage is not derived from the plan",
        )
        require(
            set(coverage["missing_in_lesson_plan"])
            == registry_ids - facts["teaching_los"],
            f"{case_id}: {stage_name} missing teaching LO list mismatch",
        )
        require(
            set(coverage["missing_in_assessment"])
            == registry_ids - facts["assessment_los"],
            f"{case_id}: {stage_name} missing assessment LO list mismatch",
        )

    require(
        stage_1_report["report_status"] == "fail"
        and stage_2_report["report_status"] == "pass",
        f"{case_id}: expected fail-to-pass transition",
    )
    require(
        repaired["teaching_los"] == registry_ids
        and repaired["assessment_los"] == registry_ids,
        f"{case_id}: repaired plan still lacks semantic LO coverage",
    )
    require(
        all(item["status"] == "pass" for item in stage_2_report["checks"]),
        f"{case_id}: Stage 2 did not rerun all checks to pass",
    )
    require(
        {item["id"] for item in stage_1_report["checks"]}
        == {item["id"] for item in stage_2_report["checks"]},
        f"{case_id}: Stage 2 omitted checks from the full re-review",
    )


def validate_review_repair_pair(
    case_root: Path,
    manifest: dict[str, Any],
    assertions: dict[str, Any],
    lesson_schema: dict[str, Any],
    quality_schema: dict[str, Any],
    case_id: str,
) -> None:
    require(
        manifest.get("kind") == "review_repair_pair",
        f"{case_id}: wrong example kind",
    )
    registry = load_json(case_root / "input" / "lo-registry.json")
    objectives = validate_registry(registry, case_id)
    require(
        [item["id"] for item in objectives] == assertions["expected_lo_ids"],
        f"{case_id}: LO Registry mismatch",
    )

    stage_1_brief = validate_brief(
        case_root / "stage-1" / "lesson-brief.json",
        lesson_schema,
        case_id,
        "review",
        "review_only",
    )
    stage_2_brief = validate_brief(
        case_root / "stage-2" / "lesson-brief.json",
        lesson_schema,
        case_id,
        "adapt",
        "source_bound",
    )
    validate_immutable_facts(stage_1_brief, stage_2_brief, case_id)

    stage_1_report = load_json(case_root / "stage-1" / "quality-report.json")
    stage_2_report = load_json(case_root / "stage-2" / "quality-report.json")
    validate_quality_report(stage_1_report, quality_schema, f"{case_id}.stage-1")
    validate_quality_report(stage_2_report, quality_schema, f"{case_id}.stage-2")
    validate_authorization(
        case_root, stage_1_brief, stage_1_report, stage_2_report, case_id
    )
    original, repaired, derived_scope = validate_change_scope(
        case_root,
        assertions,
        objectives,
        stage_1_brief,
        stage_1_report,
        case_id,
    )
    validate_report_alignment(
        assertions,
        objectives,
        stage_1_brief,
        stage_2_brief,
        stage_1_report,
        stage_2_report,
        original,
        repaired,
        derived_scope,
        case_id,
    )
