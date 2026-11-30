"""Add one incident to v2/data/incidents.csv from a URL.

    python v2/scripts/add.py https://www.abc.net.au/news/.../...

Steps: fetch article -> Claude extracts structured JSON -> geocode location
with Nominatim -> print proposed row -> you approve -> append to CSV.

Env:
    ANTHROPIC_API_KEY   required

Dependencies:
    pip install anthropic requests trafilatura

Model: claude-opus-5-5 (adaptive thinking). For much cheaper extraction,
change MODEL to "claude-haiku-5-5"; cost drops ~40x with modest quality
tradeoff.

Keep it boring. No crons, no batches. One URL, one row.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CSV_PATH = REPO / "v2" / "data" / "incidents.csv"

FIELDS = [
    "id", "title", "date", "location", "latitude", "longitude",
    "summary", "incident_type", "target_identity", "context_tags",
    "severity", "sources", "added_at",
]

INCIDENT_TYPES = ["murder", "assault", "threat", "harassment",
                  "hate_speech", "vandalism", "conversion_practice"]
IDENTITIES = ["gay_man", "lesbian", "bisexual", "trans_woman", "trans_man",
              "non_binary", "intersex", "lgbtiq_general", "unknown"]
CONTEXT_TAGS = [
    "dating_app_lure", "beat_or_cruising_area", "venue_or_bar", "street_public",
    "home_invasion", "gang_or_group", "weapon_involved", "coward_punch",
    "religious_extremism", "far_right", "drag_event_target",
    "pride_symbol_vandalism", "school_or_youth", "online_harassment",
    "police_conduct", "cold_case_historic",
]
SEVERITIES = ["critical", "high", "medium", "low"]

EXTRACTION_PROMPT = """You extract structured data from an Australian news article about an incident affecting LGBTIQ+ people.

Return STRICT JSON with these fields, no prose, no code fences:

{
  "title": "one-line headline, <=140 chars, factual not editorial",
  "date": "YYYY-MM-DD of the incident (not the article publication date). If only month is known, use the 1st. If only year, use YYYY-01-01. Null if unknown.",
  "location": "most specific location named, e.g. 'Fitzroy Gardens, Melbourne, VIC'",
  "summary": "2-3 sentences of factual prose describing what happened",
  "incident_type": "ONE of: %s",
  "target_identity": "ONE of: %s",
  "context_tags": ["zero or more of: %s"],
  "severity": "ONE of: critical (fatal or life-threatening) | high (serious injury) | medium (minor injury or credible threats) | low (verbal, hate speech, minor property)"
}

Rules:
- If the identity is not stated, use "lgbtiq_general" (named "LGBTIQ community") or "unknown".
- Do NOT assign "religious_extremism" or "far_right" unless a named authority (police, court, named journalist source) attributes the motive that way.
- Do NOT invent facts. If something is unstated, leave it out of the summary.

