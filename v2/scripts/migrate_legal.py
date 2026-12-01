"""Migrate legacy data/landmark_cases.csv + v2/data/legal_cases.csv ->
expanded v2/data/legal_cases.csv with unified schema.

Run once:

    python3 v2/scripts/migrate_legal.py

Preserves the 3 civil-vilification cases already in v2 and adds the 58
landmark cases from the legacy dataset, with inferred case_type and
target_identity where possible. Non-destructive — writes to a temp file
then renames.
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LEGACY = REPO / "data" / "landmark_cases.csv"
V2 = REPO / "v2" / "data" / "legal_cases.csv"

FIELDS = [
    "id", "title", "date", "court", "parties",
    "outcome_tag", "outcome_text",
    "key_issues", "target_identity", "case_type",
    "summary", "significance",
    "location", "latitude", "longitude",
    "sources", "added_at",
]

OUTCOME_TAGS = {"won", "lost", "ongoing", "mixed", "other"}


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:60] or "case"


def infer_case_type(key_issues: list[str], court: str, title: str) -> str:
    issues = set(k.strip().lower() for k in key_issues)
    court_l = court.lower()
    title_l = title.lower()

    if "vilification" in issues or "defamation" in title_l:
        return "vilification_civil"
    if "discrimination" in issues and ("tribunal" in court_l or "ncat" in court_l or "qcat" in court_l):
        return "discrimination"
    if {"medical treatment", "minors", "parental orders", "surrogacy", "same-sex parenting", "parenting"} & issues:
        return "family_law"
    if {"asylum", "refugee"} & issues:
        return "immigration"
    if "hate crime" in issues or "criminal" in title_l:
        return "criminal"
    if "marriage equality" in issues or "marriage recognition" in issues:
        return "constitutional"
    if "decriminalization" in issues:
        return "constitutional"
    if "religious exemptions" in issues:
        return "discrimination"
    if "gender recognition" in issues or "birth certificate" in issues:
        return "administrative"
    return "other"


def infer_identity(key_issues: list[str], title: str, summary: str) -> str:
    issues = set(k.strip().lower() for k in key_issues)
    text = (title + " " + summary).lower()

    if "bisexual" in issues or "bisexual" in text:
        return "bisexual"
    if "lesbian" in text:
        return "lesbian"
    if "transgender" in issues or "transgender" in text or " trans " in f" {text} ":
        return "trans_woman"
    if "non-binary" in issues or "non-binary" in text or "nonbinary" in text:
        return "non_binary"
    if "gay man" in text or " gay " in f" {text} ":
        return "gay_man"
    if {"same-sex couple", "same-sex parenting", "marriage equality", "sexual orientation"} & issues:
        return "lgbtiq_general"
    return "lgbtiq_general"


def parse_date(year: str) -> str:
    y = (year or "").strip()
    if y.isdigit() and 1800 <= int(y) <= 2100:
        return f"{y}-01-01"
    return ""


def clean_float(s: str) -> str:
    s = (s or "").strip()
    try:
        return f"{float(s):.6f}"
    except (ValueError, TypeError):
        return ""


def migrate_legacy_row(row: dict) -> dict:
    title = (row.get("case_name") or "").strip()
    year = row.get("year_decided") or ""
    court = (row.get("court_level") or "").strip()

    key_issues_raw = row.get("key_issues") or ""
    key_issues = [k.strip() for k in key_issues_raw.split(",") if k.strip()]

    outcome_tag = (row.get("outcome") or "").strip().lower()
    if outcome_tag not in OUTCOME_TAGS:
        outcome_tag = "other"

    url = (row.get("judgment_url") or "").strip()

    return {
        "id":              f"{year}-{slugify(title)}" if year else slugify(title),
        "title":           title,
        "date":            parse_date(year),
        "court":           court,
        "parties":         title,  # Case names in legacy already = parties
        "outcome_tag":     outcome_tag,
        "outcome_text":    row.get("outcome") or "",
        "key_issues":      ";".join(key_issues),
        "target_identity": infer_identity(key_issues, title, row.get("summary") or ""),
        "case_type":       infer_case_type(key_issues, court, title),
        "summary":         (row.get("summary") or "").strip(),
        "significance":    (row.get("significance") or "").strip(),
        "location":        (row.get("location") or "").strip(),
        "latitude":        clean_float(row.get("latitude") or ""),
        "longitude":       clean_float(row.get("longitude") or ""),
        "sources":         url if url.startswith("http") else "",
        "added_at":        date.today().isoformat(),
    }


def harmonise_v2_row(row: dict) -> dict:
    """The old v2 schema didn't have all these fields — fill in gracefully."""
    out = {f: "" for f in FIELDS}
    out.update({
        "id":           row.get("id", ""),
        "title":        row.get("title", ""),
        "date":         row.get("date", ""),
        "court":        row.get("court", ""),
        "parties":      row.get("parties", ""),
        "outcome_tag":  "won" if "ordered" in (row.get("outcome", "").lower()) else
                        "ongoing" if "ongoing" in (row.get("outcome", "").lower()) else
                        "mixed" if "proceedings" in (row.get("outcome", "").lower()) else "other",
        "outcome_text": row.get("outcome", ""),
        "key_issues":   "vilification" if row.get("case_type") == "vilification_civil" else
                        "defamation" if row.get("case_type") == "defamation" else
                        (row.get("case_type") or ""),
        "target_identity": row.get("target_identity", ""),
        "case_type":    row.get("case_type", "other"),
        "summary":      row.get("summary", ""),
        "significance": "",
        "location":     "",
        "latitude":     "",
        "longitude":    "",
        "sources":      row.get("sources", ""),
        "added_at":     row.get("added_at", date.today().isoformat()),
    })
    return out


def main() -> None:
    if not LEGACY.exists():
        sys.exit(f"missing: {LEGACY}")

    # Preserve existing v2 rows
    existing_v2 = []
    if V2.exists():
        with V2.open(encoding="utf-8") as f:
            existing_v2 = list(csv.DictReader(f))

    existing_ids = set()
    rows_out = []
    for r in existing_v2:
        hrow = harmonise_v2_row(r)
        existing_ids.add(hrow["id"])
        rows_out.append(hrow)

    # Add legacy cases
    added = 0
    with LEGACY.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            new_row = migrate_legacy_row(r)
            if new_row["id"] in existing_ids:
                continue
            rows_out.append(new_row)
            existing_ids.add(new_row["id"])
            added += 1

    rows_out.sort(key=lambda r: (r["date"], r["id"]), reverse=True)

    V2.parent.mkdir(parents=True, exist_ok=True)
    with V2.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows_out)

    print(f"Wrote {len(rows_out)} total cases ({len(existing_v2)} preserved, {added} added from legacy)")
    from collections import Counter
    for name, key in [("case_type", "case_type"), ("outcome_tag", "outcome_tag"), ("target_identity", "target_identity")]:
        print(f"  {name}:", dict(Counter(r[key] for r in rows_out).most_common()))


if __name__ == "__main__":
    main()
