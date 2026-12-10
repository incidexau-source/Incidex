#!/usr/bin/env python3
"""Claude Code PostToolUse hook: validate data files after edits.

Reads a JSON tool-call blob on stdin, figures out which file (if any) was
just written to, and runs the matching validator. Validators are cheap
and defensive — they print findings to stderr for Claude to see and exit
non-zero when they catch a problem.

Covers:
  vercel.json              — JSON syntax (catches invalid route patterns
                             before Vercel rejects them)
  data/aggregates.json     — JSON syntax + sum(areas) == total per dataset
  data/incidents.csv       — header + enum + lat/lon + date-format + no-dup
  data/legal_cases.csv     — header + outcome_tag + case_type enums
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

INCIDENT_FIELDS = [
    "id", "title", "date", "location", "latitude", "longitude",
    "summary", "incident_type", "target_identity", "context_tags",
    "severity", "status", "status_date", "status_detail",
    "sources", "added_at",
]
INCIDENT_TYPES = {
    "murder", "assault", "threat", "harassment",
    "hate_speech", "vandalism", "conversion_practice",
}
IDENTITIES = {
    "gay_man", "lesbian", "bisexual", "trans_woman", "trans_man",
    "non_binary", "intersex", "lgbtiq_general", "unknown",
}
SEVERITIES = {"critical", "high", "medium", "low"}
STATUSES = {
    "convicted", "charged", "arrested", "no_conviction",
    "no_arrest", "unresolved_historic", "unknown", "",
}

LEGAL_FIELDS = [
    "id", "title", "date", "court", "parties",
    "outcome_tag", "outcome_text", "key_issues",
    "target_identity", "case_type", "summary", "significance",
    "location", "latitude", "longitude", "sources", "added_at",
]
OUTCOME_TAGS = {"won", "lost", "ongoing", "mixed", "other"}
CASE_TYPES = {
    "family_law", "discrimination", "vilification_civil", "immigration",
    "constitutional", "administrative", "criminal", "defamation", "other",
}


def fail(messages: list[str]) -> None:
    for m in messages:
        print(f"[incidex-validate] {m}", file=sys.stderr)
    sys.exit(1)


def validate_vercel_json(path: Path) -> list[str]:
    try:
        json.loads(path.read_text())
    except json.JSONDecodeError as e:
        return [f"vercel.json: invalid JSON at line {e.lineno} col {e.colno}: {e.msg}"]
    return []


def validate_aggregates(path: Path) -> list[str]:
    errs: list[str] = []
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        return [f"aggregates.json: invalid JSON at line {e.lineno}: {e.msg}"]
    datasets = data.get("datasets", [])
    if not isinstance(datasets, list):
        return ["aggregates.json: 'datasets' must be an array"]
    for ds in datasets:
        dsid = ds.get("id", "<no id>")
        total = ds.get("total")
        areas = ds.get("areas", [])
        if not isinstance(total, int):
            errs.append(f"aggregates.json: dataset {dsid!r} 'total' must be int, got {total!r}")
            continue
        if not isinstance(areas, list):
            errs.append(f"aggregates.json: dataset {dsid!r} 'areas' must be an array")
            continue
        area_sum = 0
        for i, a in enumerate(areas):
            if not isinstance(a.get("count"), int):
                errs.append(f"aggregates.json: dataset {dsid!r} area[{i}] 'count' must be int")
                continue
            area_sum += a["count"]
        if area_sum != total:
            errs.append(
                f"aggregates.json: dataset {dsid!r} math mismatch — "
                f"sum(areas.count) = {area_sum}, total = {total}"
            )
    return errs


def validate_incidents_csv(path: Path) -> list[str]:
    errs: list[str] = []
    with path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != INCIDENT_FIELDS:
            missing = set(INCIDENT_FIELDS) - set(reader.fieldnames or [])
            extra   = set(reader.fieldnames or []) - set(INCIDENT_FIELDS)
            parts = []
            if missing: parts.append(f"missing: {sorted(missing)}")
            if extra:   parts.append(f"extra: {sorted(extra)}")
            errs.append("incidents.csv: header mismatch — " + "; ".join(parts))
            return errs
        ids: set[str] = set()
        for i, row in enumerate(reader, start=2):
            rid = row.get("id", "")
            if not rid:
                errs.append(f"incidents.csv line {i}: empty id")
            elif rid in ids:
                errs.append(f"incidents.csv line {i}: duplicate id {rid!r}")
            else:
                ids.add(rid)
            if row.get("incident_type") and row["incident_type"] not in INCIDENT_TYPES:
                errs.append(f"incidents.csv line {i}: unknown incident_type {row['incident_type']!r}")
            if row.get("target_identity") and row["target_identity"] not in IDENTITIES:
                errs.append(f"incidents.csv line {i}: unknown target_identity {row['target_identity']!r}")
            if row.get("severity") and row["severity"] not in SEVERITIES:
                errs.append(f"incidents.csv line {i}: unknown severity {row['severity']!r}")
            if row.get("status") not in STATUSES:
                errs.append(f"incidents.csv line {i}: unknown status {row['status']!r}")
            d = row.get("date") or ""
            if d and not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                errs.append(f"incidents.csv line {i}: date must be YYYY-MM-DD, got {d!r}")
            for coord in ("latitude", "longitude"):
                v = row.get(coord) or ""
                if v:
                    try:
                        f_v = float(v)
                    except ValueError:
                        errs.append(f"incidents.csv line {i}: {coord} not numeric: {v!r}")
                        continue
                    if coord == "latitude" and not (-60 <= f_v <= 0):
                        errs.append(f"incidents.csv line {i}: latitude {f_v} outside AU range")
                    if coord == "longitude" and not (100 <= f_v <= 160):
                        errs.append(f"incidents.csv line {i}: longitude {f_v} outside AU range")
    return errs


def validate_legal_cases_csv(path: Path) -> list[str]:
    errs: list[str] = []
    with path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != LEGAL_FIELDS:
            missing = set(LEGAL_FIELDS) - set(reader.fieldnames or [])
            extra   = set(reader.fieldnames or []) - set(LEGAL_FIELDS)
            parts = []
            if missing: parts.append(f"missing: {sorted(missing)}")
            if extra:   parts.append(f"extra: {sorted(extra)}")
            errs.append("legal_cases.csv: header mismatch — " + "; ".join(parts))
            return errs
        ids: set[str] = set()
        for i, row in enumerate(reader, start=2):
            rid = row.get("id", "")
            if rid in ids:
                errs.append(f"legal_cases.csv line {i}: duplicate id {rid!r}")
            else:
                ids.add(rid)
            if row.get("outcome_tag") and row["outcome_tag"] not in OUTCOME_TAGS:
                errs.append(f"legal_cases.csv line {i}: unknown outcome_tag {row['outcome_tag']!r}")
            if row.get("case_type") and row["case_type"] not in CASE_TYPES:
                errs.append(f"legal_cases.csv line {i}: unknown case_type {row['case_type']!r}")
    return errs


VALIDATORS = {
    "vercel.json":           validate_vercel_json,
    "data/aggregates.json":  validate_aggregates,
    "data/incidents.csv":    validate_incidents_csv,
    "data/legal_cases.csv":  validate_legal_cases_csv,
}


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        # Not a tool-call blob — exit silently
        sys.exit(0)

    tool_input = payload.get("tool_input", {})
    file_path = tool_input.get("file_path") or ""
    if not file_path:
        sys.exit(0)

    try:
        rel = str(Path(file_path).resolve().relative_to(REPO))
    except ValueError:
        # File outside repo — not our business
        sys.exit(0)

    validator = VALIDATORS.get(rel)
    if validator is None:
        sys.exit(0)

    path = REPO / rel
    if not path.exists():
        # File was deleted — nothing to validate
        sys.exit(0)

    errs = validator(path)
    if errs:
        fail(errs)
    sys.exit(0)


if __name__ == "__main__":
    main()
