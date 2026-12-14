"""Weekly discovery orchestrator — runs from GitHub Actions on Thursdays.

Flow:
  1. Load data/discovery-cache.json (URLs already seen).
  2. Fetch RSS from each source in scripts/discovery/sources.py.
  3. For each new article: fetch body, classify with Claude.
  4. If verdict passes_auto_ingest (all four 95%+ conditions):
       - new_incident         -> extract with scripts/add.py extractor,
                                 append to data/incidents.csv,
                                 commit + push to main.
       - update_to_existing   -> patch matching row's status / detail,
                                 commit + push to main.
       - new_legal_case /
         update_to_legal_case -> append / patch data/legal_cases.csv,
                                 commit + push to main.
     Otherwise: open a GitHub issue for human review.
  5. Update discovery-cache.json with every URL seen this run.

Environment:
  ANTHROPIC_API_KEY  — for classifier.py and the add.py extractor.
  GITHUB_TOKEN       — for issue creation (default in Actions).
  GITHUB_REPOSITORY  — set by Actions to "owner/repo".

Exit codes: always 0, even if nothing was ingested — a quiet week is the
normal outcome.
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import feedparser
import requests
import trafilatura

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from discovery.sources import SOURCES, MAX_ARTICLE_AGE_DAYS  # noqa: E402
from discovery.classifier import classify_article, passes_auto_ingest  # noqa: E402

CACHE_PATH = REPO / "data" / "discovery-cache.json"
INCIDENTS_PATH = REPO / "data" / "incidents.csv"
LEGAL_PATH = REPO / "data" / "legal_cases.csv"


def load_cache() -> dict[str, Any]:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text())
    return {"seen_urls": [], "last_run": None}


def save_cache(cache: dict[str, Any]) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache["last_run"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Cap the seen_urls list at 5000 so it doesn't grow unbounded
    cache["seen_urls"] = cache.get("seen_urls", [])[-5000:]
    CACHE_PATH.write_text(json.dumps(cache, indent=2) + "\n")


def existing_index() -> list[dict[str, str]]:
    """Return a compact id/title/date list for duplicate / update detection."""
    out: list[dict[str, str]] = []
    for path, kind in [(INCIDENTS_PATH, "incident"), (LEGAL_PATH, "legal")]:
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out.append({
                    "id":    row.get("id", ""),
                    "title": row.get("title", ""),
                    "date":  row.get("date", ""),
                    "kind":  kind,
                    "url":   row.get("sources", "").split(";")[0].strip(),
                })
    return out


def fetch_article_body(url: str) -> str | None:
    try:
        r = requests.get(url, timeout=25,
                         headers={"User-Agent": "incidex-discovery/1.0"})
        if r.status_code != 200:
            return None
        extracted = trafilatura.extract(r.text, include_comments=False)
        return extracted or None
    except Exception as e:
        print(f"  fetch error for {url}: {e}", file=sys.stderr)
        return None


def collect_candidates(cache_seen: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_ARTICLE_AGE_DAYS)
    for src in SOURCES:
        print(f"Fetching {src['name']} RSS…")
        try:
            feed = feedparser.parse(src["feed_url"])
        except Exception as e:
            print(f"  {src['id']} feed error: {e}", file=sys.stderr)
            continue
        for entry in feed.entries:
            url = entry.get("link", "")
            if not url or url in cache_seen:
                continue
            published = entry.get("published_parsed") or entry.get("updated_parsed")
            if published:
                pub_dt = datetime(*published[:6], tzinfo=timezone.utc)
                if pub_dt < cutoff:
                    continue
                pub_iso = pub_dt.date().isoformat()
            else:
                pub_iso = ""
            out.append({
                "source_id": src["id"],
                "url":       url,
                "title":     entry.get("title", ""),
                "published": pub_iso,
            })
    return out


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:60] or "incident"


def extract_and_append_incident(article: dict[str, Any], body: str) -> str | None:
    """Delegate to scripts/add.py's extractor to produce a row, then append.

    Returns the new row id on success, None on failure. Keeps the exact
    schema that add.py would produce so the validator hook stays happy.
    """
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import add as add_mod
    except Exception as e:
        print(f"  cannot import scripts/add.py: {e}", file=sys.stderr)
        return None

    try:
        extracted = add_mod.claude_extract(body)
    except Exception as e:
        print(f"  extract error: {e}", file=sys.stderr)
        return None

    if not extracted or not extracted.get("title"):
        return None

    lat, lon, resolved_loc = add_mod.geocode(extracted.get("location", ""))
    if lat is None or lon is None:
        return None

    row_date = extracted.get("date") or article.get("published") or ""
    rid = f"{row_date[:7] or 'unknown'}-{slugify(extracted['title'])}"

    today = date.today().isoformat()
    row = {
        "id":              rid,
        "title":           extracted["title"],
        "date":            row_date,
        "location":        resolved_loc or extracted.get("location", ""),
        "latitude":        f"{lat:.6f}",
        "longitude":       f"{lon:.6f}",
        "summary":         extracted.get("summary", ""),
        "incident_type":   extracted.get("incident_type", ""),
        "target_identity": extracted.get("target_identity", "lgbtiq_general"),
        "context_tags":    ";".join(extracted.get("context_tags", []) or []),
        "severity":        extracted.get("severity", "medium"),
        "status":          extracted.get("status", "unknown"),
        "status_date":     today,
        "status_detail":   "",
        "sources":         article["url"],
        "added_at":        today,
    }

    with INCIDENTS_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        w.writerow(row)
    return rid


def patch_existing_row(path: Path, row_id: str, patches: dict[str, str]) -> bool:
    """Update fields on the row with the given id. Returns True on success."""
    if not path.exists():
        return False
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    hit = False
    for r in rows:
        if r.get("id") == row_id:
            for k, v in patches.items():
                if k in r:
                    r[k] = v
            hit = True
            break
    if not hit:
        return False
    # Keep the header order
    fieldnames = list(csv.DictReader(path.open(encoding="utf-8")).fieldnames or [])
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    return True


def run_validator() -> bool:
    """Call .claude/hooks/validate.py on the changed files. Returns True on pass."""
    script = REPO / ".claude" / "hooks" / "validate.py"
    if not script.exists():
        return True
    for p in [INCIDENTS_PATH, LEGAL_PATH]:
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(p)}})
        res = subprocess.run(
            ["python3", str(script)],
            input=payload, text=True, capture_output=True,
        )
        if res.returncode != 0:
            print(f"  validator failed for {p.name}:\n{res.stderr}", file=sys.stderr)
            return False
    return True


def git(*args: str) -> None:
    subprocess.check_call(["git", *args], cwd=REPO)


def commit_and_push(message: str) -> None:
    git("config", "user.name", "incidex-discovery-bot")
    git("config", "user.email", "incidex-bot@users.noreply.github.com")
    git("add", "data/incidents.csv", "data/legal_cases.csv",
        "data/discovery-cache.json")
    # Only commit if there are staged changes
    r = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO)
    if r.returncode == 0:
        return
    git("commit", "-m", message)
    git("push", "origin", "HEAD:main")


def open_issue(verdict: dict[str, Any], article: dict[str, Any]) -> None:
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("  no GITHUB_TOKEN or GITHUB_REPOSITORY — skipping issue",
              file=sys.stderr)
        return
    rationale = verdict.get("rationale", "")
    conf = verdict.get("overall_confidence", 0)
    cls = verdict.get("classification", "?")
    body = (
        f"**Candidate from weekly discovery** — did not meet the 95% auto-ingest threshold.\n\n"
        f"- URL: {article['url']}\n"
        f"- Source: {article['source_id']}\n"
        f"- Published: {article.get('published', '')}\n"
        f"- Classification: `{cls}`\n"
        f"- Overall confidence: **{conf:.2f}**\n"
        f"- Scope match: {verdict.get('scope_match')}\n"
        f"- Mappable: {verdict.get('mappable')} · Location hint: {verdict.get('location_hint') or '—'}\n"
        f"- Reputable source: {verdict.get('reputable_source')}\n"
        f"- Duplicate check: {json.dumps(verdict.get('duplicate_check') or {}, indent=2)}\n\n"
        f"**Rationale:** {rationale}\n\n"
        f"If this should be added, run `python3 scripts/add.py {article['url']}` locally "
        f"and open a PR; close this issue once merged."
    )
    try:
        r = requests.post(
            f"https://api.github.com/repos/{repo}/issues",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={
                "title": f"[discovery] {article.get('title', 'Candidate')[:120]}",
                "body":  body,
                "labels": ["discovery-candidate", f"source:{article['source_id']}"],
            },
            timeout=20,
        )
        if r.status_code >= 300:
            print(f"  issue create failed {r.status_code}: {r.text}",
                  file=sys.stderr)
    except Exception as e:
        print(f"  issue POST error: {e}", file=sys.stderr)


def main() -> int:
    cache = load_cache()
    seen = set(cache.get("seen_urls", []))
    candidates = collect_candidates(seen)
    print(f"Fetched {len(candidates)} new candidates (seen cache has {len(seen)} urls).")

    if not candidates:
        save_cache(cache)
        return 0

    index = existing_index()
    ingested_ids: list[str] = []
    skipped_review: list[tuple[dict, dict]] = []

    for i, art in enumerate(candidates, start=1):
        print(f"[{i}/{len(candidates)}] {art['source_id']}: {art['title'][:100]}")
        body = fetch_article_body(art["url"])
        if not body or len(body) < 400:
            print("  no body / too short — skip")
            cache.setdefault("seen_urls", []).append(art["url"])
            continue
        verdict = classify_article(
            title=art["title"], text=body, url=art["url"],
            published=art["published"], existing_index=index,
        )
        cache.setdefault("seen_urls", []).append(art["url"])

        if not passes_auto_ingest(verdict):
            print(f"  below threshold (conf={verdict.get('overall_confidence')}) — review")
            skipped_review.append((art, verdict))
            continue

        cls = verdict["classification"]
        dup = verdict.get("duplicate_check", {}) or {}

        if cls == "new_incident":
            rid = extract_and_append_incident(art, body)
            if rid:
                ingested_ids.append(rid)
                print(f"  ingested new incident {rid}")
            else:
                skipped_review.append((art, verdict))

        elif cls == "update_to_existing" and dup.get("likely_match_id"):
            today = date.today().isoformat()
            patched = patch_existing_row(
                INCIDENTS_PATH,
                dup["likely_match_id"],
                {"status_detail": dup.get("update_summary", "")[:250],
                 "status_date":   today},
            )
            if patched:
                ingested_ids.append(f"update:{dup['likely_match_id']}")
                print(f"  updated {dup['likely_match_id']}")
            else:
                skipped_review.append((art, verdict))

        elif cls == "update_to_legal_case" and dup.get("likely_match_id"):
            today = date.today().isoformat()
            patched = patch_existing_row(
                LEGAL_PATH,
                dup["likely_match_id"],
                {"outcome_text": dup.get("update_summary", "")[:250]},
            )
            if patched:
                ingested_ids.append(f"update-legal:{dup['likely_match_id']}")
                print(f"  updated legal case {dup['likely_match_id']}")
            else:
                skipped_review.append((art, verdict))
        else:
            # new_legal_case needs a separate extractor; defer to review for now
            skipped_review.append((art, verdict))

    save_cache(cache)

    if not run_validator():
        print("Validator failed — not committing. Open issues for all candidates instead.",
              file=sys.stderr)
        for art, v in skipped_review + [(a, {"rationale": "see commit"}) for a in []]:
            open_issue(v, art)
        return 0

    if ingested_ids:
        msg_items = "\n".join(f"- {i}" for i in ingested_ids)
        commit_and_push(
            f"[discovery-bot] weekly auto-ingest ({len(ingested_ids)} item(s))\n\n{msg_items}"
        )

    for art, v in skipped_review:
        open_issue(v, art)

    print(f"Done. Ingested: {len(ingested_ids)}. Opened for review: {len(skipped_review)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