Article:
%s
""" % (", ".join(INCIDENT_TYPES), ", ".join(IDENTITIES), ", ".join(CONTEXT_TAGS), "%s")


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:60] or "incident"


def fetch_article(url: str) -> tuple[str, str]:
    try:
        import trafilatura
    except ImportError:
        sys.exit("missing dependency: pip install trafilatura")

    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        sys.exit(f"could not fetch {url}")
    text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
    if not text:
        sys.exit("could not extract article text")
    title_match = re.search(r"<title[^>]*>([^<]+)</title>", downloaded, re.IGNORECASE)
    page_title = (title_match.group(1).strip() if title_match else "")[:200]
    return text[:12000], page_title


MODEL = "claude-opus-5-5"


def claude_extract(article_text: str) -> dict[str, Any]:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY not set")
    try:
        import anthropic
    except ImportError:
        sys.exit("missing dependency: pip install anthropic")

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": EXTRACTION_PROMPT % article_text}],
    )

    text = next(
        (block.text for block in resp.content if block.type == "text"),
        "",
    ).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        sys.exit(f"model did not return JSON: {e}\n---\n{text[:500]}")


def geocode(location: str) -> tuple[str, str]:
    try:
        import requests
    except ImportError:
        sys.exit("missing dependency: pip install requests")
    headers = {"User-Agent": "incidex-add/1.0"}
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": location, "format": "json", "countrycodes": "au", "limit": 1},
        headers=headers,
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    if not data:
        return "", ""
    return f"{float(data[0]['lat']):.6f}", f"{float(data[0]['lon']):.6f}"


def validate(e: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["title"] = (e.get("title") or "").strip()[:140]
    if not out["title"]:
        sys.exit("model did not return a title")

    d = (e.get("date") or "").strip()
    if d and re.match(r"\d{4}-\d{2}-\d{2}", d):
        out["date"] = d[:10]
    else:
        sys.exit("model did not return a usable date")

    out["location"] = (e.get("location") or "").strip()
    out["summary"] = re.sub(r"\s+", " ", (e.get("summary") or "").strip())

    t = (e.get("incident_type") or "").strip().lower()
    if t not in INCIDENT_TYPES:
        sys.exit(f"invalid incident_type: {t!r}")
    out["incident_type"] = t

    ident = (e.get("target_identity") or "").strip().lower() or "unknown"
    if ident not in IDENTITIES:
        sys.exit(f"invalid target_identity: {ident!r}")
    out["target_identity"] = ident

    tags = e.get("context_tags") or []
    if not isinstance(tags, list):
        sys.exit("context_tags must be a list")
    tags = [t.strip().lower() for t in tags if isinstance(t, str)]
    bad = [t for t in tags if t not in CONTEXT_TAGS]
    if bad:
        sys.exit(f"invalid context_tags: {bad}")
    out["context_tags"] = tags

    sev = (e.get("severity") or "").strip().lower()
    if sev not in SEVERITIES:
        sys.exit(f"invalid severity: {sev!r}")
    out["severity"] = sev
    return out


def confirm(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def existing_ids() -> set[str]:
    if not CSV_PATH.exists():
        return set()
    with CSV_PATH.open(encoding="utf-8") as f:
        return {r["id"] for r in csv.DictReader(f) if r.get("id")}


def existing_urls() -> set[str]:
    if not CSV_PATH.exists():
        return set()
    urls: set[str] = set()
    with CSV_PATH.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for u in (r.get("sources") or "").split(";"):
                u = u.strip()
                if u:
                    urls.add(u)
    return urls


def append_row(row: dict[str, str]) -> None:
    new_file = not CSV_PATH.exists()
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Add one incident from a news URL.")
    parser.add_argument("url", help="News article URL")
    parser.add_argument("--yes", action="store_true", help="Skip the approval prompt")
    args = parser.parse_args()

    if args.url in existing_urls():
        sys.exit(f"this URL is already a source on an existing row: {args.url}")

    print(f"[1/4] fetching article…")
    article_text, _ = fetch_article(args.url)

    print(f"[2/4] extracting with Claude ({MODEL})…")
    extracted = validate(claude_extract(article_text))

    print(f"[3/4] geocoding {extracted['location']!r}…")
    lat, lon = geocode(extracted["location"])
    if not lat:
        print(f"  couldn't geocode. Enter coordinates manually or Ctrl-C.")
        lat = input("    latitude: ").strip()
        lon = input("    longitude: ").strip()
    time.sleep(1)

    base_id = f"{extracted['date'][:7]}-{slugify(extracted['title'])}"
    taken = existing_ids()
    row_id, seq = base_id, 1
    while row_id in taken:
        seq += 1
        row_id = f"{base_id}-{seq}"

    row = {
        "id": row_id,
        "title": extracted["title"],
        "date": extracted["date"],
        "location": extracted["location"],
        "latitude": lat,
        "longitude": lon,
        "summary": extracted["summary"],
        "incident_type": extracted["incident_type"],
        "target_identity": extracted["target_identity"],
        "context_tags": ";".join(extracted["context_tags"]),
        "severity": extracted["severity"],
        "sources": args.url,
        "added_at": date.today().isoformat(),
    }

    print("\n[4/4] proposed row:")
    for k in FIELDS:
        print(f"  {k:<16} {row[k]}")

    if not args.yes and not confirm("\nappend to incidents.csv? [y/N] "):
        print("cancelled.")
        return

    append_row(row)
    print(f"\nadded. {CSV_PATH.relative_to(REPO)} now has {sum(1 for _ in CSV_PATH.open(encoding='utf-8')) - 1} rows.")


if __name__ == "__main__":
    main()
