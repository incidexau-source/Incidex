"""Migrate v1 incidents to v2 schema.

Reads: data/incidents_in_progress.csv  (project root)
Writes: v2/data/incidents.csv

Run once after SCHEMA.md changes. Heuristically seeds `context_tags` from
title+description+location keywords so you don't start from blank tags.
Idempotent — overwrite is fine.
"""
from __future__ import annotations

import csv
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "data" / "incidents_in_progress.csv"
DST = REPO / "v2" / "data" / "incidents.csv"

OUT_FIELDS = [
    "id", "title", "date", "location", "latitude", "longitude",
    "summary", "incident_type", "target_identity", "context_tags",
    "severity", "sources", "added_at",
]

IDENTITY_MAP = {
    "gay_man": "gay_man",
    "lesbian": "lesbian",
    "bisexual": "bisexual",
    "bi": "bisexual",
    "trans_woman": "trans_woman",
    "trans_man": "trans_man",
    "non_binary": "non_binary",
    "gender_diverse": "non_binary",
    "intersex": "intersex",
    "general_lgbtiq": "lgbtiq_general",
    "queer": "lgbtiq_general",
    "lgbtiq_general": "lgbtiq_general",
    "": "unknown",
    "unknown": "unknown",
}

TYPE_MAP = {
    "murder": "murder",
    "assault": "assault",
    "threat": "threat",
    "harassment": "harassment",
    "hate_speech": "hate_speech",
    "vandalism": "vandalism",
    "conversion_practices": "conversion_practice",
    "conversion_practice": "conversion_practice",
}

SEVERITY_ALLOWED = {"critical", "high", "medium", "low"}

CONTEXT_PATTERNS: list[tuple[str, str]] = [
    ("dating_app_lure",        r"\b(grindr|dating app|lured|lure(?!d)|app[- ]based|tinder|scruff)\b"),
    ("beat_or_cruising_area",  r"\b(beat|headland|cliff|gardens|bondi|centennial|moore park|alexandria park|marks park|south head|tamarama)\b"),
    ("venue_or_bar",           r"\b(bar|pub|club|nightclub|venue|oxford st|oxford street|stonewall|the imperial)\b"),
    ("street_public",          r"\b(street|footpath|roadway|outside|public street)\b"),
    ("home_invasion",          r"\b(home invasion|house invasion|in (?:his|her|their) (?:home|house|apartment|unit)|break[- ]in|residence)\b"),
    ("gang_or_group",          r"\b(gang|group of|multiple attackers|teens? attack|teenagers|youths?|mob)\b"),
    ("weapon_involved",        r"\b(knife|stabbed|stabbing|machete|weapon|bottle|glass|firearm|gun|shot)\b"),
    ("coward_punch",           r"\b(coward punch|one punch|one-punch|king hit|king-hit|blindsid)\b"),
    ("religious_extremism",    r"\b(islamic state|is[- ]inspired|isis|caliphate|extremist|jihad)\b"),
    ("far_right",              r"\b(far[- ]right|neo[- ]nazi|neonazi|white supremac|nazi|nationalist)\b"),
    ("drag_event_target",      r"\b(drag queen|drag performer|drag show|storytime|story time|story.hour|drag storytime)\b"),
    ("pride_symbol_vandalism", r"\b(rainbow (?:crossing|flag|mural)|pride flag|pride crossing|lgbtq\+? flag)\b"),
    ("school_or_youth",        r"\b(school|student|classroom|university|teen|teenager|youth|minors?)\b"),
    ("online_harassment",      r"\b(online|social media|twitter|facebook|instagram|doxx|dox(?:ed|xing)?)\b"),
    ("police_conduct",         r"\b(police (?:misconduct|bias|cover[- ]up)|mishandled|parrabell|sackar|special commission)\b"),
    ("cold_case_historic",     r"\b(cold case|unsolved|historical|decades? ago|1970s|1980s|1990s|parrabell|sackar|reopened)\b"),
]
COMPILED = [(name, re.compile(pat, re.IGNORECASE)) for name, pat in CONTEXT_PATTERNS]


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:60]


def clean_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d/%m/%Y"):
        try:
            return datetime.strptime(value[:len(fmt)], fmt).date().isoformat()
        except ValueError:
            continue
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def clean_float(value: str) -> str:
    value = (value or "").strip()
    try:
        return f"{float(value):.6f}"
    except (ValueError, TypeError):
        return ""


def pick_tags(title: str, description: str, location: str, incident_type: str) -> list[str]:
    text = f"{title} {description} {location}".lower()
    tags: list[str] = []
    for name, rx in COMPILED:
        if rx.search(text):
            tags.append(name)
    if incident_type == "conversion_practice" and "conversion_practice" not in tags:
        # conversion practice is an incident_type, not a context tag; nothing to add
        pass
    seen: dict[str, None] = {}
    for tag in tags:
        seen.setdefault(tag, None)
    return list(seen)


def summarise(description: str, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", (description or "").strip())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "..."


def migrate() -> None:
    if not SRC.exists():
        sys.exit(f"source CSV not found: {SRC}")
    DST.parent.mkdir(parents=True, exist_ok=True)

    seen_ids: dict[str, int] = {}
    rows_out: list[dict[str, str]] = []
    skipped: list[tuple[str, str]] = []

    with SRC.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = (row.get("title") or "").strip()
            if not title:
                skipped.append(("no title", str(row)[:80]))
                continue

            inc_date = clean_date(row.get("date") or row.get("source_date") or "")
            if not inc_date:
                skipped.append(("no date", title))
                continue

            lat = clean_float(row.get("latitude") or "")
            lon = clean_float(row.get("longitude") or "")
            if not lat or not lon:
                skipped.append(("no coords", title))
                continue

            incident_type = TYPE_MAP.get((row.get("incident_type") or "").strip().lower(), "")
            if not incident_type:
                skipped.append(("unknown incident_type", title))
                continue

            identity = IDENTITY_MAP.get((row.get("victim_identity") or "").strip().lower(), "unknown")

            severity = (row.get("severity") or "").strip().lower()
            if severity not in SEVERITY_ALLOWED:
                severity = "medium"

            location = (row.get("location") or "").strip()
            description = row.get("description") or ""

            tags = pick_tags(title, description, location, incident_type)

            url = (row.get("url") or "").strip()
            sources = url if url and url.startswith("http") else ""

            base_id = f"{inc_date[:7]}-{slugify(title)}" or f"{inc_date[:7]}-incident"
            seq = seen_ids.get(base_id, 0)
            seen_ids[base_id] = seq + 1
            row_id = base_id if seq == 0 else f"{base_id}-{seq + 1}"

            added_at = clean_date(row.get("found_at") or "") or date.today().isoformat()

            rows_out.append({
                "id": row_id,
                "title": title,
                "date": inc_date,
                "location": location,
                "latitude": lat,
                "longitude": lon,
                "summary": summarise(description),
                "incident_type": incident_type,
                "target_identity": identity,
                "context_tags": ";".join(tags),
                "severity": severity,
                "sources": sources,
                "added_at": added_at,
            })

    rows_out.sort(key=lambda r: (r["date"], r["id"]), reverse=True)

    with DST.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"wrote {len(rows_out)} rows to {DST.relative_to(REPO)}")
    if skipped:
        print(f"skipped {len(skipped)}:")
        for reason, where in skipped[:20]:
            print(f"  [{reason}] {where}")
        if len(skipped) > 20:
            print(f"  ... {len(skipped) - 20} more")


if __name__ == "__main__":
    migrate()
