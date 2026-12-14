"""LLM-based classification for discovery candidates.

Given an article text + the current incidents.csv headline index, asks
Claude to grade it against the four 95%-confidence conditions set by
the project owner:

  1. Not a duplicate of an existing entry.
  2. A genuine, newly-reportable incident (or a material update to an
     existing one — sentencing, conviction, appeal).
  3. Can be mapped (a suburb/location is derivable).
  4. Published by a reputable source.

Returns a verdict dict. The orchestrator makes the final go/no-go.
"""
from __future__ import annotations

import json
import os
from typing import Any

import anthropic

MODEL = "claude-opus-5-5"
THRESHOLD = 0.95

SYSTEM_PROMPT = """You are the editorial classifier for Incidex (incidex.org),
a public map of LGBTIQ+ hate crimes in Australia.

Apply the project's scope rule strictly:

  BOTH of the following must be true for an article to qualify as a
  documented hate-crime incident:
    1. Criminal OR threatening conduct (not opinion, not civil-vilification
       only, not defamation).
    2. Hostility toward LGBTIQ+ people is evidenced in the act, the words,
       or the context.

  Public-figure opinion, disagreeable public statements, and civil
  defamation cases DO NOT qualify as incidents. Civil vilification cases
  belong on the legal_cases dataset, not the incidents map.

You will receive:
  - An article's title, text, URL, and publication date.
  - A short list of existing incident ids + titles from the dataset
    (for duplicate / update detection).

Return a strict JSON object with these fields, no prose outside the JSON:

{
  "classification": "new_incident" | "update_to_existing" | "new_legal_case" |
                    "update_to_legal_case" | "out_of_scope",
  "scope_match": boolean,
  "scope_confidence": 0.0 to 1.0,
  "duplicate_check": {
    "is_duplicate": boolean,
    "likely_match_id": string or null,
    "is_material_update": boolean,
    "update_summary": string or null
  },
  "mappable": boolean,
  "location_hint": string or null,
  "reputable_source": boolean,
  "reputable_reason": string,
  "overall_confidence": 0.0 to 1.0,
  "rationale": string (1-2 sentences explaining the verdict)
}

Confidence must reflect your actual uncertainty. 0.95 means "I am highly
confident this article passes all four tests". If you cannot verify any
single condition with high confidence, lower overall_confidence.

Duplicate detection: an article is a duplicate if it describes the same
incident as an existing entry (same victim, same event, overlapping
dates). An article is a material update if it describes a NEW development
on an existing matter — sentencing, conviction, appeal outcome, new
charges. In that case, set classification to "update_to_existing" (or
"update_to_legal_case") and populate likely_match_id.

Material updates should quote the key new fact in update_summary.

Mappable: can you identify a specific suburb or locality from the article?
A vague "across Australia" or "various suburbs" does NOT qualify as
mappable.

Reputable source: Star Observer, QNews, OUTinPerth, SBS, ABC, Guardian
Australia, major metros (SMH, Age, Herald Sun, Courier Mail, Advertiser,
West Australian, Mercury, NT News, Canberra Times) are reputable.
Social-media posts, personal blogs, press releases without secondary
coverage, and partisan advocacy outlets writing about themselves are
not.

Err on the side of caution. If uncertain whether an article is really
about an LGBTIQ+ hate crime (vs an unrelated attack that happened to
mention sexuality), classify as out_of_scope with low confidence.
"""


def classify_article(
    *,
    title: str,
    text: str,
    url: str,
    published: str,
    existing_index: list[dict[str, str]],
) -> dict[str, Any]:
    """Return a classification verdict dict for one article.

    existing_index is a list of {id, title, date, url} for recent
    incidents + legal cases, used for duplicate detection.
    """
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    index_lines = [
        f"- {e['id']} | {e['title'][:110]} | {e['date']}"
        for e in existing_index[:400]  # keep prompt bounded
    ]
    user_msg = (
        f"Article title: {title}\n"
        f"URL: {url}\n"
        f"Published: {published}\n\n"
        f"Article text (first 8000 chars):\n{text[:8000]}\n\n"
        f"Existing entries (id | title | date):\n" + "\n".join(index_lines)
    )

    resp = client.messages.create(
        model=MODEL,
        max_tokens=1200,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
    )

    text_out = "".join(b.text for b in resp.content if b.type == "text")
    start = text_out.find("{")
    end = text_out.rfind("}")
    if start == -1 or end == -1:
        return {"classification": "out_of_scope", "overall_confidence": 0.0,
                "rationale": "could not parse classifier output"}
    try:
        return json.loads(text_out[start : end + 1])
    except json.JSONDecodeError as e:
        return {"classification": "out_of_scope", "overall_confidence": 0.0,
                "rationale": f"json parse error: {e}"}


def passes_auto_ingest(verdict: dict[str, Any]) -> bool:
    """Return True only when ALL four conditions are satisfied at >= THRESHOLD."""
    if verdict.get("overall_confidence", 0) < THRESHOLD:
        return False
    if not verdict.get("scope_match"):
        return False
    if not verdict.get("mappable"):
        return False
    if not verdict.get("reputable_source"):
        return False
    cls = verdict.get("classification")
    dup = verdict.get("duplicate_check", {}) or {}
    if cls == "out_of_scope":
        return False
    # Duplicates of existing entries (that are NOT material updates) are not ingested
    if dup.get("is_duplicate") and not dup.get("is_material_update"):
        return False
    return True
